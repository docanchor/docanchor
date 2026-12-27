import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("docanchor", ROOT / "plugins/docanchor/scripts/docanchor.py")
docanchor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(docanchor)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def page(path="README.md", **changes):
    result = {
        "path": path, "id": "INDEX", "kind": "index", "owner": "test",
        "reviewState": "draft", "verifiedCommit": None, "covers": ["src/**"],
    }
    result.update(changes)
    return result


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="docanchor-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.env = {"CLAUDE_CONFIG_DIR": str(self.root / "user")}
        self.environment = patch.dict(os.environ, self.env)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.previous_explicit = os.environ.pop("DOCANCHOR_CONFIG", None)
        self.addCleanup(self.restore_explicit)
        self.previous_legacy = os.environ.pop("ARCHLENS_CONFIG", None)
        if self.previous_legacy is not None:
            self.addCleanup(os.environ.__setitem__, "ARCHLENS_CONFIG", self.previous_legacy)
        self.config = json.loads((docanchor.PLUGIN_ROOT / "defaults.json").read_text())

    def restore_explicit(self):
        os.environ.pop("DOCANCHOR_CONFIG", None)
        if self.previous_explicit is not None:
            os.environ["DOCANCHOR_CONFIG"] = self.previous_explicit

    def handbook(self, text="# Overview\n\nClear text.\n", pages=None):
        docs = self.root / "docs/architecture"
        docs.mkdir(parents=True, exist_ok=True)
        (docs / "README.md").write_text(text, encoding="utf-8")
        write_json(docs / "map.json", {"version": 1, "pages": pages or [page()]})
        return docs

    def run_cli(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = docanchor.main([*args, "--root", str(self.root)])
        return code, stdout.getvalue(), stderr.getvalue()


class ConfigurationTests(Fixture):
    def test_precedence_and_normalization(self):
        write_json(self.root / "user/docanchor.json", {"maxDiagramNodes": 9, "styleTarget": 0.9})
        write_json(self.root / ".docanchor.json", {"maxDiagramNodes": 7, "docsRoot": "manual\\architecture"})
        config, sources = docanchor.load_config(self.root, self.env)
        self.assertEqual(config["maxDiagramNodes"], 7)
        self.assertEqual(config["styleTarget"], 0.9)
        self.assertEqual(config["docsRoot"], "manual/architecture")
        self.assertEqual(len(sources), 3)

    def test_explicit_config_path(self):
        write_json(self.root / "custom.json", {"styleTarget": 0.7})
        config, _ = docanchor.load_config(self.root, {"DOCANCHOR_CONFIG": str(self.root / "custom.json")})
        self.assertEqual(config["styleTarget"], 0.7)
        with self.assertRaises(docanchor.DocanchorError):
            docanchor.load_config(self.root, {"DOCANCHOR_CONFIG": str(self.root / "missing.json")})

    def test_shared_config_and_legacy_fallback(self):
        home = self.root / "home"
        shared = self.root / "xdg/docanchor/config.json"
        legacy = home / ".claude/docanchor.json"
        write_json(legacy, {"styleTarget": 0.6})
        with patch.object(Path, "home", return_value=home):
            config, sources = docanchor.load_config(self.root, {"XDG_CONFIG_HOME": str(self.root / "xdg")})
            self.assertEqual(config["styleTarget"], 0.6)
            self.assertIn(str(legacy), sources)
            write_json(shared, {"styleTarget": 0.7})
            config, sources = docanchor.load_config(self.root, {"XDG_CONFIG_HOME": str(self.root / "xdg")})
            self.assertEqual(config["styleTarget"], 0.7)
            self.assertIn(str(shared), sources)
            self.assertNotIn(str(legacy), sources)
            write_json(home / ".config/docanchor/config.json", {"styleTarget": 0.8})
            config, _ = docanchor.load_config(self.root, {})
            self.assertEqual(config["styleTarget"], 0.8)

    def test_shared_config_precedence_and_errors(self):
        shared = self.root / "xdg/docanchor/config.json"
        claude = self.root / "user/docanchor.json"
        explicit = self.root / "custom.json"
        write_json(shared, {"styleTarget": 0.6})
        write_json(claude, {"styleTarget": 0.7})
        write_json(explicit, {"styleTarget": 0.8})
        env = {"XDG_CONFIG_HOME": str(self.root / "xdg"), "CLAUDE_CONFIG_DIR": str(claude.parent)}
        self.assertEqual(docanchor.load_config(self.root, env)[0]["styleTarget"], 0.7)
        env["DOCANCHOR_CONFIG"] = str(explicit)
        self.assertEqual(docanchor.load_config(self.root, env)[0]["styleTarget"], 0.8)
        write_json(self.root / ".docanchor.json", {"styleTarget": 0.9})
        self.assertEqual(docanchor.load_config(self.root, env)[0]["styleTarget"], 0.9)
        shared.write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(docanchor.DocanchorError, "Cannot read JSON"):
            docanchor.load_config(self.root, {"XDG_CONFIG_HOME": str(self.root / "xdg")})

    def test_archlens_config_names_still_load(self):
        # Docanchor was named Archlens. Expected values are the ones written to the old files.
        write_json(self.root / "user/archlens.json", {"maxDiagramNodes": 9})
        write_json(self.root / ".archlens.json", {"styleTarget": 0.7})
        config, sources = docanchor.load_config(self.root, self.env)
        self.assertEqual((config["maxDiagramNodes"], config["styleTarget"]), (9, 0.7))
        self.assertIn(str(self.root / ".archlens.json"), sources)
        write_json(self.root / ".docanchor.json", {"styleTarget": 0.8})
        write_json(self.root / "user/docanchor.json", {"maxDiagramNodes": 8})
        config, sources = docanchor.load_config(self.root, self.env)
        self.assertEqual((config["maxDiagramNodes"], config["styleTarget"]), (8, 0.8))
        self.assertNotIn(str(self.root / ".archlens.json"), sources)
        write_json(self.root / "old.json", {"maxDiagramNodes": 5})
        self.assertEqual(docanchor.load_config(self.root, {"ARCHLENS_CONFIG": str(self.root / "old.json")})[0]["maxDiagramNodes"], 5)
        with self.assertRaisesRegex(docanchor.DocanchorError, "ARCHLENS_CONFIG"):
            docanchor.load_config(self.root, {"ARCHLENS_CONFIG": str(self.root / "missing.json")})
        write_json(self.root / "xdg/archlens/config.json", {"maxDiagramNodes": 6})
        with patch.object(Path, "home", return_value=self.root / "home"):
            self.assertEqual(docanchor.load_config(self.root, {"XDG_CONFIG_HOME": str(self.root / "xdg")})[0]["maxDiagramNodes"], 6)

    def test_leftover_archlens_config_is_ignored_when_the_new_one_exists(self):
        write_json(self.root / ".docanchor.json", {"styleTarget": 0.8})
        with tempfile.TemporaryDirectory() as outside:
            try:
                (self.root / ".archlens.json").symlink_to(Path(outside) / "config.json")
            except OSError as exc:
                self.skipTest(f"Symlinks unavailable: {exc}")
            self.assertEqual(docanchor.load_config(self.root, self.env)[0]["styleTarget"], 0.8)

    def test_invalid_settings(self):
        cases = [
            {"docsRoot": "../outside"}, {"docsRoot": "C:\\outside"},
            {"docsRoot": "/absolute"}, {"docsRoot": "."}, {"docsRoot": "docs//x"},
            {"styleTarget": True}, {"styleTarget": 1.01}, {"styleTarget": -0.1},
            {"maxDiagramNodes": 1}, {"maxDiagramNodes": 3.5},
            {"maxSequenceParticipants": False}, {"unknown": 1}, [],
        ]
        for value in cases:
            with self.subTest(value=value), self.assertRaises(docanchor.DocanchorError):
                docanchor.validate_config(value, "test")

    def test_invalid_json_and_duplicate_keys(self):
        target = self.root / ".docanchor.json"
        for text in ('{"styleTarget":0.8,"styleTarget":0.9}', "{", '{"styleTarget":NaN}'):
            target.write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaises(docanchor.DocanchorError):
                docanchor.load_config(self.root, self.env)

    def test_missing_optional_files_and_json_errors(self):
        code, output, error = self.run_cli("config", "--json")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output)["ok"])
        self.assertEqual(error, "")
        write_json(self.root / ".docanchor.json", {"bad": True})
        code, output, _ = self.run_cli("config", "--json")
        self.assertEqual(code, 2)
        self.assertIn("unknown settings", json.loads(output)["error"])

    def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as outside:
            try:
                (self.root / "escape").symlink_to(outside, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"Symlinks unavailable: {exc}")
            with self.assertRaises(docanchor.DocanchorError):
                docanchor.contained(self.root, "escape/file.md", "test")
            outside_config = Path(outside) / "config.json"
            outside_config.write_text("{}")
            (self.root / ".docanchor.json").symlink_to(outside_config)
            with self.assertRaises(docanchor.DocanchorError):
                docanchor.load_config(self.root, self.env)


class MapTests(Fixture):
    def test_valid_map(self):
        self.handbook()
        _, pages = docanchor.load_map(self.root, self.config)
        self.assertEqual(pages[0]["id"], "INDEX")

    def test_missing_map_is_error(self):
        code, output, _ = self.run_cli("check", "--json")
        self.assertEqual(code, 2)
        self.assertIn("/docanchor:setup", json.loads(output)["error"])

    def test_invalid_page_metadata(self):
        cases = [
            [page(), page("other.md")],
            [page(), page("readme.md", id="OTHER")],
            [page("../../../escape.md")], [page("../x/../y.md")], [page("../architecture/README.md")],
            [page("../../.git/x.md")], [page("/abs.md")], [page(kind="other")],
            [page(owner="")], [page(reviewState="approved")],
            [page(verifiedCommit="HEAD")], [page(covers="src/*")],
            [page(covers=["src/[ab].py"])], [page(decisionStatus="accepted")],
            [page(kind="decision")], [page(kind="decision", decisionStatus="inferred")],
            [page(unknown=True)], [page(kind=[])], [page(covers=[False])],
        ]
        for pages in cases:
            self.handbook(pages=pages)
            with self.subTest(pages=pages), self.assertRaises(docanchor.DocanchorError):
                docanchor.load_map(self.root, self.config)

    def test_existing_documents_map_in_place(self):
        docs = self.handbook()
        (self.root / "docs/API.md").write_text("# API\n\nSee [handbook](architecture/README.md).\n", encoding="utf-8")
        (self.root / "README.md").write_text("# Project\n", encoding="utf-8")
        write_json(docs / "map.json", {"version": 1, "pages": [
            page(), page("../API.md", id="API", kind="component"), page("../../README.md", id="ROOT", kind="context")]})
        _, pages = docanchor.load_map(self.root, self.config)
        self.assertEqual([docanchor.page_file(self.root, p) for p in pages],
                         ["docs/architecture/README.md", "docs/API.md", "README.md"])
        self.assertFalse(docanchor.check_documents(self.root, self.config)["findings"])
        (self.root / "docs/API.md").write_text("# API\n\n[Handbook](architecture/README.md)\n[Gone](gone.md)\n", encoding="utf-8")
        findings = docanchor.check_documents(self.root, self.config)["findings"]
        self.assertEqual([(f["path"], f["code"]) for f in findings], [("docs/API.md", "local-link")])

    def test_valid_decision(self):
        self.handbook(pages=[page(kind="decision", decisionStatus="proposed")])
        docanchor.load_map(self.root, self.config)

    def test_version_and_empty_map(self):
        docs = self.handbook()
        for value in ({"version": True, "pages": [page()]}, {"version": 1, "pages": []}, []):
            write_json(docs / "map.json", value)
            with self.subTest(value=value), self.assertRaises(docanchor.DocanchorError):
                docanchor.load_map(self.root, self.config)


class GlobTests(unittest.TestCase):
    def test_segment_semantics(self):
        cases = [
            ("src/**", "src/a/b.py", True), ("src/*", "src/a/b.py", False),
            ("**/*.py", "a.py", True), ("**/*.py", "src/a.py", True),
            ("src/**/file?.py", "src/file1.py", True),
            ("src/**/file?.py", "src/a/b/file2.py", True),
            ("src/**/file?.py", "src/file22.py", False),
            ("*.py", "src/a.py", False), ("src\\**", "src/a.py", True),
        ]
        for pattern, path, expected in cases:
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(bool(docanchor.glob_regex(pattern).fullmatch(path)), expected)

    def test_invalid_globs(self):
        for pattern in ("", "!src/**", "src/**x", "../**", "src/{a,b}", "**/[ab]"):
            with self.subTest(pattern=pattern), self.assertRaises(docanchor.DocanchorError):
                docanchor.glob_regex(pattern)


class CheckTests(Fixture):
    def test_links_fences_and_style(self):
        self.handbook(
            "# Overview\n\n[Missing](missing.md)\n\nText; with a semicolon.\n\n"
            "```mermaid\nsequenceDiagram\n participant A\n participant B\n A->>B: Hello\n```\n"
            "```text\n[Ignored](missing-code.md)\n```\n"
        )
        report = docanchor.check_documents(self.root, self.config)
        codes = [item["code"] for item in report["findings"]]
        self.assertEqual(codes.count("local-link"), 1)
        self.assertIn("style", codes)
        self.assertIn("sequence-numbers", codes)
        self.assertIsNone(report["stylePassRate"])

    def test_style_notes_are_one_info_per_page_after_real_problems(self):
        self.handbook("# Overview\n\n" + "Text; with a semicolon.\n\n" * 30 + "[Missing](missing.md)\n")
        findings = docanchor.check_documents(self.root, self.config)["findings"]
        self.assertEqual([f["code"] for f in findings], ["local-link", "style"])
        self.assertEqual(findings[1]["severity"], "info")
        self.assertEqual(len(findings[1]["lines"]), 30)
        self.assertIn("0 of 30 sentences pass. Candidates: 30 with semicolons", findings[1]["message"])

    def test_unmapped_and_missing_pages(self):
        docs = self.handbook(pages=[page("missing.md")])
        (docs / "extra.md").write_text("# Extra", encoding="utf-8")
        codes = [item["code"] for item in docanchor.check_documents(self.root, self.config)["findings"]]
        self.assertEqual(codes.count("unmapped-page"), 2)
        self.assertIn("missing-page", codes)

    def test_unclosed_and_nested_fences(self):
        self.handbook("# Title\n\n````text\n```mermaid\nignored\n```\n````\n")
        report = docanchor.check_documents(self.root, self.config)
        self.assertFalse(report["findings"])
        self.assertEqual(report["mermaidBlocks"], 0)
        self.handbook("# Title\n\n~~~mermaid\nflowchart LR\n")
        self.assertEqual(docanchor.check_documents(self.root, self.config)["findings"][0]["code"], "unclosed-block")

    def test_link_paths_reference_definitions_and_escape(self):
        docs = self.handbook()
        (self.root / "source file.py").write_text("", encoding="utf-8")
        (docs / "test(x).md").write_text("# X", encoding="utf-8")
        text = "[A](../../source%20file.py#L1)\n[B](test(x).md)\n[C]: ../../source%20file.py"
        targets = [target for line in text.splitlines() for target in docanchor.local_targets(line)]
        self.assertEqual(len(targets), 3)
        for target in targets:
            self.assertIsNone(docanchor.resolve_link(self.root, docs / "README.md", target)[2])
        for target in ("../../../../outside", "file:///private.txt", "javascript:alert"):
            self.assertIsNotNone(docanchor.resolve_link(self.root, docs / "README.md", target)[2])

    def test_default_and_strict_exit_codes(self):
        self.handbook("# Overview\n\nText; with a semicolon.\n")
        self.assertEqual(self.run_cli("check")[0], 0)
        self.assertEqual(self.run_cli("check", "--strict")[0], 0, "style notes never fail strict")
        self.handbook("# Overview\n\nSee [x](#nowhere).\n")
        self.assertEqual(self.run_cli("check")[0], 0)
        self.assertEqual(self.run_cli("check", "--strict")[0], 1)
        self.handbook("# Overview\n\n[Missing](missing.md)\n")
        code, output, _ = self.run_cli("check", "--json")
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(output)["ok"])
        self.assertTrue(self.run_cli("check")[1].startswith("Docanchor check: FAIL\n"), "one PASS/FAIL header for every command")

    def test_placement_decision_folder_and_entry_link(self):
        docs = self.handbook(pages=[
            page(),
            page("decisions/DEC-001.md", id="DEC-001", kind="decision", decisionStatus="proposed"),
            page("../adr/0001-x.md", id="ADR-0001", kind="decision", decisionStatus="accepted"),
        ])
        (docs / "decisions").mkdir()
        (docs / "decisions/DEC-001.md").write_text("# DEC-001\n", encoding="utf-8")
        (self.root / "docs/adr").mkdir(parents=True)
        (self.root / "docs/adr/0001-x.md").write_text("# ADR 0001\n", encoding="utf-8")
        def codes():
            return [(f["code"], f["path"]) for f in docanchor.check_documents(self.root, self.config)["findings"]]

        self.assertEqual(codes(), [("decision-split", "docs/architecture/decisions/DEC-001.md")],
                         "no README, so no entry-link warning")
        (self.root / "README.md").write_text("# Project\n", encoding="utf-8")
        self.assertIn(("unlinked-handbook", "docs/architecture/README.md"), codes())
        (self.root / "README.md").write_text("# Project\n\n[Architecture](docs/architecture/)\n", encoding="utf-8")
        self.assertNotIn("unlinked-handbook", [code for code, _ in codes()])
        (self.root / "README.md").write_text("# Project\n", encoding="utf-8")
        (self.root / "docs/adr/0001-x.md").write_text("# ADR 0001\n\n[Handbook](../architecture/README.md)\n", encoding="utf-8")
        self.assertNotIn("unlinked-handbook", [code for code, _ in codes()], "an adopted document links it")

    def test_prose_metadata_and_unknown_columns_on_handbook_pages_only(self):
        table = "| Unit | Owner |\n|---|---|\n| API | unknown |\n| Worker | *unknown* |\n| Store | Unknown |\n"
        text = f"# Overview\n\nImplementation observed at commit `c640576`.\n\n{table}"
        docs = self.handbook(text, pages=[
            page(),
            page("decisions/ADR-001.md", id="ADR-001", kind="decision", decisionStatus="accepted"),
            page("../OLD.md", id="OLD", kind="containers"),
        ])
        (docs / "decisions").mkdir()
        (docs / "decisions/ADR-001.md").write_text("# ADR-001\n\nFirst stated in commit ff349fc.\n", encoding="utf-8")
        (self.root / "docs/OLD.md").write_text(text, encoding="utf-8")
        findings = docanchor.check_documents(self.root, self.config)["findings"]
        found = sorted((f["code"], f["path"], f["severity"]) for f in findings)
        self.assertEqual(found, [
            ("prose-metadata", "docs/architecture/README.md", "info"),
            ("unknown-column", "docs/architecture/README.md", "info"),
        ])
        self.assertIn("'Owner'", next(f["message"] for f in findings if f["code"] == "unknown-column"))
        self.assertEqual(self.run_cli("check", "--strict")[0], 0, "info notes never fail strict")
        self.assertEqual(docanchor.table_cells("| `a|b` | c \\| d |"), ["`a|b`", "c \\| d"])

    def test_example_passes(self):
        report = docanchor.check_documents(ROOT / "examples/order-service", self.config)
        self.assertFalse([f for f in report["findings"] if f["severity"] == "error"], report)
        self.assertEqual(report["mermaidBlocks"], 4)

    def test_read_only(self):
        docs = self.handbook()
        before = {p: p.read_bytes() for p in docs.rglob("*") if p.is_file()}
        self.run_cli("check", "--summary")
        self.assertEqual(before, {p: p.read_bytes() for p in docs.rglob("*") if p.is_file()})

    def test_summary_error_is_bounded(self):
        write_json(self.root / ".docanchor.json", {"x" * 20000: True})
        code, output, _ = self.run_cli("config", "--summary")
        self.assertEqual(code, 2)
        self.assertLessEqual(len(output.encode("utf-8").rstrip()), 6000)
        self.assertTrue(json.loads(output)["errorTruncated"])


@unittest.skipUnless(shutil.which("git"), "Git is required for impact integration tests")
class ImpactTests(Fixture):
    def setUp(self):
        super().setUp()
        self.handbook()
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Docanchor Test")
        self.git("config", "user.email", "test@example.invalid")
        (self.root / "src").mkdir()
        (self.root / "src/a.py").write_text("a = 1\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-m", "baseline")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.root), *args], stderr=subprocess.STDOUT,
        ).decode("utf-8")

    def test_staged_unstaged_untracked_and_rename(self):
        self.git("mv", "src/a.py", "src/renamed.py")
        (self.root / "src/renamed.py").write_text("a = 2\n", encoding="utf-8")
        (self.root / "new file.txt").write_text("unknown", encoding="utf-8")
        report = docanchor.impact_report(self.root, self.config, None)
        self.assertEqual(report["changedFiles"], ["new file.txt", "src/a.py", "src/renamed.py"])
        self.assertEqual(report["uncoveredFiles"], ["new file.txt"])
        self.assertEqual(report["candidates"][0]["changedSources"], ["src/a.py", "src/renamed.py"])

    def test_branch_changes_use_merge_base(self):
        self.git("checkout", "-b", "feature")
        (self.root / "src/a.py").write_text("a = 2\n", encoding="utf-8")
        self.git("commit", "-am", "change")
        report = docanchor.impact_report(self.root, self.config, "main")
        self.assertEqual(report["mergeBase"], self.base)
        self.assertEqual(report["changedFiles"], ["src/a.py"])
        self.assertNotIn("src/a.py", docanchor.impact_report(self.root, self.config, None)["changedFiles"])

    def test_changed_page_does_not_clear_impact(self):
        (self.root / "src/a.py").unlink()
        (self.root / "docs/architecture/README.md").write_text("# Updated\n", encoding="utf-8")
        report = docanchor.impact_report(self.root, self.config, None)
        self.assertTrue(report["candidates"][0]["pageAlsoChanged"])
        self.assertEqual(self.run_cli("impact", "--fail-on-impact")[0], 1)
        self.assertEqual(self.run_cli("impact")[0], 0)

    def test_invalid_base_and_option_injection(self):
        for value in ("missing-branch", "--help", ""):
            with self.subTest(value=value), self.assertRaises(docanchor.DocanchorError):
                docanchor.changed_files(self.root, value)

    def test_a_project_can_be_a_folder_of_a_larger_repository(self):
        (self.root / "src/new.py").write_text("x = 1\n", encoding="utf-8")
        (self.root / "outside.py").write_text("x = 1\n", encoding="utf-8")
        changed, _ = docanchor.changed_files(self.root / "src", None)
        self.assertIn("new.py", changed)
        self.assertNotIn("outside.py", changed)

    def test_unborn_repository(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            subprocess.check_call(["git", "-C", str(root), "init", "-q"])
            (root / "new.py").write_text("x = 1")
            self.assertEqual(docanchor.changed_files(root, None)[0], ["new.py"])


class NewSettingsTests(Fixture):
    def test_new_settings_validation(self):
        for value in (
            {"autoUpdate": "always"}, {"contextBudget": 100}, {"contextBudget": 3000.5},
            {"contextFile": "AGENTS.txt"}, {"contextFile": "../AGENTS.md"}, {"sessionContext": "yes"},
        ):
            with self.subTest(value=value), self.assertRaises(docanchor.DocanchorError):
                docanchor.validate_config(value, "test")
        valid = docanchor.validate_config({"contextFile": None, "autoUpdate": "auto", "contextBudget": 600}, "test")
        self.assertEqual(valid["autoUpdate"], "auto")


class AnchorAndDiagramTests(Fixture):
    def test_line_and_heading_anchors(self):
        docs = self.handbook()
        (self.root / "src").mkdir()
        (self.root / "src/a.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
        (docs / "other.md").write_text("# Other\n\n## Retry rules\n\n## Retry rules\n", encoding="utf-8")
        text = (
            "# Overview\n\n## Local `part`\n\n[ok](../../src/a.py#L2-L3) [bad](../../src/a.py#L9)\n"
            "[h](other.md#retry-rules) [h2](other.md#retry-rules-1) [self](#local-part)\n"
            "[missing](other.md#nowhere)\n"
        )
        self.handbook(text, pages=[page(), page("other.md", id="OTHER")])
        findings = docanchor.check_documents(self.root, self.config)["findings"]
        codes = sorted((f["code"], f["severity"]) for f in findings)
        self.assertEqual(codes, [("heading-anchor", "warning"), ("line-anchor", "error")])

    def test_unknown_mermaid_type(self):
        self.handbook("# T\n\n```mermaid\nflowchat LR\n A-->B\n```\n\n```mermaid\n%% note\nflowchart LR\n A-->B\n```\n")
        findings = docanchor.check_documents(self.root, self.config)["findings"]
        self.assertEqual([f["code"] for f in findings], ["mermaid-type"])


class ContextTests(Fixture):
    def pages(self, count):
        docs = self.handbook("# Understand this system\n\nOrders move from the API to the database.\n")
        entries = [page()]
        for n in range(count):
            (docs / f"p{n}.md").write_text(f"# Page {n}\n\nThis page explains flow number {n} in detail.\n", encoding="utf-8")
            entries.append(page(f"p{n}.md", id=f"P{n}", kind="runtime", covers=[f"src/p{n}/**"]))
        write_json(docs / "map.json", {"version": 1, "pages": entries})
        return docs

    def test_digest_is_bounded_and_summarized(self):
        self.pages(3)
        text = docanchor.build_context(self.root, self.config)
        self.assertIn("`README.md` Understand this system: Orders move from the API to the database.", text)
        self.assertIn("[covers src/p0/**]", text)
        self.assertNotIn("[covers src/**]", text, "an index's coverage does not route a reader")
        self.assertIn("(4 pages, 0 stale, 4 never synced)", text)
        self.pages(400)
        for budget in (600, 3000):
            text = docanchor.build_context(self.root, self.config, budget)
            self.assertLessEqual(len(text.encode("utf-8")), budget)
            self.assertIn("more pages in `docs/architecture/map.json`", text)

    def test_tight_budget_keeps_detail_for_early_pages(self):
        self.pages(40)
        text = docanchor.build_context(self.root, self.config, 3000)
        self.assertLessEqual(len(text.encode("utf-8")), 3000)
        self.assertIn("Understand this system: Orders move from the API to the database.", text)
        self.assertIn("`p0.md` Page 0", text)
        self.assertIn("`p39.md` Page 39", text, "every page still listed")
        self.assertNotIn("more pages", text)
        self.assertGreater(text.count("This page explains"), text.count("[covers"), "summaries before coverage")

    def test_write_block_is_idempotent_and_preserves_text(self):
        self.pages(1)
        target = self.root / "AGENTS.md"
        target.write_text("# Agents\n\nKeep this.\n", encoding="utf-8")
        self.assertEqual(self.run_cli("context", "--write", "AGENTS.md")[0], 0)
        first = target.read_text(encoding="utf-8")
        self.assertTrue(first.startswith("# Agents\n\nKeep this.\n\n<!-- docanchor:context:start"))
        self.run_cli("context", "--write", "AGENTS.md")
        self.assertEqual(first, target.read_text(encoding="utf-8"))
        self.assertEqual(first.count("docanchor:context:start"), 1)
        self.assertEqual(self.run_cli("context", "--write", "../outside.md")[0], 2)
        self.assertEqual(self.run_cli("context", "--write")[0], 2)

    def test_session_hook_silent_without_handbook_or_when_claude_md_has_block(self):
        self.assertEqual(docanchor.hook_session_start(self.root, self.config), "")
        self.pages(1)
        self.assertIn("Architecture handbook", docanchor.hook_session_start(self.root, self.config))
        (self.root / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
        self.assertEqual(docanchor.hook_session_start(self.root, dict(self.config, contextFile="AGENTS.md")), "")
        self.assertEqual(docanchor.hook_session_start(self.root, dict(self.config, sessionContext=False)), "")


class NonGitTests(Fixture):
    def test_commands_that_need_git_say_so_and_the_rest_work(self):
        self.handbook()
        code, output, error = self.run_cli("impact")
        self.assertEqual((code, output), (2, ""))
        self.assertIn("impact needs a Git repository", error)
        code, output, _ = self.run_cli("impact", "--json")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(output)["ok"], False)
        self.assertIn("needs a Git repository", json.loads(output)["error"])
        self.assertEqual(self.run_cli("status")[0], 0)
        code, _, error = self.run_cli("sync", "--page", "NOPE")
        self.assertEqual(code, 2)
        self.assertIn("Unknown page IDs: NOPE. Use IDs from map.json.", error)


@unittest.skipUnless(shutil.which("git"), "Git is required for freshness tests")
class FreshnessTests(Fixture):
    def setUp(self):
        super().setUp()
        self.docs = self.handbook("# Overview\n\nSee [helper](../../lib/helper.py).\n")
        (self.root / "src").mkdir()
        (self.root / "lib").mkdir()
        (self.root / "src/a.py").write_text("a = 1\n", encoding="utf-8")
        (self.root / "lib/helper.py").write_text("h = 1\n", encoding="utf-8")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Docanchor Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args]).decode()

    def state(self):
        return docanchor.freshness(self.root, self.config)

    def test_archlens_state_file_is_read_then_renamed_by_sync(self):
        docanchor.sync_pages(self.root, self.config, [], True)
        new, old = self.docs / ".docanchor-state.json", self.docs / ".archlens-state.json"
        new.rename(old)
        self.assertEqual(self.state()["counts"]["fresh"], 1)
        findings = docanchor.check_documents(self.root, self.config)["findings"]
        self.assertEqual([(f["severity"], f["code"]) for f in findings], [("info", "legacy-name")])
        self.git("add", ".")
        self.git("commit", "-qm", "old state name")
        report = docanchor.sync_pages(self.root, self.config, [], True)
        self.assertTrue(new.is_file())
        self.assertFalse(old.exists())
        legacy = "docs/architecture/.archlens-state.json"
        self.assertEqual(report["legacyStateRemoved"], legacy)
        self.assertEqual(docanchor.precommit(self.root, self.config, "off")["legacyStateRemoved"], legacy)
        self.git("rm", "-q", "--cached", legacy)
        self.assertNotIn("legacyStateRemoved", docanchor.sync_pages(self.root, self.config, [], True))

    def migrate_state_file(self):
        docanchor.sync_pages(self.root, self.config, [], True)
        new, old = self.docs / ".docanchor-state.json", self.docs / ".archlens-state.json"
        new.rename(old)
        self.git("add", ".")
        self.git("commit", "-qm", "old state name")
        docanchor.sync_pages(self.root, self.config, [], True)
        return "docs/architecture/.docanchor-state.json", "docs/architecture/.archlens-state.json"

    def test_commit_holding_both_state_files_fails_the_gate(self):
        state, legacy = self.migrate_state_file()
        self.git("add", state)
        report = docanchor.precommit(self.root, self.config)
        self.assertEqual(report["legacyStateRemoved"], legacy)
        self.assertTrue(report["failed"], "the commit would carry the old state file beside the new one")
        self.git("rm", "-q", "--cached", legacy)
        self.assertFalse(docanchor.precommit(self.root, self.config)["failed"])

    def test_commit_that_drops_the_old_state_file_must_add_the_new_one(self):
        state, legacy = self.migrate_state_file()
        self.git("rm", "-q", "--cached", legacy)
        report = docanchor.precommit(self.root, self.config)
        self.assertEqual([(f["code"], f["path"]) for f in report["findings"]], [("state-file-missing", state)])
        self.assertTrue(report["failed"])
        self.git("add", state)
        self.assertFalse(docanchor.precommit(self.root, self.config)["failed"])

    def test_archlens_context_block_is_replaced_not_duplicated(self):
        target = self.root / "AGENTS.md"
        target.write_text("# Agents\n\n<!-- archlens:context:start - generated -->\nold map\n"
                          "<!-- archlens:context:end -->\n\nTail.\n", encoding="utf-8")
        (self.root / "CLAUDE.md").write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertTrue(docanchor.context_already_loaded(self.root, self.config))
        docanchor.write_context(self.root, self.config, target)
        text = target.read_text(encoding="utf-8")
        self.assertNotIn("old map", text)
        self.assertNotIn("archlens:context", text)
        self.assertEqual(text.count("docanchor:context:start"), 1)
        self.assertTrue(text.startswith("# Agents\n") and text.endswith("Tail.\n"))

    def test_unsynced_then_fresh_then_stale_after_commit(self):
        self.assertEqual(self.state()["counts"]["unsynced"], 1)
        self.assertEqual(self.run_cli("status", "--fail-on-stale")[0], 1)
        docanchor.sync_pages(self.root, self.config, [], True)
        self.assertEqual(self.state()["counts"], {"fresh": 1, "stale": 0, "review": 0, "unsynced": 0})
        (self.root / "lib/helper.py").write_text("h = 2\n", encoding="utf-8")
        self.git("commit", "-qam", "change")
        report = self.state()
        self.assertEqual(report["needsSync"][0]["changed"], [{"path": "lib/helper.py", "change": "modified", "severity": "review"}])
        (self.root / "lib/helper.py").write_text("h = 2\nextra = 3\n", encoding="utf-8")
        self.assertEqual(self.state()["needsSync"][0]["state"], "review", "an added name needs only a review")
        (self.root / "lib/helper.py").write_text("helper = 2\n", encoding="utf-8")
        self.git("commit", "-qam", "rename")
        report = self.state()
        self.assertEqual(report["needsSync"][0]["changed"], [{"path": "lib/helper.py", "change": "outline-changed", "severity": "stale"}])
        self.assertEqual(self.run_cli("status", "--fail-on-stale")[0], 1)
        self.assertNotIn("src/a.py", docanchor.impact_report(self.root, self.config, None)["changedFiles"])

    def test_added_removed_and_linked_files(self):
        docanchor.sync_pages(self.root, self.config, ["INDEX"], False)
        (self.root / "src/new.py").write_text("n = 1\n", encoding="utf-8")
        (self.root / "lib/helper.py").write_text("def helper():\n    return 2\n", encoding="utf-8")
        (self.root / "src/a.py").unlink()
        changed = self.state()["needsSync"][0]["changed"]
        self.assertEqual(changed, [
            {"path": "lib/helper.py", "change": "outline-changed", "severity": "stale"},
            {"path": "src/new.py", "change": "added", "severity": "review"},
            {"path": "src/a.py", "change": "removed", "severity": "review"},
        ])
        docanchor.sync_pages(self.root, self.config, ["INDEX"], False)
        self.assertEqual(self.state()["counts"]["fresh"], 1)

    def test_sync_errors_and_state_is_not_a_page(self):
        with self.assertRaises(docanchor.DocanchorError):
            docanchor.sync_pages(self.root, self.config, ["MISSING"], False)
        with self.assertRaises(docanchor.DocanchorError):
            docanchor.sync_pages(self.root, self.config, [], False)
        docanchor.sync_pages(self.root, self.config, [], True)
        self.assertTrue((self.docs / ".docanchor-state.json").is_file())
        self.assertFalse(docanchor.check_documents(self.root, self.config)["findings"])

    def test_sync_refreshes_configured_context_file(self):
        write_json(self.root / ".docanchor.json", {"contextFile": "AGENTS.md"})
        code, output, _ = self.run_cli("sync", "--all", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["contextFile"], "AGENTS.md")
        self.assertIn("docanchor:context:start", (self.root / "AGENTS.md").read_text(encoding="utf-8"))

    def test_non_git_projects_use_content_ids(self):
        with tempfile.TemporaryDirectory(prefix="docanchor-plain-") as folder:
            root = Path(folder).resolve()
            shutil.copytree(self.root, root, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git"))
            docanchor.sync_pages(root, self.config, [], True)
            (root / "src/a.py").write_text("a = 3\n", encoding="utf-8")
            self.assertEqual(docanchor.freshness(root, self.config)["counts"]["review"], 1)
            (root / "lib/helper.py").write_text("h3 = 3\n", encoding="utf-8")
            self.assertEqual(docanchor.freshness(root, self.config)["counts"]["stale"], 1)

    def test_nested_project_with_uncommitted_changes(self):
        nested = self.root / "nested"
        (nested / "docs/architecture").mkdir(parents=True)
        (nested / "app.py").write_text("x = 1\n", encoding="utf-8")
        (nested / "docs/architecture/README.md").write_text("# Nested\n\nSee [app](../../app.py).\n", encoding="utf-8")
        write_json(nested / "docs/architecture/map.json", {"version": 1, "pages": [page(covers=[])]})
        self.git("add", ".")
        self.git("commit", "-qm", "nested")
        (nested / "app.py").write_text("x = 2\n", encoding="utf-8")
        (nested / "new.py").write_text("y = 1\n", encoding="utf-8")
        docanchor.sync_pages(nested, self.config, [], True)
        self.assertEqual(docanchor.freshness(nested, self.config)["counts"]["fresh"], 1)
        (nested / "app.py").write_text("x = 3\n", encoding="utf-8")
        self.assertEqual(docanchor.freshness(nested, self.config)["counts"]["review"], 1)
        (nested / "app.py").write_text("y = 3\n", encoding="utf-8")
        self.assertEqual(docanchor.freshness(nested, self.config)["counts"]["stale"], 1)

    def test_mapped_existing_document_is_a_page_not_evidence(self):
        (self.root / "docs/GUIDE.md").write_text("# Guide\n\nSee [helper](../lib/helper.py#L1).\n", encoding="utf-8")
        (self.docs / "README.md").write_text("# Overview\n\nSee [guide](../GUIDE.md).\n", encoding="utf-8")
        write_json(self.docs / "map.json", {"version": 1, "pages": [
            page(covers=[]), page("../GUIDE.md", id="GUIDE", kind="component", covers=[])]})
        docanchor.sync_pages(self.root, self.config, [], True)
        (self.root / "docs/GUIDE.md").write_text("# Guide\n\nEdited. See [helper](../lib/helper.py#L1).\n", encoding="utf-8")
        self.assertEqual(self.state()["counts"]["fresh"], 2, "editing a mapped page does not stale pages that link it")
        (self.root / "lib/helper.py").write_text("h = 9\n", encoding="utf-8")
        report = self.state()
        self.assertEqual([e["page"] for e in report["needsSync"]], ["docs/GUIDE.md"])
        self.assertEqual(report["needsSync"][0]["state"], "stale")

    def test_outline_state_from_before_per_name_hashes_still_compares(self):
        docanchor.sync_pages(self.root, self.config, [], True)
        state = docanchor.load_state(self.docs)
        state["pages"]["INDEX"]["outlines"] = {"lib/helper.py": docanchor.short_hash("h")}
        docanchor.save_state(self.docs, state)
        (self.root / "lib/helper.py").write_text("h = 5\n", encoding="utf-8")
        self.assertEqual(self.state()["needsSync"][0]["state"], "review")

    def test_linked_document_change_is_review_not_stale(self):
        (self.root / "docs/API.md").write_text("# API\n", encoding="utf-8")
        (self.docs / "README.md").write_text("# Overview\n\nSee [helper](../../lib/helper.py) and [API](../API.md).\n", encoding="utf-8")
        docanchor.sync_pages(self.root, self.config, [], True)
        (self.root / "docs/API.md").write_text("# API\n\nMore.\n", encoding="utf-8")
        report = self.state()
        self.assertEqual(report["needsSync"][0]["state"], "review")
        (self.root / "docs/API.md").unlink()
        self.assertEqual(self.state()["needsSync"][0]["state"], "stale", "a removed document breaks the link")

    def test_impact_includes_linked_evidence(self):
        (self.root / "lib/helper.py").write_text("h = 3\n", encoding="utf-8")
        report = docanchor.impact_report(self.root, self.config, None)
        self.assertEqual(report["candidates"][0]["changedSources"], ["lib/helper.py"])
        self.assertEqual(report["uncoveredFiles"], [])

    def test_stop_hook_modes(self):
        docanchor.sync_pages(self.root, self.config, [], True)
        data = self.root / "plugin-data"
        with patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": str(data)}):
            self.assertIsNone(docanchor.hook_stop(self.root, self.config, {"session_id": "s"}))
            (self.root / "src/a.py").write_text("a = 4\n", encoding="utf-8")
            self.assertIsNone(docanchor.hook_stop(self.root, self.config, {"session_id": "s"}))
            (self.root / "lib/helper.py").write_text("h = 4\n", encoding="utf-8")
            self.assertIsNone(docanchor.hook_stop(self.root, self.config, {"session_id": "s"}), "body edit: review only")
            (self.root / "lib/helper.py").write_text("h4 = 4\n", encoding="utf-8")
            first = docanchor.hook_stop(self.root, self.config, {"session_id": "s"})
            self.assertIn("/docanchor:update", first["systemMessage"])
            self.assertIsNone(docanchor.hook_stop(self.root, self.config, {"session_id": "s"}))
            auto = dict(self.config, autoUpdate="auto")
            blocked = docanchor.hook_stop(self.root, auto, {"session_id": "t"})
            self.assertEqual(blocked["decision"], "block")
            self.assertIn("INDEX", blocked["reason"])
            self.assertNotIn("decision", docanchor.hook_stop(self.root, auto, {"session_id": "u", "stop_hook_active": True}))
            self.assertIsNone(docanchor.hook_stop(self.root, dict(self.config, autoUpdate="off"), {"session_id": "v"}))

    def test_commit_gate_holds_a_stale_commit_once(self):
        docanchor.sync_pages(self.root, self.config, [], True)
        data = self.root / "plugin-data"
        commit = {"session_id": "c", "tool_input": {"command": "git add -A && git commit -m 'feat: x'"}}
        with patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": str(data)}):
            self.assertIsNone(docanchor.hook_commit(self.root, self.config, commit), "nothing stale")
            (self.root / "lib/helper.py").write_text("renamed = 4\n", encoding="utf-8")
            other = dict(commit, tool_input={"command": "git status"})
            self.assertIsNone(docanchor.hook_commit(self.root, self.config, other))
            held = docanchor.hook_commit(self.root, self.config, commit)["hookSpecificOutput"]
            self.assertEqual(held["permissionDecision"], "deny")
            self.assertIn("docanchor:update skill with pages INDEX", held["permissionDecisionReason"])
            self.assertIsNone(docanchor.hook_commit(self.root, self.config, commit), "second attempt passes")
            self.assertIsNone(docanchor.hook_commit(self.root, self.config, commit), "and stays passed")
            for mode in ("remind", "off"):
                self.assertIsNone(docanchor.hook_commit(self.root, dict(self.config, autoUpdate=mode), dict(commit, session_id=mode)))
            self.assertIsNotNone(docanchor.hook_commit(self.root, dict(self.config, autoUpdate="auto"), dict(commit, session_id="a")))
        for command in ("git commit -m x", "cd app && git -C . commit --amend", "(git commit)"):
            self.assertTrue(docanchor.COMMIT_COMMAND.search(command), command)
        for command in ("echo commit", "git log --grep commit", "gitcommit"):
            self.assertFalse(docanchor.COMMIT_COMMAND.search(command), command)

    def test_marker_folder_rejects_symlinks(self):
        target = self.root / "elsewhere"
        target.mkdir()
        link = self.root / "data-link"
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Symlinks unavailable: {exc}")
        with patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": str(link)}):
            self.assertIsNone(docanchor.marker_folder())
        with patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": str(self.root / "private")}):
            self.assertEqual(docanchor.marker_folder(), self.root / "private")

    def test_hook_entrypoint_never_fails(self):
        for stdin in ("not json", "[]", ""):
            with self.subTest(stdin=stdin), patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.root)}), \
                    patch("sys.stdin", io.StringIO(stdin)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(docanchor.main(["hook", "stop"]), 0)
        write_json(self.root / ".docanchor.json", {"bad": 1})
        with patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.root)}), patch("sys.stdin", io.StringIO("{}")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(docanchor.main(["hook", "session-start"]), 0)
            self.assertRegex(out.getvalue(), r"\ADocanchor hooks are off in this project.*unknown settings: bad\n\Z")


class FasterUpdateTests(Fixture):
    """brief, sync --expect, the update lock, and the hooks that respect it."""

    HELPER = "\n".join(["def first():", "    return 1", "", ""] + [f"# filler {i}" for i in range(40)]
                       + ["", "def second():", "    return 2", ""])

    def setUp(self):
        super().setUp()
        self.docs = self.handbook("# Overview\n\n## First\n\nSee [first](../../lib/helper.py#L1-L2).\n\n"
                                  "## CI\n\nSee [ci](../../.github/workflows/ci.yml).\n", [page(covers=[])])
        (self.root / "lib").mkdir()
        (self.root / "lib/helper.py").write_text(self.HELPER, encoding="utf-8")
        (self.root / ".github/workflows").mkdir(parents=True)
        (self.root / ".github/workflows/ci.yml").write_text("name: ci\non: push\n", encoding="utf-8")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Docanchor Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        docanchor.sync_pages(self.root, self.config, [], True)
        self.git("add", ".")
        self.git("commit", "-qm", "synced")
        data = tempfile.TemporaryDirectory(prefix="docanchor-data-")
        self.addCleanup(data.cleanup)
        self.data = patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": data.name})
        self.data.start()
        self.addCleanup(self.data.stop)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args]).decode()

    def edit_both_functions(self):
        text = self.HELPER.replace("return 1", "return 10").replace("return 2", "return 20")
        (self.root / "lib/helper.py").write_text(text, encoding="utf-8")

    def test_brief_keeps_only_hunks_inside_cited_lines(self):
        self.edit_both_functions()
        report = docanchor.brief(self.root, self.config, [])
        [item] = report["pages"]
        self.assertEqual(item["state"], "stale")
        self.assertEqual([(s["heading"], s["cites"]) for s in item["sections"]], [("First", ["L1-L2"])])
        text = "\n".join(d["text"] for d in item["diffs"])
        self.assertIn("+    return 10", text)
        self.assertNotIn("return 20", text, "an edit outside every cited range is left out")
        self.assertIn("INDEX", docanchor.read_update_lock(self.root))
        code, output, _ = self.run_cli("brief")
        self.assertEqual(code, 0)
        self.assertIn(f"sync --page INDEX --expect {item['expect']}", output)

    def test_sync_expect_keeps_a_page_that_changed_after_its_brief(self):
        self.edit_both_functions()
        expect = docanchor.brief(self.root, self.config, ["INDEX"])["pages"][0]["expect"]
        (self.root / "lib/helper.py").write_text(self.HELPER.replace("return 1", "return 11"), encoding="utf-8")
        code, output, _ = self.run_cli("sync", "--page", "INDEX", "--expect", expect)
        self.assertEqual(code, 1)
        self.assertIn("NOT SYNCED", output)
        self.assertIn("Synced 0 page(s).\n", output, "no dangling colon when nothing was synced")
        self.assertEqual(docanchor.freshness(self.root, self.config)["counts"]["stale"], 1)
        self.assertEqual(docanchor.read_update_lock(self.root), {}, "sync releases the lock either way")
        expect = docanchor.brief(self.root, self.config, ["INDEX"])["pages"][0]["expect"]
        self.assertEqual(self.run_cli("sync", "--page", "INDEX", "--expect", expect)[0], 0)
        self.assertEqual(docanchor.freshness(self.root, self.config)["counts"]["fresh"], 1)
        for bad in ("INDEX", "INDEX=xyz", "=0123456789"):
            with self.assertRaises(docanchor.DocanchorError):
                docanchor.parse_expect([bad])

    def test_update_lock_expires(self):
        docanchor.write_update_lock(self.root, {"INDEX": "0123456789"})
        self.assertEqual(docanchor.read_update_lock(self.root), {"INDEX": "0123456789"})
        path = docanchor.update_lock_path(self.root)
        self.assertTrue(path.is_relative_to(self.root / ".git"), "never in the working tree")
        old = time.time() - docanchor.UPDATE_LOCK_SECONDS - 1
        path.write_text(json.dumps({"pages": {"INDEX": {"expect": "0123456789", "started": old}}}), encoding="utf-8")
        self.assertEqual(docanchor.read_update_lock(self.root), {})
        # A later brief for another page must not extend a page left by an update that died.
        now = time.time()
        with patch.object(docanchor.time, "time", return_value=now - 800):
            docanchor.write_update_lock(self.root, {"INDEX": "0123456789"})
        docanchor.write_update_lock(self.root, {"OTHER": "abcdef0123"})
        with patch.object(docanchor.time, "time", return_value=now + 200):
            self.assertEqual(docanchor.read_update_lock(self.root), {"OTHER": "abcdef0123"})

    def test_state_lock_serializes_syncs(self):
        with docanchor.state_lock(self.docs), self.assertRaises(docanchor.DocanchorError), \
                docanchor.state_lock(self.docs, wait=0.1):
            pass
        with docanchor.state_lock(self.docs, wait=0.1):
            pass
        digest = hashlib.sha256(str(self.docs.resolve()).encode()).hexdigest()[:16]
        dead = Path(tempfile.gettempdir()) / f"docanchor-state-{digest}.lock"
        dead.touch()
        self.addCleanup(lambda: dead.unlink(missing_ok=True))
        os.utime(dead, (time.time() - 120, time.time() - 120))
        with docanchor.state_lock(self.docs, wait=0.1):
            pass
        self.assertFalse(dead.exists(), "a lock left by a dead process is broken and released")

    def test_state_lock_break_never_takes_a_live_lock(self):
        with patch.object(tempfile, "tempdir", str(self.root)):
            digest = hashlib.sha256(str(self.docs.resolve()).encode()).hexdigest()[:16]
            lock = self.root / f"docanchor-state-{digest}.lock"
            lock.touch()
            os.utime(lock, (time.time() - 120, time.time() - 120))
            real_rename, swapped = Path.rename, []

            def swap_then_rename(path, target):
                if not swapped:
                    # Another waiter breaks the stale lock and takes a new one after this waiter read the old age.
                    swapped.append(path)
                    path.unlink()
                    path.touch()
                return real_rename(path, target)

            with patch.object(Path, "rename", swap_then_rename), self.assertRaises(docanchor.DocanchorError), \
                    docanchor.state_lock(self.docs, wait=0.2):
                self.fail("the live lock of another sync was taken")
            self.assertEqual(swapped, [lock])
            self.assertTrue(lock.exists(), "the live lock is put back")
            self.assertLess(time.time() - lock.stat().st_mtime, 60, "and it is the new one")
            self.assertEqual(list(self.root.glob("*.stale")), [])

    def test_invalid_state_file_says_how_to_restore_it(self):
        (self.docs / ".docanchor-state.json").write_text("{ broken", encoding="utf-8")
        with self.assertRaisesRegex(docanchor.DocanchorError, "restore the file from Git") as caught:
            docanchor.sync_pages(self.root, self.config, [], True)
        self.assertNotIn("--all", str(caught.exception), "syncing everything would approve pages nobody checked")
        (self.docs / ".docanchor-state.json").unlink()
        self.assertEqual(docanchor.sync_pages(self.root, self.config, [], True)["synced"], ["INDEX"])

    def test_readme_means_a_readme_document(self):
        self.assertTrue(docanchor.context_file("README"))
        self.assertTrue(docanchor.context_file("pkg/Readme.txt"))
        self.assertFalse(docanchor.context_file("lib/readme_render.py"))

    def test_whole_file_link_to_ci_config_asks_for_review(self):
        with open(self.root / ".github/workflows/ci.yml", "a", encoding="utf-8") as file:
            file.write("jobs: {}\n")
        [entry] = docanchor.freshness(self.root, self.config)["needsSync"]
        self.assertEqual(entry["state"], "review")
        self.assertEqual(entry["changed"], [{"path": ".github/workflows/ci.yml", "change": "modified", "severity": "review"}])

    def test_broad_citation_is_info_unless_it_is_one_symbol(self):
        def codes(link):
            (self.docs / "README.md").write_text(f"# Overview\n\nSee [x](../../lib/helper.py#{link}).\n", encoding="utf-8")
            return [(f["severity"], f["code"]) for f in docanchor.check_documents(self.root, self.config)["findings"]]
        self.assertEqual(codes("L1-L41"), [("info", "broad-citation")])
        self.assertEqual(codes("L1-L40"), [])
        long = "def big():\n" + "".join(f"    x{i} = {i}\n" for i in range(45))
        (self.root / "lib/helper.py").write_text(long, encoding="utf-8")
        self.assertEqual(codes("L1-L46"), [], "one whole function is a precise citation")

    def test_branch_switch_does_not_count_other_branch_commits(self):
        payload = {"session_id": "b"}
        self.git("checkout", "-qb", "feature")
        (self.root / "lib/helper.py").write_text(self.HELPER.replace("first", "renamed"), encoding="utf-8")
        self.git("commit", "-qam", "feature work")
        # The session starts on a feature commit that main lacks, then switches to main.
        docanchor.hook_session_start(self.root, self.config, payload)
        self.assertEqual(docanchor.session_changes(self.root, payload), set())
        self.git("checkout", "-q", "main")
        self.assertEqual(docanchor.session_changes(self.root, payload), set(),
                         "main never had this session's commit")
        self.assertEqual(docanchor.read_marker(f"head-{docanchor.session_key(self.root, payload)}.txt"),
                         docanchor.head_commit(self.root))

    def test_hooks_wait_for_a_running_update(self):
        commit = {"session_id": "c", "tool_input": {"command": "git commit -am 'feat: x'"}}
        docanchor.hook_session_start(self.root, self.config, commit)
        (self.root / "lib/helper.py").write_text(self.HELPER.replace("first", "renamed"), encoding="utf-8")
        docanchor.brief(self.root, self.config, ["INDEX"])
        auto = dict(self.config, autoUpdate="auto")
        self.assertIsNone(docanchor.hook_stop(self.root, auto, {"session_id": "s"}), "the update is already running")
        for _ in range(2):
            held = docanchor.hook_commit(self.root, self.config, commit)["hookSpecificOutput"]
            self.assertEqual(held["permissionDecision"], "deny")
            self.assertIn("in the background", held["permissionDecisionReason"])
        docanchor.release_update_lock(self.root, {"INDEX"})
        self.assertIn("decision", docanchor.hook_stop(self.root, auto, {"session_id": "t"}))

    def test_commit_with_only_moved_links_stages_them_and_goes_through(self):
        commit = {"session_id": "m", "tool_input": {"command": "git commit -m 'feat: x'"}}
        docanchor.hook_session_start(self.root, self.config, commit)
        (self.root / "lib/helper.py").write_text("# header\n\n" + self.HELPER, encoding="utf-8")
        self.git("add", "lib/helper.py")
        result = docanchor.hook_commit(self.root, self.config, commit)
        self.assertNotIn("hookSpecificOutput", result)
        self.assertIn("staged", result["systemMessage"])
        staged = set(self.git("diff", "--cached", "--name-only").split())
        self.assertEqual(staged, {"lib/helper.py", "docs/architecture/README.md", "docs/architecture/.docanchor-state.json"})
        self.assertIn("helper.py#L3-L4", (self.docs / "README.md").read_text(encoding="utf-8"))

    def test_commit_with_a_page_the_user_already_edited_is_held_not_half_staged(self):
        commit = {"session_id": "e", "tool_input": {"command": "git commit -m 'feat: x'"}}
        docanchor.hook_session_start(self.root, self.config, commit)
        (self.root / "lib/helper.py").write_text("# header\n\n" + self.HELPER, encoding="utf-8")
        self.git("add", "lib/helper.py")
        with open(self.docs / "README.md", "a", encoding="utf-8") as file:
            file.write("\nMy own unfinished edit.\n")
        held = docanchor.hook_commit(self.root, self.config, commit)["hookSpecificOutput"]
        self.assertEqual(held["permissionDecision"], "deny")
        self.assertEqual(self.git("diff", "--cached", "--name-only").split(), ["lib/helper.py"],
                         "the state file alone would put new link records beside the page's old links")
        reason = held["permissionDecisionReason"]
        for name in ("docs/architecture/README.md", ".docanchor-state.json"):
            self.assertIn(name.rsplit("/", 1)[-1], reason)
        self.assertIn("helper.py#L3-L4", (self.docs / "README.md").read_text(encoding="utf-8"), "the links were rewritten")

    def test_every_hold_names_pages_state_file_and_map(self):
        commit = {"session_id": "n", "tool_input": {"command": "git commit -am 'feat: x'"}}
        docanchor.hook_session_start(self.root, self.config, commit)
        (self.root / "lib/helper.py").write_text(self.HELPER.replace("return 1", "return 10"), encoding="utf-8")
        reasons = [docanchor.hook_commit(self.root, self.config, commit)["hookSpecificOutput"]["permissionDecisionReason"]]
        docanchor.brief(self.root, self.config, ["INDEX"])
        reasons.append(docanchor.hook_commit(self.root, self.config, commit)["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(len(reasons), 2)
        for reason in reasons:
            for name in ("pages", ".docanchor-state.json", "map.json"):
                self.assertIn(name, reason)
        docanchor.release_update_lock(self.root, {"INDEX"})
        self.git("checkout", "-q", "lib/helper.py")
        self.git("mv", "lib/helper.py", "lib/helper_v2.py")
        with open(self.docs / "README.md", "a", encoding="utf-8") as file:
            file.write("\nMy own unfinished edit.\n")
        held = docanchor.hook_commit(self.root, self.config, dict(commit, session_id="r"))["hookSpecificOutput"]
        self.assertIn("helper_v2.py", (self.docs / "README.md").read_text(encoding="utf-8"))
        self.assertIn("map.json", held["permissionDecisionReason"], "a renamed file can change the map")

    def test_commit_command_forms(self):
        for command in ("git --no-pager commit -m x", 'git -c user.name="A B" commit -m x',
                        "git -C 'my project' commit", "git -c core.editor=true commit"):
            self.assertTrue(docanchor.COMMIT_COMMAND.search(command), command)
        for command in ("git log --grep commit", "git --version", "git status && echo commit"):
            self.assertFalse(docanchor.COMMIT_COMMAND.search(command), command)

    def test_hook_input_is_read_as_utf8_whatever_the_console_encoding(self):
        project = self.root / "projé"
        project.mkdir()
        (project / "docs/architecture").mkdir(parents=True)
        (project / "docs/architecture/README.md").write_text("# Overview\n", encoding="utf-8")
        write_json(project / "docs/architecture/map.json", {"version": 1, "pages": [page(covers=[])]})
        raw = json.dumps({"cwd": str(project)}, ensure_ascii=False).encode("utf-8")
        console = io.TextIOWrapper(io.BytesIO(raw), encoding="latin-1")
        out = io.StringIO()
        with patch.object(docanchor.sys, "stdin", console), contextlib.redirect_stdout(out), \
                patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": ""}):
            docanchor.run_hook("session-start")
        self.assertIn("Pages live in `docs/architecture/`", out.getvalue())

    def test_commit_without_the_moved_code_does_not_stage_link_fixes(self):
        commit = {"session_id": "p", "tool_input": {"command": "git commit -m 'feat: x'"}}
        docanchor.hook_session_start(self.root, self.config, commit)
        (self.root / "lib/helper.py").write_text("# header\n\n" + self.HELPER, encoding="utf-8")
        (self.root / "other.txt").write_text("x\n", encoding="utf-8")
        self.git("add", "other.txt")
        held = docanchor.hook_commit(self.root, self.config, commit)["hookSpecificOutput"]
        self.assertEqual(held["permissionDecision"], "deny")
        self.assertEqual(self.git("diff", "--cached", "--name-only").split(), ["other.txt"],
                         "the commit's links must match the code it holds")

    def test_hooks_leave_links_of_a_page_under_update(self):
        docanchor.write_update_lock(self.root, {"INDEX": "0123456789"})
        (self.root / "lib/helper.py").write_text("# header\n\n" + self.HELPER, encoding="utf-8")
        docanchor.hook_stop(self.root, dict(self.config, autoUpdate="auto"), {"session_id": "u"})
        self.assertIn("helper.py#L1-L2", (self.docs / "README.md").read_text(encoding="utf-8"))


@unittest.skipUnless(shutil.which("git"), "Git is required for anchor tests")
class AnchorTests(Fixture):
    SOURCE = (
        "import os\n\n\n"
        "def validate(order):\n"
        "    if order.quantity < 1:\n"
        "        raise ValueError('quantity')\n"
        "    return order\n\n\n"
        "def unrelated():\n"
        "    return 1\n"
    )

    def setUp(self):
        super().setUp()
        (self.root / "src").mkdir()
        (self.root / "src/svc.py").write_text(self.SOURCE, encoding="utf-8")
        (self.root / "src/app.js").write_text("const a = 1;\nfunction go() {\n  return a;\n}\n", encoding="utf-8")
        self.handbook(
            "# Orders\n\nThe [validator](../../src/svc.py#L4-L7) rejects bad input.\n"
            "The [entry](../../src/app.js#L2-L4) starts it.\n",
            pages=[page(covers=["src/**"])],
        )
        subprocess.check_call(["git", "-C", str(self.root), "init", "-q"])
        docanchor.sync_pages(self.root, self.config, [], True)

    def changes(self):
        entry = docanchor.freshness(self.root, self.config)["needsSync"]
        return entry[0]["state"] if entry else "fresh", (entry[0]["changed"] if entry else [])

    def write(self, name, text):
        (self.root / name).write_text(text, encoding="utf-8")

    def test_fingerprint_is_identical_on_every_python_version(self):
        source = (
            "@cache\n"
            "async def load(key: str, *, retries=3) -> dict:\n"
            "    \"\"\"Load one key.\"\"\"\n"
            "    return {key: [x async for x in feed(key)]}\n"
        )
        (self.root / "src/stable.py").write_text(source, encoding="utf-8")
        record = docanchor.fingerprint_anchor(self.root, "src/stable.py", 2, 4)
        self.assertEqual(record["symbol"], "load")
        self.assertEqual(record["digest"], "30f06669a4")

    def test_records_python_symbol(self):
        record = docanchor.load_state(self.root / "docs/architecture")["pages"]["INDEX"]["anchors"]
        self.assertEqual([a.get("symbol") for a in record], ["go", "validate"])

    def test_c_family_symbols(self):
        source = (
            "import { type Order } from './order';\n"
            "// Submits one order.\n"
            "export async function submit(order: Order): Promise<string> {\n"
            "  if (order.quantity < 1) {\n"
            "    throw new Error('bad }');\n"
            "  }\n"
            "  return `id-${order.id}`;\n"
            "}\n\n"
            "export class Queue {\n"
            "  push(item: Order): void {\n"
            "    this.items.push(item);\n"
            "  }\n"
            "}\n"
            "export const LIMIT = { size: 5 };\n"
        )
        symbols = [s[:3] for s in docanchor.brace_symbols(source, ".ts")]
        self.assertEqual(symbols, [("submit", 3, 8), ("Queue", 10, 14), ("Queue.push", 11, 13), ("LIMIT", 15, 15)])
        rust = "pub struct Order<'a> { id: &'a str }\n\nimpl<'a> Order<'a> {\n    pub fn new(id: &'a str) -> Self {\n        let c = '{';\n        Order { id }\n    }\n}\n"
        self.assertEqual([s[:3] for s in docanchor.brace_symbols(rust, ".rs")],
                         [("Order", 1, 1), ("Order", 3, 8), ("Order.new", 4, 7), ("Order.new.c", 5, 5)])
        go = "func (s *Server) Start(port int) error {\n\tgo func() {\n\t}()\n\treturn nil\n}\n"
        self.assertEqual([s[:3] for s in docanchor.brace_symbols(go, ".go")], [("Start", 1, 5)])

    def test_comment_inside_symbol_moves_inner_and_whole_ranges(self):
        source = "def run(x):\n    a = 1\n    b = 2\n    c = 3\n    return a + b + c\n"
        self.write("src/inner.py", source)
        self.write("docs/architecture/README.md",
                   "# Orders\n\n[b](../../src/inner.py#L3-L4) and [run](../../src/inner.py#L1-L5).\n")
        docanchor.sync_pages(self.root, self.config, [], True)
        self.write("src/inner.py", source.replace("    b = 2\n", "    # why b\n    b = 2\n"))
        changes = {tuple(c["lines"]): c for c in self.changes()[1] if c.get("lines")}
        self.assertEqual(changes[(3, 4)]["change"], "evidence-moved")
        self.assertEqual(changes[(3, 4)]["newLines"], [4, 5])
        self.assertEqual(changes[(1, 5)]["newLines"], [1, 6])
        docanchor.fix_anchors(self.root, self.config)
        self.assertEqual(self.changes()[0], "review")

    def test_off_by_one_symbol_range_is_flagged(self):
        self.write("src/long.py", "\n\ndef long():\n" + "    x = 1\n" * 6 + "    return x\n")
        self.write("docs/architecture/README.md",
                   "# Orders\n\n[ok](../../src/long.py#L3-L10) [off](../../src/long.py#L2-L9) [part](../../src/long.py#L5-L6) "
                   "[blank](../../src/long.py#L2-L10) [over](../../src/long.py#L1-L11)\n")
        findings = [f for f in docanchor.check_documents(self.root, self.config)["findings"] if f["code"] == "anchor-offset"]
        self.assertEqual(len(findings), 1)
        self.assertIn("#L2-L9 cuts off part of `long` (#L3-L10)", findings[0]["message"])

    def test_links_to_a_path_with_a_space_are_rewritten_in_their_encoded_form(self):
        self.write("src/my svc.py", self.SOURCE)
        self.write("docs/architecture/README.md", "# Orders\n\nThe [validator](../../src/my%20svc.py#L4-L7) rejects bad input.\n")
        docanchor.sync_pages(self.root, self.config, [], True)
        self.write("src/my svc.py", "# header\n" + self.SOURCE)
        report = docanchor.fix_anchors(self.root, self.config)
        self.assertEqual([(item["from"], item["to"]) for item in report["fixed"]], [([4, 7], [5, 8])])
        text = (self.root / "docs/architecture/README.md").read_text(encoding="utf-8")
        self.assertIn("(../../src/my%20svc.py#L5-L8)", text)
        self.assertEqual(self.changes()[0], "review", "the page and the state agree again")

    def test_links_are_found_by_what_they_resolve_to(self):
        self.write("src/my svc.py", self.SOURCE)
        # Slashes written as %2F are a valid spelling of the same file.
        self.write("docs/architecture/README.md",
                   "# Orders\n\nThe [validator](..%2F..%2Fsrc%2Fmy%20svc.py#L4-L7) rejects bad input.\n")
        docanchor.sync_pages(self.root, self.config, [], True)
        self.write("src/my svc.py", "# header\n" + self.SOURCE)
        self.assertEqual(len(docanchor.fix_anchors(self.root, self.config)["fixed"]), 1)
        self.assertIn("(..%2F..%2Fsrc%2Fmy%20svc.py#L5-L8)", (self.root / "docs/architecture/README.md").read_text(encoding="utf-8"))

    def test_fixing_links_keeps_crlf_line_endings(self):
        page_path = self.root / "docs/architecture/README.md"
        original = page_path.read_bytes().replace(b"\n", b"\r\n")
        page_path.write_bytes(original)
        docanchor.sync_pages(self.root, self.config, [], True)
        self.write("src/svc.py", "# header\n" + self.SOURCE)
        docanchor.fix_anchors(self.root, self.config)
        self.assertEqual(page_path.read_bytes(), original.replace(b"#L4-L7", b"#L5-L8"),
                         "only the cited numbers change, and the CRLF line endings stay")

    def test_fixing_links_keeps_a_byte_order_mark(self):
        page_path = self.root / "docs/architecture/README.md"
        original = b"\xef\xbb\xbf" + page_path.read_bytes()
        page_path.write_bytes(original)
        docanchor.sync_pages(self.root, self.config, [], True)
        self.write("src/svc.py", "# header\n" + self.SOURCE)
        docanchor.fix_anchors(self.root, self.config)
        self.assertEqual(page_path.read_bytes(), original.replace(b"#L4-L7", b"#L5-L8"))

    def test_cited_link_to_a_non_ascii_path_follows_moved_code(self):
        self.write("src/café.py", self.SOURCE)
        code, output, _ = self.run_cli("cite", "src/café.py", "validate", "--from", "docs/architecture/README.md", "--json")
        self.assertEqual(code, 0)
        [entry] = json.loads(output)["symbols"]
        self.write("docs/architecture/README.md", f"# Orders\n\nThe [validator]({entry['link']}) rejects bad input.\n")
        docanchor.sync_pages(self.root, self.config, [], True)
        self.write("src/café.py", "# header\n" + self.SOURCE)
        report = docanchor.fix_anchors(self.root, self.config)
        self.assertEqual([(item["from"], item["to"]) for item in report["fixed"]], [([4, 7], [5, 8])])
        text = (self.root / "docs/architecture/README.md").read_text(encoding="utf-8")
        self.assertIn("(../../src/café.py#L5-L8)", text)

    def test_names_with_a_newline_do_not_shift_the_hashes_of_other_files(self):
        odd = self.root / "src/odd\nname.py"
        try:
            odd.write_text("x = 1\n", encoding="utf-8")
        except OSError as exc:
            self.skipTest(f"File name with a newline unavailable: {exc}")
        (self.root / "src/zeta.py").write_text("z = 1\n", encoding="utf-8")
        files = docanchor.project_files(self.root, self.root / "docs/architecture")
        expected = subprocess.check_output(["git", "-C", str(self.root), "hash-object", "src/zeta.py"]).decode().strip()[:10]
        self.assertEqual(files["src/zeta.py"], expected)
        self.assertNotIn("src/odd\nname.py", files)

    def test_cite_links_encode_spaces(self):
        self.write("src/my svc.py", self.SOURCE)
        code, output, _ = self.run_cli("cite", "src/my svc.py", "validate", "--from", "docs/architecture/README.md", "--json")
        self.assertEqual(code, 0)
        [entry] = json.loads(output)["symbols"]
        self.assertEqual(entry["link"], "../../src/my%20svc.py#L4-L7")
        code, output, _ = self.run_cli("cite", "src/svc.py", "missing")
        self.assertEqual(code, 1)
        self.assertTrue(output.startswith("Docanchor cite: FAIL\n"))

    def test_renamed_file_links_are_rewritten_and_renamed_symbol_is_hinted(self):
        self.git_commit()
        subprocess.check_call(["git", "-C", str(self.root), "mv", "src/svc.py", "src/service.py"])
        report = docanchor.fix_anchors(self.root, self.config)
        self.assertIn({"page": "docs/architecture/README.md", "id": "INDEX", "path": "src/svc.py",
                       "renamedTo": "src/service.py"}, report["fixed"])
        text = (self.root / "docs/architecture/README.md").read_text(encoding="utf-8")
        self.assertIn("../../src/service.py#L4-L7)", text)
        self.assertFalse([f for f in docanchor.check_documents(self.root, self.config)["findings"] if f["severity"] == "error"])
        self.assertNotIn("stale", self.changes()[0])
        self.write("src/service.py", self.SOURCE.replace("def validate", "def check_order"))
        removed = [c for c in self.changes()[1] if c["change"] == "symbol-removed"]
        self.assertEqual(removed[0]["renamedTo"], "check_order")

    def test_rename_to_a_path_with_a_space_writes_an_encoded_link(self):
        self.git_commit()
        subprocess.check_call(["git", "-C", str(self.root), "mv", "src/svc.py", "src/my svc.py"])
        report = docanchor.fix_anchors(self.root, self.config)
        self.assertEqual([item["renamedTo"] for item in report["fixed"]], ["src/my svc.py"])
        text = (self.root / "docs/architecture/README.md").read_text(encoding="utf-8")
        self.assertIn("(../../src/my%20svc.py#L4-L7)", text)
        self.assertFalse([f for f in docanchor.check_documents(self.root, self.config)["findings"] if f["severity"] == "error"])

    def test_renamed_link_written_with_percent_spaces_is_rewritten(self):
        self.write("src/my svc.py", self.SOURCE)
        self.write("docs/architecture/README.md", "# Orders\n\nThe [validator](../../src/my%20svc.py#L4-L7) rejects bad input.\n")
        docanchor.sync_pages(self.root, self.config, [], True)
        self.git_commit()
        subprocess.check_call(["git", "-C", str(self.root), "mv", "src/my svc.py", "src/new svc.py"])
        docanchor.fix_anchors(self.root, self.config)
        text = (self.root / "docs/architecture/README.md").read_text(encoding="utf-8")
        self.assertIn("(../../src/new%20svc.py#L4-L7)", text)

    def git_commit(self):
        subprocess.check_call(["git", "-C", str(self.root), "add", "."])
        subprocess.check_call(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "base"])

    def test_c_family_anchor_ignores_comments_and_follows_moves(self):
        self.write("src/app.js", "const a = 1;\nfunction go() {\n  return a; // explain\n}\n")
        self.assertEqual(self.changes()[0], "review")
        self.write("src/app.js", "// banner\n\nconst a = 1;\nfunction go() {\n  return a;\n}\n")
        self.assertIn({"path": "src/app.js", "lines": [2, 4], "symbol": "go", "change": "evidence-moved",
                       "newLines": [4, 6], "severity": "stale"}, self.changes()[1])
        self.write("src/app.js", "const a = 1;\nfunction go() {\n  return a + 1;\n}\n")
        self.assertEqual(self.changes()[1][0]["change"], "evidence-changed")

    def test_edit_outside_cited_evidence_is_review(self):
        self.write("src/svc.py", self.SOURCE.replace("return 1", "return 2"))
        state, changes = self.changes()
        self.assertEqual(state, "review")
        self.assertEqual(changes, [{"path": "src/svc.py", "change": "modified", "severity": "review"}])

    def test_comment_and_blank_line_inside_symbol_are_ignored(self):
        self.write("src/svc.py", self.SOURCE.replace("    return order\n", "    # checked\n\n    return order\n"))
        _, changes = self.changes()
        self.assertEqual([c["change"] for c in changes if c.get("symbol")], ["evidence-moved"], "the link now ends early")
        self.assertEqual([c["newLines"] for c in changes if c.get("symbol")], [[4, 9]])
        docanchor.fix_anchors(self.root, self.config)
        self.assertEqual(self.changes()[0], "review")

    def test_moved_symbol_reports_new_lines(self):
        self.write("src/svc.py", "# header\n# more\n" + self.SOURCE)
        state, changes = self.changes()
        self.assertEqual(state, "stale")
        self.assertIn({"path": "src/svc.py", "lines": [4, 7], "symbol": "validate", "change": "evidence-moved",
                       "newLines": [6, 9], "severity": "stale"}, changes)

    def test_changed_and_removed_symbol(self):
        self.write("src/svc.py", self.SOURCE.replace("< 1", "< 2"))
        self.assertEqual(self.changes()[1][0]["change"], "evidence-changed")
        self.write("src/svc.py", self.SOURCE.replace("def validate", "def check"))
        self.assertEqual(self.changes()[1][0]["change"], "symbol-removed")

    def test_fix_anchors_rewrites_moved_links(self):
        self.write("src/svc.py", "# header\n# more\n" + self.SOURCE)
        self.write("src/app.js", "// banner\nconst a = 1;\nfunction go() {\n  return a;\n}\n")
        report = docanchor.fix_anchors(self.root, self.config)
        self.assertEqual(sorted((f["path"], tuple(f["to"])) for f in report["fixed"]), [("src/app.js", (3, 5)), ("src/svc.py", (6, 9))])
        text = (self.root / "docs/architecture/README.md").read_text(encoding="utf-8")
        self.assertIn("../../src/svc.py#L6-L9)", text)
        self.assertIn("../../src/app.js#L3-L5)", text)
        state, changes = self.changes()
        self.assertEqual(state, "review")
        self.assertFalse([c for c in changes if c["severity"] == "stale"])
        self.assertEqual(docanchor.fix_anchors(self.root, self.config)["fixed"], [])

    def test_text_anchor_moves_and_changes(self):
        self.write("src/app.js", "// banner\nconst a = 1;\nfunction go() {\n  return a;\n}\n")
        moved = [c for c in self.changes()[1] if c["path"] == "src/app.js" and c["change"] == "evidence-moved"]
        self.assertEqual(moved[0]["newLines"], [3, 5])
        self.write("src/app.js", "const a = 1;\nfunction go() {\n  return a + 1;\n}\n")
        self.assertIn("evidence-changed", [c["change"] for c in self.changes()[1]])


@unittest.skipUnless(shutil.which("git"), "Git is required for reference and pointer tests")
class ReferenceAndPointerTests(Fixture):
    def setUp(self):
        super().setUp()
        (self.root / "src").mkdir()
        (self.root / "src/orders.py").write_text("def submit_order():\n    return 1\n", encoding="utf-8")
        write_json(self.root / "package.json", {"scripts": {"test": "x"}})
        subprocess.check_call(["git", "-C", str(self.root), "init", "-q"])
        self.handbook(
            "# Orders\n\nCall `submit_order()` from `src/orders.py`. Run `npm run test`.\n"
            "Old: `cancel_order()`, `src/gone.py`, `npm run build`. Ignore `origin/main` and `src/**`.\n",
            pages=[page(covers=["src/**"])],
        )
        subprocess.check_call(["git", "-C", str(self.root), "add", "."])

    def test_stale_references(self):
        findings = [f for f in docanchor.check_documents(self.root, self.config)["findings"] if f["code"] == "stale-reference"]
        self.assertEqual(sorted(f["message"] for f in findings), [
            "Path not found: src/gone.py",
            "Symbol not found in the repository: cancel_order()",
            "npm script not found in package.json: build",
        ])

    def test_ignored_never_tracked_and_historical_references(self):
        (self.root / ".gitignore").write_text("data/\n", encoding="utf-8")
        (self.root / "data").mkdir()
        (self.root / "tools").mkdir()
        (self.root / "tools/old").write_text("x", encoding="utf-8")
        subprocess.check_call(["git", "-C", str(self.root), "add", "."])
        subprocess.check_call(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@e",
                               "commit", "-qm", "init"])
        (self.root / "tools/old").unlink()
        text = ("# Orders\n\nData lives in `data/raw/`. `tools/list` is an MCP method.\n"
                "`tools/old` was removed. `tools/new.py` is a typo.\n")
        docs = self.handbook(text, pages=[page(covers=["src/**"])])
        (docs / "ADR-001.md").write_text("# ADR\n\n" + text, encoding="utf-8")
        (docs / "ADR-002.md").write_text("# ADR\n\n" + text, encoding="utf-8")
        pages = [page(covers=["src/**"]),
                 page("ADR-001.md", id="ADR-001", kind="decision", decisionStatus="accepted"),
                 page("ADR-002.md", id="ADR-002", kind="decision", decisionStatus="proposed")]
        write_json(docs / "map.json", {"version": 1, "pages": pages})
        findings = [(f["path"].rsplit("/", 1)[-1], f["message"])
                    for f in docanchor.check_documents(self.root, self.config)["findings"] if f["code"] == "stale-reference"]
        expected = ["Path not found: tools/new.py", "Path not found: tools/old"]
        self.assertEqual(sorted(m for p, m in findings if p == "README.md"), expected)
        self.assertEqual(sorted(m for p, m in findings if p == "ADR-002.md"), expected)
        self.assertFalse([m for p, m in findings if p == "ADR-001.md"])

    def test_file_pointer_once_per_page(self):
        payload = {"session_id": "p", "tool_input": {"file_path": str(self.root / "src/orders.py")}}
        with patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": str(self.root / ".data")}):
            first = docanchor.hook_file_pointer(self.root, self.config, payload)
            self.assertIn("docs/architecture/README.md", first["hookSpecificOutput"]["additionalContext"])
            self.assertIsNone(docanchor.hook_file_pointer(self.root, self.config, payload))
            other = {"session_id": "p", "tool_input": {"file_path": str(self.root / "package.json")}}
            self.assertIsNone(docanchor.hook_file_pointer(self.root, self.config, other))
            docs_page = {"session_id": "q", "tool_input": {"file_path": str(self.root / "docs/architecture/README.md")}}
            self.assertIsNone(docanchor.hook_file_pointer(self.root, self.config, docs_page))
            self.assertIsNone(docanchor.hook_file_pointer(self.root, dict(self.config, filePointers=False), dict(payload, session_id="r")))

    def test_static_map_has_no_stale_flags(self):
        docanchor.sync_pages(self.root, self.config, [], True)
        (self.root / "src/orders.py").write_text("def submit_order():\n    return 2\n", encoding="utf-8")
        live = docanchor.build_context(self.root, self.config)
        static = docanchor.build_context(self.root, self.config, live=False)
        self.assertIn("STALE", live)
        self.assertNotIn("STALE", static)
        self.assertIn("run the Docanchor `status` check", static)


class CommandLineTests(Fixture):
    COMMANDS = ("config", "check", "impact", "status", "brief", "sync", "context", "fix-anchors", "cite",
                "query", "precommit", "hook")

    def help_text(self, *args):
        stdout = io.StringIO()
        plain = patch.dict(os.environ, {"PYTHON_COLORS": "0", "NO_COLOR": "1", "COLUMNS": "80"})
        with plain, contextlib.redirect_stdout(stdout), self.assertRaises(SystemExit) as exit_info:
            docanchor.main([*args, "--help"])
        self.assertEqual(exit_info.exception.code, 0)
        return stdout.getvalue()

    def test_top_level_help_describes_every_command(self):
        text = self.help_text()
        for name in self.COMMANDS:
            line = re.search(rf"^    {re.escape(name)}(?:\s+(\S.*))?\n(?:\s{{8,}}(\S.*))?", text, re.M)
            self.assertIsNotNone(line, name)
            self.assertTrue(line.group(1) or line.group(2), f"{name} has no one-line help")

    def test_each_command_help_has_a_description_and_explains_every_argument(self):
        for name in self.COMMANDS:
            with self.subTest(command=name):
                text = self.help_text(name)
                description = text.split("\n\n")[1]
                self.assertFalse(description.startswith(("positional arguments", "optional arguments", "options")),
                                 f"{name} --help has no description")
                lines = text.splitlines()
                for index, line in enumerate(lines):
                    if not re.match(r"^  [-{a-z]", line):
                        continue
                    described = re.search(r"\S {2,}\S", line.strip()) or (
                        index + 1 < len(lines) and re.match(r"^ {8,}\S", lines[index + 1]))
                    self.assertTrue(described, f"{name} --help lists {line.strip()!r} without a description")

    def test_page_text_has_plain_newlines_and_exact_text_keeps_them(self):
        path = self.root / "page.md"
        path.write_bytes(b"\xef\xbb\xbfa\r\nb\rc\n")
        self.assertEqual(docanchor.read_text(path), "a\nb\nc\n")
        self.assertEqual(docanchor.read_text(path, exact=True), "\ufeffa\r\nb\rc\n")

    def test_page_that_is_not_utf8_is_named_in_the_error(self):
        docs = self.handbook()
        (self.root / "src").mkdir()
        (self.root / "src/app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        text = b"# Overview\n\nLatin-1 text \xff runs [app](../../src/app.py#L1-L2).\n"
        commands = (["check"], ["status"], ["brief"], ["sync", "--all"], ["fix-anchors"], ["query", "overview"], ["context"])
        # The bad byte is at offset 25 of the text: 11 + 1 + 13 bytes before it. A BOM adds 3.
        for prefix, where in ((b"", "line 3, byte 25"), (b"\xef\xbb\xbf", "line 3, byte 28")):
            (docs / "README.md").write_bytes(prefix + text)
            for args in commands:
                with self.subTest(command=args[0], bom=bool(prefix)):
                    code, _, stderr = self.run_cli(*args)
                    self.assertEqual(code, 2)
                    self.assertIn(str(docs / "README.md"), stderr)
                    self.assertIn(f"is not valid UTF-8 ({where})", stderr)
                    self.assertIn("Save it as UTF-8", stderr)


class SummaryTests(unittest.TestCase):
    def test_large_report_is_bounded_and_omissions_are_exact(self):
        findings = [{"path": f"page-{n}.md", "message": "x" * 1000} for n in range(1000)]
        full = {"command": "check", "ok": False, "findings": findings}
        summary = docanchor.bounded_report(full)
        self.assertLessEqual(len(json.dumps(summary).encode()), 6000)
        self.assertEqual(summary["totals"]["findings"], 1000)
        self.assertEqual(summary["omitted"]["findings"] + len(summary["findings"]), 1000)
        self.assertFalse(summary["ok"])
        self.assertEqual(full["findings"], findings)

    def test_huge_metadata_and_records(self):
        for report in (
            {"command": "config", "ok": True, "config": {"path": "x" * 20000}},
            {"command": "impact", "ok": False, "candidates": [{"path": "x" * 20000}]},
        ):
            summary = docanchor.bounded_report(report)
            self.assertLessEqual(len(json.dumps(summary).encode()), 6000)
            self.assertEqual(summary["ok"], report["ok"])


class ExampleTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("order_service", ROOT / "examples/order-service/order_service.py")
        self.service = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.service)
        self.db = self.service.connect()
        self.addCleanup(self.db.close)

    def test_repeat_returns_same_order(self):
        first = self.service.submit_order(self.db, "key", "BOOK", 2)
        self.assertEqual(first, self.service.submit_order(self.db, "key", "BOOK", 2))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 1)

    def test_conflict_preserves_original(self):
        self.service.submit_order(self.db, "key", "BOOK", 2)
        with self.assertRaises(self.service.RequestConflict):
            self.service.submit_order(self.db, "key", "OTHER", 3)
        self.assertEqual(self.db.execute("SELECT sku, quantity FROM orders").fetchone(), ("BOOK", 2))

    def test_invalid_input_never_writes(self):
        for key, sku, quantity in (("", "A", 1), ("k", "", 1), ("k", "A", True), ("k", "A", 0)):
            with self.subTest(quantity=quantity), self.assertRaises(ValueError):
                self.service.submit_order(self.db, key, sku, quantity)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()

"""Diagram evidence, diagram lint, and the wiki export.

The syntax cases were labeled with Mermaid's own parser: `bad` text does not render."""

import json
import os
import subprocess
import sys
import unittest

from test_docanchor import Fixture, docanchor, page, write_json


GOOD = [
    'flowchart LR\n A["foo(bar)"] --> B',
    "flowchart LR\n A([round]) --> B[(db)] --> C((c)) --> D{{h}} --> E[[s]] --> F[/p/]",
    "flowchart LR\n subgraph S\n A-->B\n end",
    "flowchart LR\n A -- get --> B[a/b, c: d]",
    "flowchart LR\n A-->send\n legend-->B",
    "flowchart LR\n A --> End",
    'flowchart LR\n A["one"] --> |"b(c)"| D(["x (y)"])',
    'flowchart LR\n A --> B(["x"])\n click A "http://x.y/a(b)"',
    "flowchart LR\n A -- end --> B\n A -. end .-> B\n A == end ==> B",
    'flowchart LR\n A@{ shape: rect, label: "Hi (x)" } --> B',
    'flowchart LR\n A["SELECT a|b (c)| d"] --> B',
    "flowchart LR\n subgraph X; A-->B; end",
    "sequenceDiagram\n A->>B: x;B->>A: y",
    "sequenceDiagram\n A->>B: x; %% c",
    'flowchart LR\n A["`Handler\n run(args[0])\n subgraph y\n end --> y`"] --> B',
    "flowchart LR\n accTitle: f(x(y))\n accDescr: Calls run(args[0])\n A --> B",
    "sequenceDiagram\n loop x\n A->>B: y\n END",
    "sequenceDiagram\n A->>B: x # y; z",
    "sequenceDiagram\n accTitle: a; b\n A->>B: x",
    "sequenceDiagram\n loop x; A->>B: y\n end;",
    "sequenceDiagram\n accDescr {\n loop over it\n }\n A->>B: x",
    "sequenceDiagram\n A->>B: call f(x) [y] {z}",
    "sequenceDiagram\n A->>B: hi#59; there",
    "sequenceDiagram\n alt x\n A->>B: y\n else z\n B->>A: q\n end",
]
BAD = [
    "flowchart LR\n A[foo(bar)] --> B",
    "flowchart LR\n A --> end",
    "flowchart LR\n end[Stop] --> B",
    "flowchart LR\n A{is {x}?} --> B",
    "flowchart LR\n subgraph S\n A-->B",
    "flowchart LR\n A -->|get(x)| B",
    'flowchart TD\n A[text "quoted" x] --> B',
    "sequenceDiagram\n A->>B: hi; there",
    "sequenceDiagram\n alt x\n A->>B: y",
]

DIAGRAM = """# Overview

Clear text.

```mermaid
flowchart LR
    A["Web app"] -->|"asks"| B["Limiter"]
    %% [A](../../src/a.py#L1-L2)
    %% [A -> B](../../src/b.py#L1-L2)
    %% [B](../../src/b.py#L1-L2)
```
"""


def codes(body):
    return [code for _, code, _ in docanchor.diagram_problems(body, 1)]


class DiagramTests(Fixture):
    def project(self, text=DIAGRAM):
        (self.root / "src").mkdir(exist_ok=True)
        # Bytes, because Git for Windows would turn CRLF into LF when a test commits after the sync.
        (self.root / "src/a.py").write_bytes(b"def web():\n    return 1\n")
        (self.root / "src/b.py").write_bytes(b"def limit():\n    return 10\n")
        docs = self.handbook(text)
        self.assertEqual(self.run_cli("sync", "--all")[0], 0)
        return docs

    def test_syntax_traps_match_the_mermaid_parser(self):
        for body in GOOD:
            with self.subTest(body=body):
                self.assertEqual(codes(body), [])
        for body in BAD:
            with self.subTest(body=body):
                self.assertIn("diagram-syntax", codes(body))

    def test_evidence_must_name_a_part_of_the_diagram(self):
        flow = "flowchart LR\n A --> B\n %% [{}](a.py)"
        self.assertEqual(codes(flow.format("A -> B")), [])
        self.assertEqual(codes(flow.format("C")), ["diagram-evidence"])
        for name in ("A -.-> B", "A ==> B", "A --- B", "A <--> B", "B, A"):
            self.assertEqual(codes(flow.format(name)), [], name)
        for name in ("Überweisung", "支付", "1a", "tb", "Shop"):
            self.assertEqual(codes(f"flowchart LR\n subgraph Shop\n A --> {name}\n end\n %% [{name}](a.py)"), [], name)
        self.assertEqual(codes('flowchart LR\n A["Old name"] --> B\n %% [Old](a.py)'), ["diagram-evidence"])
        self.assertEqual(codes("---\ntitle: x\n---\nsequenceDiagram\n A->>B: x\n %% [1](a.py)"), [])
        self.assertEqual(codes("sequenceDiagram\n A->>B: x; B->>A: y\n %% [2](a.py)"), [])
        self.assertEqual(codes('%%{init: {\n "theme": "dark"\n}}%%\nsequenceDiagram\n A->>B: x\n %% [1](a.py)'), [])
        steps = "sequenceDiagram\n A->>B: x\n B-->>A: y\n %% [{}](a.py)"
        self.assertEqual(codes(steps.format("1, 2")), [])
        self.assertEqual(codes(steps.format("3")), ["diagram-evidence"])
        self.assertEqual(codes(steps.format("0")), ["diagram-evidence"])
        self.assertEqual(codes("stateDiagram-v2\n [*] --> Open\n %% [Open](a.py)"), [])

    def test_status_names_the_drawn_part_whose_code_changed(self):
        self.project()
        self.assertEqual(self.run_cli("status", "--fail-on-stale")[0], 0)
        (self.root / "src/b.py").write_text("def limit():\n    return 99\n")
        report = json.loads(self.run_cli("status", "--json")[1])
        [change] = [c for c in report["needsSync"][0]["changed"] if c["severity"] == "stale"]
        self.assertEqual((change["path"], change["drawnAs"]), ("src/b.py", ["A -> B", "B"]))
        self.assertIn("(diagram: A -> B, B)", self.run_cli("status")[1])
        self.assertIn("(in the diagram: A -> B, B)", self.run_cli("brief")[1])

    def test_a_moved_link_in_a_diagram_is_repaired(self):
        docs = self.project()
        (self.root / "src/b.py").write_text("import os\n\n\ndef limit():\n    return 10\n")
        self.assertEqual(self.run_cli("fix-anchors")[0], 0)
        text = (docs / "README.md").read_text()
        self.assertEqual(text.count("b.py#L4-L5"), 2)
        self.assertIn("%% [A](../../src/a.py#L1-L2)", text)

    def test_a_broken_link_in_a_diagram_is_an_error(self):
        self.project()
        (self.root / "src/b.py").unlink()
        code, output, _ = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("src/b.py", output)

    def test_an_ordinary_comment_is_not_evidence(self):
        docs = self.project()
        text = DIAGRAM.replace("    %% [A](../../src/a.py#L1-L2)\n", "    %% see (../../src/gone.py) [x](../../gone.py)\n")
        (docs / "README.md").write_text(text)
        self.assertNotIn("gone.py", self.run_cli("check")[1])


class ExportTests(Fixture):
    project = DiagramTests.project

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       check=True, capture_output=True)

    def export(self, *args):
        code, output, error = self.run_cli("export", *args)
        self.assertEqual(code, 0, output + error)
        return self.root / "handbook-site"

    def test_the_handbook_is_not_changed_and_links_open_the_commit(self):
        docs = self.project(DIAGRAM + "\nSee [the limit](../../src/b.py#L1-L2) and `[code](../../src/b.py)`.\n")
        self.git("init", "-q")
        self.git("remote", "add", "origin", "https://user:secret-token@github.com/acme/shop.git")
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        commit = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        before = {path.name: path.read_bytes() for path in docs.iterdir()}
        out = self.export()
        self.assertEqual({path.name: path.read_bytes() for path in docs.iterdir()}, before)
        text = (out / "docs/index.md").read_text()
        base = f"https://github.com/acme/shop/blob/{commit}/src/b.py#L1-L2"
        self.assertIn(f"[the limit]({base})", text)
        self.assertIn("`[code](../../src/b.py)`", text)
        self.assertIn(f'click B href "{base}"', text)
        self.assertIn(f"[Web app]({base.replace('b.py', 'a.py')})", text)
        self.assertNotIn("%% [", text)
        self.assertIn("The code behind this page has not changed since its last check", text)
        self.assertFalse([path for path in out.rglob("*") if path.is_file() and b"secret-token" in path.read_bytes()])

    def test_a_changed_node_is_marked_in_each_format(self):
        self.project()
        (self.root / "src/b.py").write_text("def limit():\n    return 99\n")
        for form, sign in (("mkdocs", '!!! warning "This page can be out of date"'), ("sphinx", ":class: warning"), ("markdown", "> [!WARNING]")):
            out = self.root / form
            self.export("--to", form, "--out", form)
            text = (out / "docs/index.md").read_text()
            self.assertIn(sign, text)
            self.assertIn("class B docanchorChanged", text)
            self.assertIn("`src/b.py`", text)
            self.assertNotIn("](../../src", text)
            self.assertIn("Out of date", (out / "docs/handbook-status.md").read_text())

    def test_own_files_survive_and_old_pages_go(self):
        docs = self.project()
        (docs / "data.md").write_text("# Data\n\nText with a [link](README.md#overview).\n")
        write_json(docs / "map.json", {"version": 1, "pages": [page(), page("data.md", id="DATA", kind="data")]})
        out = self.export()
        self.assertIn("(index.md#overview)", (out / "docs/data.md").read_text())
        (out / "mkdocs.yml").write_text("INHERIT: docanchor.yml\nsite_name: Mine\n")
        (out / "extra").mkdir()
        (out / "extra/guide.md").write_text("# Our guide\n")
        write_json(docs / "map.json", {"version": 1, "pages": [page()]})
        self.export()
        self.assertEqual((out / "mkdocs.yml").read_text(), "INHERIT: docanchor.yml\nsite_name: Mine\n")
        self.assertFalse((out / "docs/data.md").exists())
        self.assertEqual((out / "docs/guide.md").read_text(), "# Our guide\n")
        self.assertIn('"Our guide": "guide.md"', (out / "docanchor.yml").read_text())

    def test_unsafe_targets_are_refused(self):
        self.project()
        (self.root / "mine").mkdir()
        (self.root / "mine/notes.txt").write_text("keep")
        for out in (".", "docs", "docs/architecture/site", "..", "mine"):
            with self.subTest(out=out):
                self.assertEqual(self.run_cli("export", "--out", out)[0], 2)
        self.assertEqual((self.root / "mine/notes.txt").read_text(), "keep")
        self.assertEqual(self.run_cli("export", "--source-url", "javascript:{path}")[0], 2)
        self.assertEqual(self.run_cli("export", "--source-url", 'https://h/{path}" onclick="x')[0], 2)

    @unittest.skipIf(os.name == "nt", "needs symbolic links")
    def test_links_in_the_export_folder_are_not_followed(self):
        self.project()
        victim = self.root / "victim.txt"
        for name in ("docs/index.md", "docanchor.yml", ".docanchor-export.json", ".gitignore"):
            with self.subTest(name=name):
                out = self.export()
                victim.write_text("keep")
                (out / name).unlink()
                (out / name).symlink_to(victim)
                self.assertEqual(self.run_cli("export")[0], 2)
                self.assertEqual(victim.read_text(), "keep")
                (out / name).unlink()
                write_json(out / ".docanchor-export.json", {"to": "mkdocs", "files": []})

    def test_a_crafted_list_of_files_deletes_nothing_outside(self):
        self.project()
        out = self.export()
        (self.root / "keep.txt").write_text("keep")
        write_json(out / ".docanchor-export.json", {"to": "mkdocs", "files": ["docs/../../keep.txt", "mkdocs.yml"]})
        self.run_cli("export")
        self.assertTrue((self.root / "keep.txt").exists())
        self.assertTrue((out / "mkdocs.yml").exists())

    def test_remote_addresses(self):
        web = docanchor.load_export().web_address
        for remote, expected in {
            "git@github.com:acme/shop.git": ("github.com", "acme/shop"),
            "ssh://git@gitlab.example.com:2222/a/b/c.git": ("gitlab.example.com", "a/b/c"),
            "https://u:p@bitbucket.org/acme/shop": ("bitbucket.org", "acme/shop"),
            "https://git.example.com:8443/acme/shop.git": ("git.example.com:8443", "acme/shop"),
            "ssh://git@github.com:o/r.git": ("", ""), "/srv/git/shop.git": ("", ""), "C:/work/shop": ("", ""), "": ("", ""),
        }.items():
            with self.subTest(remote=remote):
                self.assertEqual(web(remote), expected)

    def test_front_matter_stays_first_and_lists_get_a_blank_line(self):
        self.project("---\ntitle: X\n---\n\n# Overview\n\nThree parts:\n- one\n- two\n\n```text\nplain:\n- not a list\n```\n")
        text = (self.export() / "docs/index.md").read_text()
        self.assertTrue(text.startswith("---\ntitle: X\n---\n"))
        self.assertIn("Three parts:\n\n- one\n- two\n", text)
        self.assertIn("plain:\n- not a list\n", text)

    def test_a_cloned_export_can_run_again(self):
        self.project()
        out = self.export()
        for path in (out / "docanchor.yml", out / ".docanchor-export.json", *(out / "docs").iterdir()):
            path.unlink()
        self.export()
        self.assertTrue((out / "docs/index.md").is_file())
        self.assertEqual(self.run_cli("export", "--to", "sphinx")[0], 2)

    def test_fences_keep_their_shape(self):
        plain = "flowchart LR\n    A --> B"
        listed = "# Overview\n\n- one\n\n  ```mermaid\n  flowchart LR\n      A --> B\n      %% [A](../../src/a.py#L1-L2)\n  ```\n\n  After.\n"
        self.project(listed)
        text = (self.export() / "docs/index.md").read_text()
        self.assertIn("      A --> B\n  ```\n\n  *Code behind this diagram: A.*\n", text)
        self.assertTrue(text.endswith("\n  After.\n"))
        for fence in (f"````mermaid\n{plain}\n````\n", f"~~~~mermaid\n{plain}\n~~~~\n", "```mermaid\n\n```\n", "```mermaid\n```\n", f"```mermaid\n{plain}\n"):
            with self.subTest(fence=fence):
                (self.root / "docs/architecture/README.md").write_text(f"# Overview\n\n{fence}")
                text = (self.export() / "docs/index.md").read_text()
                self.assertTrue(text.endswith(fence), text)

    def test_unusual_links_are_exported(self):
        self.project("# A `docanchor` CLI\n\n[![b](i.png)](../../src/a.py) and [arr[0]](../../src/a.py) and [t](../../src/a.py 'x')\n"
                     "and [the\ncode](../../src/a.py) <a href=\"../../src/a.py\">x</a>\n\n[^1]: The store keeps rows.\n")
        text = (self.export("--source-url", "https://h/{path}") / "docs/index.md").read_text()
        self.assertEqual(text.count("https://h/src/a.py"), 5)
        self.assertNotIn("../../src", text)
        self.assertIn("[^1]: The store keeps rows.", text)
        self.assertIn('"A docanchor CLI": "index.md"', (self.root / "handbook-site/docanchor.yml").read_text())

    def test_overlapping_and_dead_links(self):
        self.project()
        (self.root / "docs/architecture/README.md").write_text("# Overview\n\n[note]: [y](../../src/a.py) more\n\nSee [gone](../../src/gone.py).\n")
        code, output, _ = self.run_cli("export", "--source-url", "https://h/{path}")
        self.assertEqual(code, 0)
        text = (self.root / "handbook-site/docs/index.md").read_text()
        self.assertIn("[note]: [y](https://h/src/a.py) more", text)
        self.assertIn("See gone.", text)
        self.assertIn("1 broken link(s)", output)
        self.assertNotIn("no Git remote", output)

    def test_notes_say_only_what_is_known(self):
        self.project("# Overview\n\n[one](../../src/a.py#L1-L2) and [all](../../src/a.py)\n")
        with (self.root / "src/a.py").open("a") as file:
            file.write("\n\nX = 1\n")
        text = (self.export() / "docs/index.md").read_text()
        self.assertIn("No line range that it cites changed.", text)
        self.assertNotIn("has not changed", text)

    def test_extra_files_cannot_replace_the_configuration(self):
        self.project()
        out = self.export("--to", "sphinx")
        (out / "docs/conf.py").write_text("mine = 1\n")
        (out / "extra").mkdir()
        (out / "extra/conf.py").write_text("other = 1\n")
        self.assertEqual(self.run_cli("export", "--to", "sphinx")[0], 2)
        self.assertEqual((out / "docs/conf.py").read_text(), "mine = 1\n")
        (out / "extra/conf.py").unlink()
        (out / "extra/handbook-status.md").write_text("# Ours\n")
        self.export("--to", "sphinx")
        self.assertEqual((out / "docs/index.md").read_text().count("handbook-status"), 1)
        self.assertEqual((out / "docs/handbook-status.md").read_text(), "# Ours\n")

    def test_every_page_gets_a_title(self):
        docs = self.project()
        texts = {"a.md": "Guide\n=====\n\nText.\n", "b.md": "---\ntitle: 'From matter'\n---\n\nText.\n", "c-d.md": "## Part\n\nText.\n"}
        for name, text in texts.items():
            (docs / name).write_text(text)
        pages = [page(), *(page(name, id=name[0].upper(), kind="data") for name in texts)]
        write_json(docs / "map.json", {"version": 1, "pages": [*pages, page("gone.md", id="GONE")]})
        out = self.export()
        self.assertTrue((out / "docs/a.md").read_text().startswith("Guide\n=====\n\n!!! warning"))
        self.assertIn("---\n\n# From matter\n\n!!! warning", (out / "docs/b.md").read_text())
        self.assertTrue((out / "docs/c-d.md").read_text().startswith("\n# C d\n"))
        nav = (out / "docanchor.yml").read_text()
        for title in ("Guide", "From matter", "C d"):
            self.assertIn(f'"{title}": ', nav)
        self.assertNotIn("gone.md", nav)

    def test_the_portable_script_exports_too(self):
        self.project()
        script = docanchor.PLUGIN_ROOT.parents[1] / "skills/docanchor/scripts/docanchor.py"
        result = subprocess.run([sys.executable, str(script), "export", "--root", str(self.root)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()

"""One year of real commits in popular public repositories. No model.

Each function is cited as it stood in an old commit. The checker then judges the citation against a
commit about a year later. The expected answer comes from tree-sitter grammars, which share no code with
the checker: a function changed when its syntax tree changed, apart from comments and layout.
The "tuned" repositories were used to find and fix bugs in the checker. The "unseen" ones were added after
that. benchmarks/results/history-first-run.json has their first run, before any fix.
Repository code is parsed, never run.

Needs: pip install tree-sitter tree-sitter-python tree-sitter-typescript tree-sitter-javascript
tree-sitter-go tree-sitter-rust tree-sitter-java tree-sitter-kotlin tree-sitter-c tree-sitter-cpp
tree-sitter-c-sharp tree-sitter-swift tree-sitter-ruby tree-sitter-php"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import importlib
import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import time

from language_benchmark import ROOT, docanchor


REPOS = json.loads((ROOT / "benchmarks/history-repos.json").read_text(encoding="utf-8"))
KEYWORDS = {"if", "for", "while", "switch", "catch"}  # names that a grammar invents when it cannot read a file
SKIP = re.compile(r"(^|/)(\w*tests?|__\w+__|specs?|\w*testing|vendor|third_party|bundled|node_modules|dist|bench\w*|examples?|fixtures?|"
                  r"deps|docs?\w*|generated|staging|migrations|src/test)(/|$)|[._-](test|spec|fixture)s?\.|(^|/)test_|zz_generated|\.pb\.|\.min\.|\.d\.ts$|Tests?\.\w+$", re.I)
SUFFIXES = {
    "python": {".py": "python"}, "typescript": {".ts": "typescript", ".tsx": "tsx"}, "javascript": {".js": "javascript"},
    "go": {".go": "go"}, "rust": {".rs": "rust"}, "java": {".java": "java"}, "kotlin": {".kt": "kotlin"},
    "c": {".c": "c"}, "c++": {".cpp": "cpp", ".h": "cpp"}, "c#": {".cs": "c_sharp"}, "swift": {".swift": "swift"},
    "ruby": {".rb": "ruby"}, "php": {".php": "php"},
}
FUNCTIONS = {
    "function_definition", "function_declaration", "generator_function_declaration", "method_definition", "method_declaration",
    "function_item", "constructor_declaration", "method", "singleton_method",
}
SCOPES = re.compile(r"class|struct|interface|impl|trait|module|namespace|object|enum|extension|protocol|mod_item")
ATTRIBUTES = {"attribute_item", "decorator", "annotation"}
OUTER = {"decorated_definition", "export_statement", "template_declaration"}


def parser(grammar: str):
    tree_sitter = importlib.import_module("tree_sitter")
    module = importlib.import_module("tree_sitter_" + {"tsx": "typescript"}.get(grammar, grammar))
    load = {"typescript": "language_typescript", "tsx": "language_tsx", "php": "language_php"}.get(grammar, "language")
    return tree_sitter.Parser(tree_sitter.Language(getattr(module, load)()))


def label(node) -> str:
    """The declared name, with what tells two declarations of one name apart."""
    if node.type == "impl_item" or "extension" in node.type:
        body = node.child_by_field_name("body")
        return node.text[: (body.start_byte - node.start_byte) if body else 80].decode("utf-8", "replace").strip()
    parts = []
    for field in ("receiver", "name", "declarator"):
        child = node.child_by_field_name(field)
        while child is not None and field == "declarator" and child.child_by_field_name("declarator") is not None:
            child = child.child_by_field_name("declarator")
        if child is not None:
            text = child.text.decode("utf-8", "replace")
            parts.append(re.sub(r"^\(\s*\w+\s+|[()\s]", "", text) if field == "receiver" else text)
    if not parts:
        named = next((child for child in node.children if "identifier" in child.type), None)
        parts = [named.text.decode("utf-8", "replace")] if named else []
    return " ".join(parts)


def tree(node, out: list) -> list:
    """The syntax tree without comments, layout, and a comma before a closing bracket."""
    children = [child for child in node.children if "comment" not in child.type]
    if not children:
        out.append(node.type if not node.is_named and not node.text else node.text)
        return out
    out.append("(" + node.type)
    for place, child in enumerate(children):
        if child.type == "," and place + 1 < len(children) and children[place + 1].type in {")", "]", "}"}:
            continue
        tree(child, out)
    out.append(")")
    return out


def functions(parse, text: str) -> dict[tuple, list]:
    """{(scopes..., name): [(first line, last line, tree, broken)]}."""
    found: dict[tuple, list] = {}

    def visit(node, scope, outer):
        above: list = []  # attributes before a declaration belong to it, wherever the grammar puts them
        for child in node.children:
            if child.type in ATTRIBUTES:
                tree(child, above)
                continue
            holder = outer if node.type in OUTER and outer is not None else child
            if child.type in FUNCTIONS and any(re.search("body|block|compound", c.type) for c in child.children):
                key = (*scope, label(child))
                last = holder.end_point.row + (1 if holder.end_point.column else 0)
                found.setdefault(key, []).append((holder.start_point.row + 1, last, tree(holder, list(above)), holder.has_error))
                visit(child, key, None)
            elif SCOPES.search(child.type) and child.child_count:
                visit(child, (*scope, label(child)), None)
            else:
                visit(child, scope, holder if child.type in OUTER else None)
            if "comment" not in child.type:
                above = []

    visit(parse.parse(text.encode("utf-8")).root_node, (), None)
    return found


def show(folder: Path, commit: str, name: str) -> str | None:
    result = subprocess.run(["git", "-C", str(folder), "show", f"{commit}:{name}"], capture_output=True, check=False)
    try:
        return result.stdout.decode("utf-8") if result.returncode == 0 else None
    except UnicodeDecodeError:
        return None


def measure(job: tuple[dict, str, int, int, int]) -> dict:
    repo, cache, limit, seed, each = job
    sys.setrecursionlimit(20000)
    folder = Path(cache) / repo["name"].replace("/", "__")
    if not (folder / ".git").is_dir():
        subprocess.run(["git", "init", "-q", str(folder)], check=True)
    for commit in (repo["old"], repo["new"]):
        if subprocess.run(["git", "-C", str(folder), "cat-file", "-e", commit + "^{commit}"], capture_output=True, check=False).returncode:
            subprocess.run(["git", "-C", str(folder), "fetch", "-q", "--depth", "1", f"https://github.com/{repo['name']}.git", commit],
                           check=True, timeout=900)
    kinds = SUFFIXES[repo["language"]]
    parsers = {suffix: parser(grammar) for suffix, grammar in kinds.items()}
    listing = subprocess.run(["git", "-C", str(folder), "ls-tree", "-r", "--name-only", repo["old"]], capture_output=True, check=True)
    names = [n for n in listing.stdout.decode("utf-8", "replace").splitlines() if Path(n).suffix in kinds and not SKIP.search(n)]
    rng = random.Random(seed)
    rng.shuffle(names)
    row = {"repository": repo["name"], "set": repo["set"], "language": repo["language"], "old": repo["old"], "new": repo["new"], "functions": 0,
           "unchanged": 0, "kept": 0, "placed": 0, "changed": 0, "detected": 0, "gone": 0, "goneFlagged": 0,
           "lineLinkWrong": 0, "unchangedLinkWrong": 0, "fileChanged": 0, "seconds": 0.0, "disagreements": []}
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        for name in names:
            if row["functions"] >= limit:
                break
            before = show(folder, repo["old"], name)
            if before is None or len(before) > 400_000:
                continue
            parse, path = parsers[Path(name).suffix], root / ("case" + Path(name).suffix)
            picks = sorted((key, spans[0]) for key, spans in functions(parse, before).items()
                           if len(spans) == 1 and not spans[0][3] and 3 <= spans[0][1] - spans[0][0] + 1 <= 80
                           and re.search(r"\w", key[-1]) and key[-1] not in KEYWORDS)
            picks = rng.sample(picks, min(each, len(picks)))
            after = show(folder, repo["new"], name) if picks else None
            now = functions(parse, after) if after is not None else {}
            for key, (first, last, shape, _) in picks:
                spans = now.get(key, [])
                if len(spans) > 1 or (spans and spans[0][3]):
                    continue  # the parser cannot give one answer
                path.write_bytes(before.encode("utf-8"))
                record = docanchor.fingerprint_anchor(root, path.name, first, last)
                if after is None:
                    path.unlink()
                else:
                    path.write_bytes(after.encode("utf-8"))
                started = time.perf_counter()
                change = docanchor.check_anchor(root, record)
                row["seconds"] += time.perf_counter() - started
                flagged = bool(change) and change["change"] != "evidence-moved"
                place = change["newLines"] if change and not flagged else [first, last]
                row["functions"] += 1
                row["fileChanged"] += before != after
                cited = before.split("\n")[first - 1:last]
                wrong = after is None or after.split("\n")[first - 1:last] != cited
                if spans and spans[0][2] == shape and list(spans[0][:2]) == [first, last]:
                    wrong = False  # Only a comment or layout differs, and the lines are still the right ones.
                row["lineLinkWrong"] += wrong
                if not spans:
                    # The full name is gone. Right: a flag, or the same text found at the new lines.
                    there = (after or "").split("\n")[place[0] - 1:place[1]]
                    truth, right = "gone", flagged or [line.strip() for line in there] == [line.strip() for line in cited]
                    row["gone"] += 1
                    row["goneFlagged"] += right
                elif spans[0][2] == shape:
                    truth, right = "unchanged", not flagged and place == [spans[0][0], spans[0][1]]
                    row["unchanged"] += 1
                    row["unchangedLinkWrong"] += wrong
                    row["kept"] += not flagged
                    row["placed"] += right
                else:
                    truth, right = "changed", flagged
                    row["changed"] += 1
                    row["detected"] += flagged
                if not right:
                    row["disagreements"].append({"file": name, "function": key[-1], "lines": [first, last], "parser": truth,
                                                 "now": list(spans[0][:2]) if spans else None, "docanchor": change})
    row["seconds"] = round(row["seconds"], 3)
    return row


def main() -> int:
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--cache", type=Path, default=ROOT / ".cache/history-repos", help="Where to keep the fetched commits")
    options.add_argument("--limit", type=int, default=4000, help="Functions per repository (default 4000)")
    options.add_argument("--each", type=int, default=12, help="Most functions from one file (default 12)")
    options.add_argument("--seed", type=int, default=11, help="Which files and functions to pick (default 11)")
    options.add_argument("--only", help="One repository, such as django/django")
    options.add_argument("--output", type=Path, default=ROOT / "benchmarks/results/history.json")
    options.add_argument("--jobs", type=int, default=5, help="Processes (default 5)")
    args = options.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(measure, [(repo, str(args.cache), args.limit, args.seed, args.each) for repo in REPOS if args.only in (None, repo["name"])]))
    keys = [key for key, value in rows[0].items() if isinstance(value, (int, float))]
    def add(chosen):
        return {key: round(sum(row[key] for row in chosen), 3) for key in keys}

    total = add(rows)
    sets = {name: add([row for row in rows if row["set"] == name]) for name in ("unseen", "tuned")}
    if not args.only:
        args.output.write_text(json.dumps({"seed": args.seed, "limit": args.limit, "total": total, "sets": sets, "rows": rows}, indent=1) + "\n", encoding="utf-8")
    ends = [dict(sets[name], language="", repository=f"**{name}**") for name in sets] + [dict(total, language="", repository="**All**")]
    print("| Repository | Language | Functions | Changed: flagged | Gone or renamed: flagged or followed | Unchanged: kept | Right new lines | Plain line link wrong |")
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    for row in [*rows, *ends]:
        print(f"| {row['repository']} | {row['language']} | {row['functions']} | {row['detected']} of {row['changed']} | {row['goneFlagged']} of {row['gone']} | "
              f"{row['kept']} of {row['unchanged']} | {row['placed']} of {row['unchanged']} | {row['lineLinkWrong']} of {row['functions']} |")
    if args.only:
        print(json.dumps(rows[0]["disagreements"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Drift accuracy on pinned public repositories in thirteen languages. No model.

Citations and expected answers do not come from the checker. A function is found by its layout:
a line that opens a block, up to the first later line with the same indentation that closes it.
Each edit has one known answer, and the expected new line range is computed from the edit itself.
Two simple baselines run on the same edits. Repository code is read, never run."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import importlib.util
import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("docanchor", ROOT / "plugins/docanchor/scripts/docanchor.py")
docanchor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(docanchor)

REPOS = json.loads((ROOT / "benchmarks/repos.json").read_text(encoding="utf-8"))
SKIP = re.compile(r"(^|/)(tests?|__tests__|specs?|vendor|third_party|bundled|node_modules|dist|bench\w*|examples?|fixtures?)(/|$)|[._]test\.|\.min\.|\.d\.ts$", re.I)
HASH_COMMENTS = {"python", "ruby"}
CLOSE = {"python": None, "ruby": "end"}
OPEN = {
    "python": re.compile(r"^(\s*)(?:async\s+)?def\s+\w+.*:\s*$"),
    "ruby": re.compile(r"^(\s*)def\s+[\w.?!=]+"),
    "go": re.compile(r"^(\s*)func\b.*\{$"),
    "rust": re.compile(r"^(\s*)(?:pub(?:\([^)]*\))?\s+)?(?:const\s+|unsafe\s+|async\s+)*fn\b.*\{$"),
    "kotlin": re.compile(r"^(\s*)(?:[a-z]+\s+)*fun\b.*\{$"),
    "php": re.compile(r"^(\s*)(?:[a-z]+\s+)*function\b.*\{$"),
}
CALLABLE = re.compile(r"^(\s*)(?!.*\b(?:if|for|while|switch|catch|else|do|return|new|namespace|class|struct|enum|interface|union|extern)\b)[\w<].*\(.*\{$")
ALLMAN = re.compile(r"^(\s*)(?!.*\b(?:if|for|while|switch|catch|else|do|return|new|using|lock|foreach)\b)[\w<].*\)$")
CONTROL = re.compile(r"^(?:if|for|while|switch|catch|else|do|return|try|with)\b")


def fetch(repo: dict, cache: Path) -> Path:
    target = cache / repo["name"].replace("/", "__")
    git = ["git", "-C", str(target)]
    if not (target / ".git").is_dir():
        target.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", str(target)], check=True)
    have = subprocess.run([*git, "cat-file", "-e", repo["commit"] + "^{commit}"], capture_output=True, check=False)
    if have.returncode:
        subprocess.run([*git, "fetch", "-q", "--depth", "1", f"https://github.com/{repo['name']}.git", repo["commit"]],
                       check=True, timeout=180)
    return target


def functions(language: str, lines: list[str]) -> list[tuple[int, int]]:
    """0-based first and last lines of functions, from indentation only."""
    pattern, close, found = OPEN.get(language, CALLABLE), CLOSE.get(language, "}"), []
    for i, line in enumerate(lines):
        match = pattern.match(line)
        if not match and i + 1 < len(lines) and (allman := ALLMAN.match(line)) and lines[i + 1].rstrip() == allman[1] + "{":
            match = allman
        if not match:
            continue
        indent = match[1]
        end = None
        for j in range(i + 1, min(len(lines), i + 45)):
            text = lines[j]
            if close is None:
                if text.strip() and not text.startswith(indent + " "):
                    break
                end = j if text.strip() else end
            elif text.rstrip() == indent + close:
                end = j
                break
            elif text.strip() and not text.startswith(indent) and not text.startswith("#"):
                break
        body = [text for text in lines[i + 1:end] if text.strip()] if end else []
        if end and len(body) >= 3:
            found.append((i, end))
    return found


def plain(line: str) -> bool:
    """A line without strings, comments, or continuations, so an edit in it has one meaning."""
    return bool(line.strip()) and not re.search(r"[\"'`#\\/]|\*", line)


def edits(language: str, lines: list[str], first: int, last: int) -> list[tuple[str, bool, list[str], tuple[int, int] | None]]:
    """(name, real, new lines, expected 0-based range of a harmless edit)."""
    comment = "#" if language in HASH_COMMENTS else "//"
    result = []
    top = 1 if lines[0].startswith(("<?php", "#!", "\ufeff")) else 0
    result.append(("lines added above", False, [*lines[:top], f"{comment} note", "", *lines[top:]], (first + 2, last + 2)))
    body = range(first + 1, last)
    # A statement starts after a line that ends one, outside strings and argument lists.
    starts = [i for i in body if plain(lines[i]) and plain(lines[i - 1]) and re.match(r"\s*\w", lines[i])
              and lines[i - 1].rstrip().endswith((";", "{", ":") if language not in {"ruby", "go", "kotlin"} else ("{", ")"))]
    pad = lambda i: re.match(r"\s*", lines[i])[0]  # noqa: E731
    if starts:
        i = starts[0]
        result.append(("comment added", False, [*lines[:i], f"{pad(i)}{comment} note", *lines[i:]], (first, last + 1)))
        result.append(("blank line added", False, [*lines[:i], "", *lines[i:]], (first, last + 1)))
        result.append(("comment at line end", False, [*lines[:i], f"{lines[i]}  {comment} note", *lines[i + 1:]], (first, last)))
    call = re.compile(r"^(\s*[\w.\s=]*?\w\()([\w.]+(?:, [\w.]+)+)(\)[;]?)$")
    for i in body if language != "ruby" else ():
        match = call.match(lines[i])
        if match and not CONTROL.match(lines[i].strip()) and not lines[i].rstrip().endswith("\\"):
            args = [f"{pad(i)}    {arg}" for arg in match[2].split(", ")]
            wrapped = [match[1], *[f"{arg}," for arg in args[:-1]], args[-1] + ("," if language == "go" else ""), pad(i) + match[3]]
            result.append(("arguments wrapped", False, [*lines[:i], *wrapped, *lines[i + 1:]], (first, last + len(wrapped) - 1)))
            break
    for name, pattern, new in (
        ("number changed", r"(?<![\w.])(\d+)(?![\w.])", lambda m: str(int(m[1]) + 7)),
        ("operator changed", r" (==|!=|<=|>=|&&|\|\|) ", lambda m: {"==": " != ", "!=": " == ", "<=": " < ", ">=": " > ", "&&": " || ", "||": " && "}[m[1]]),
        ("name changed", r"\b([a-z]\w{3,})\(", lambda m: f"{m[1]}Zz("),
    ):
        for i in body:
            if plain(lines[i]) and re.search(pattern, lines[i]):
                result.append((name, True, [*lines[:i], re.sub(pattern, new, lines[i], count=1), *lines[i + 1:]], None))
                break
    for i in body:
        match = re.search(r'"([A-Za-z][\w ,:/.-]{2,})"', lines[i])
        if match and not lines[i].strip().startswith((comment, "*", "/*")) and comment not in lines[i][:match.start()] and "/*" not in lines[i]:
            result.append(("string changed", True, [*lines[:i], lines[i][:match.start(1)] + "zz " + lines[i][match.start(1):], *lines[i + 1:]], None))
            break
    if starts and len(starts) > 1 and lines[starts[-1]].rstrip().endswith((";", ")")):
        i = starts[-1]
        result.append(("statement deleted", True, [*lines[:i], *lines[i + 1:]], None))
    outside = [i for i, line in enumerate(lines) if (i < first or i > last) and plain(line) and re.search(r"(?<![\w.])\d+(?![\w.])", line)]
    if outside:
        i = outside[0]
        result.append(("edit in other code", False, [*lines[:i], re.sub(r"(?<![\w.])(\d+)(?![\w.])", lambda m: str(int(m[1]) + 7), lines[i], count=1), *lines[i + 1:]], (first, last)))
    return result


def measure(job: tuple[dict, str, int]) -> dict:
    repo, cache, limit = job
    folder, language = fetch(repo, Path(cache)), repo["language"]
    listing = subprocess.run(["git", "-C", str(folder), "ls-tree", "-r", "--name-only", repo["commit"]], capture_output=True, check=True)
    names = [n for n in listing.stdout.decode("utf-8", "replace").splitlines() if n.endswith(tuple(repo["suffixes"])) and not SKIP.search(n)]
    rng = random.Random(7)
    rng.shuffle(names)
    row = {"repository": repo["name"], "commit": repo["commit"], "language": language, "functions": 0, "real": 0, "detected": 0,
           "harmless": 0, "flagged": 0, "placed": 0, "fileHashFlagged": 0, "rangeHashFlagged": 0, "rangeHashDetected": 0, "wrong": []}
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        for name in names:
            if row["functions"] >= limit:
                break
            shown = subprocess.run(["git", "-C", str(folder), "show", f"{repo['commit']}:{name}"], capture_output=True, check=True)
            try:
                text = shown.stdout.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if len(text) > 200_000 or "\r" in text:
                continue
            lines = text.splitlines()
            found = functions(language, lines)
            # Code inside a multi-line string is content: there, a "harmless" edit is a real one.
            found = [span for span in found if sum(line.count("`") for line in lines[:span[0]]) % 2 == 0]
            for first, last in rng.sample(found, min(4, len(found))):
                row["functions"] += 1
                path = root / ("case" + Path(name).suffix)
                path.write_text(text, encoding="utf-8")
                record = docanchor.fingerprint_anchor(root, path.name, first + 1, last + 1)
                cited = lines[first:last + 1]
                for kind, real, new, expected in edits(language, lines, first, last):
                    path.write_text("\n".join(new) + "\n", encoding="utf-8")
                    change = docanchor.check_anchor(root, record)
                    flagged = bool(change) and change["change"] != "evidence-moved"
                    range_flagged = new[first:last + 1] != cited
                    if real:
                        row["real"] += 1
                        row["detected"] += flagged
                        row["rangeHashDetected"] += range_flagged
                        right = flagged
                    else:
                        now = change["newLines"] if change and not flagged else [first + 1, last + 1]
                        placed = not flagged and now == [expected[0] + 1, expected[1] + 1]
                        row["harmless"] += 1
                        row["flagged"] += flagged
                        row["placed"] += placed
                        row["fileHashFlagged"] += 1
                        row["rangeHashFlagged"] += range_flagged
                        right = placed
                    if not right:
                        row["wrong"].append({"file": name, "lines": [first + 1, last + 1], "edit": kind, "got": change and change["change"]})
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache/benchmark-repos", help="Where to keep the fetched commits")
    parser.add_argument("--limit", type=int, default=100, help="Functions per repository (default 100)")
    parser.add_argument("--output", type=Path, default=ROOT / "benchmarks/results/languages.json")
    args = parser.parse_args()
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(measure, [(repo, str(args.cache), args.limit) for repo in REPOS]))
    keys = ("functions", "real", "detected", "harmless", "flagged", "placed", "fileHashFlagged", "rangeHashFlagged", "rangeHashDetected")
    total = {key: sum(row[key] for row in rows) for key in keys}
    args.output.write_text(json.dumps({"seed": 7, "limit": args.limit, "total": total, "rows": rows}, indent=1) + "\n", encoding="utf-8")
    print("| Language | Repository | Functions | Real edits detected | Harmless edits flagged | New lines right | Range hash flags |")
    print("|---|---|---:|---:|---:|---:|---:|")
    for row in [*rows, dict(total, language="**All**", repository="")]:
        print(f"| {row['language']} | {row['repository']} | {row['functions']} | {row['detected']} of {row['real']} | "
              f"{row['flagged']} of {row['harmless']} | {row['placed']} of {row['harmless']} | {row['rangeHashFlagged']} of {row['harmless']} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())

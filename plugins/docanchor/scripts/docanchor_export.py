"""Write the handbook as the source of a wiki. Standard library only, no model, no network.

The handbook is never changed. Each exported page gets a note that says whether the code it cites
changed since the last review. Links to source open at the exported commit, and diagrams open the
code behind them. Pages are generated again on every run. The site's own configuration is written
once and then belongs to the user."""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
from urllib.parse import quote, urlsplit


MANIFEST = ".docanchor-export.json"
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".avif"}
WORDS = {"fresh": "Current", "stale": "Out of date", "review": "Needs a look", "unsynced": "Not checked"}
STALE_STYLE = "stroke:#d97706,stroke-width:3px,stroke-dasharray:6 3"


class Source:
    """Links to files in the repository's web view."""

    def __init__(self, core, root: Path, template: str | None):
        self.core, self.folder, self.commit, self.template = core, core.repository_folder(root), "", None
        self.style = "github"
        inside = core.in_git(root)
        self.commit = (core.head_commit(root) or "") if inside else ""
        if template:
            if not re.match(r"https?://", template) or "{path}" not in template or re.search(r"[\s<>()\"]", template):
                raise core.DocanchorError("--source-url must be an http(s) URL with {path}, and can use {commit}")
            self.template = template
            host = urlsplit(template).hostname or ""
        else:
            try:
                remote = os.fsdecode(core.git(root, "remote", "get-url", "origin")).strip() if inside else ""
            except core.DocanchorError:
                remote = ""
            host, path = web_address(remote)
            if host and self.commit:
                middle = "/-/blob/" if "gitlab" in host else "/src/" if "bitbucket" in host else "/blob/"
                self.template = f"https://{host}/{path}{middle}{{commit}}/{{path}}"
        self.style = "gitlab" if "gitlab" in host else "bitbucket" if "bitbucket" in host else "github"

    def url(self, relative: str, fragment: str = "") -> str | None:
        if not self.template:
            return None
        path = quote((self.folder + relative).rstrip("/"), safe="/")
        span = self.core.LINE_FRAGMENT.fullmatch("#" + fragment) if fragment else None
        if span:
            first, last = span[1], span[3] or span[1]
            fragment = {"github": f"#L{first}" + (f"-L{last}" if last != first else ""),
                        "gitlab": f"#L{first}" + (f"-{last}" if last != first else ""),
                        "bitbucket": f"#lines-{first}" + (f":{last}" if last != first else "")}[self.style]
        elif fragment:
            fragment = "#" + quote(fragment, safe="")
        return self.template.replace("{commit}", self.commit or "HEAD").replace("{path}", path) + fragment


def web_address(remote: str) -> tuple[str, str]:
    """(host, project path) of a Git remote. User names, passwords, and tokens are left out."""
    match = re.fullmatch(r"(?:[\w.+-]+@)?([\w.-]+\.[A-Za-z]{2,}):(?!//)(.+)", remote)
    if match:
        host, path = match[1], match[2]
    else:
        parts = urlsplit(remote)
        if parts.scheme not in {"http", "https", "ssh", "git"} or not parts.hostname:
            return "", ""
        host, path = parts.hostname, parts.path
        if parts.port and parts.scheme in {"http", "https"}:
            host += f":{parts.port}"
    path = quote(path.strip("/").removesuffix(".git"), safe="/~")
    return (host, path) if path else ("", "")


def exported_name(core, page: dict, docs_prefix: str, taken: set[str]) -> str:
    """Where a page goes below the site's docs folder. README.md becomes index.md."""
    relative = page["_relative"]
    inside = relative.startswith(docs_prefix)
    name = PurePosixPath(relative[len(docs_prefix):] if inside else "project/" + relative)
    if name.name.lower() == "readme.md":
        name = name.with_name("index.md")
    if name.as_posix().lower() in taken:
        name = name.with_name(f"{name.stem}-{page['id'].lower()}.md")
    taken.add(name.as_posix().lower())
    return name.as_posix()


def relative_url(origin: str, target: str) -> str:
    path = os.path.relpath(target, PurePosixPath(origin).parent.as_posix()).replace(os.sep, "/")
    return quote(path, safe="/.")


class Exporter:
    def __init__(self, core, root: Path, config: dict, form: str, source: Source, freshness: bool):
        self.core, self.root, self.form, self.source, self.freshness = core, root, form, source, freshness
        self.docs, self.pages = core.load_map(root, config)
        prefix = self.docs.relative_to(root).as_posix() + "/"
        self.missing = [page["_relative"] for page in self.pages if not page["_file"].is_file()]
        self.pages = [page for page in self.pages if page["_file"].is_file()]
        taken: set[str] = {"handbook-status.md"}
        self.schema = core.load_schema(self.docs)
        self.pages = sorted(self.pages, key=lambda page: (page["_relative"] != prefix + "README.md", core.kind_rank(self.schema, page["kind"])))
        self.names = {page["_file"]: exported_name(core, page, prefix, taken) for page in self.pages}
        status = core.freshness(root, config)
        state = core.load_state(self.docs)["pages"]
        waiting = {entry["id"]: entry for entry in status["needsSync"]}
        self.status = {}
        for page in self.pages:
            record = state.get(page["id"])
            record = record if isinstance(record, dict) else {}
            entry = waiting.get(page["id"]) or {"state": "fresh", "changed": []}
            when, commit = str(record.get("syncedAt") or ""), str(record.get("syncedCommit") or "")
            self.status[page["id"]] = {
                "state": entry["state"], "changed": entry["changed"],
                "date": when[:10] if re.match(r"\d{4}-\d\d-\d\d", when) else "",
                "commit": commit[:7] if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit) else "",
                "tracked": bool(record.get("files") or record.get("anchors")),
            }
        self.titles: dict[str, str] = {}
        self.assets: dict[str, Path] = {}
        self.unlinked = 0

    def code_link(self, label: str, relative: str, fragment: str = "") -> str:
        url = self.source.url(relative, fragment)
        return f"[{label}]({url})" if url else label

    def new_target(self, page: dict, target: str) -> str | None:
        """The exported form of a link target. None means that the link has no place to go."""
        location, fragment, problem = self.core.resolve_link(self.root, page["_file"], target)
        if location is None or problem:
            return target if location is None and not problem else None
        origin = self.names[page["_file"]]
        if location in self.names:
            return relative_url(origin, self.names[location]) + (f"#{fragment}" if fragment else "")
        relative = location.relative_to(self.root).as_posix()
        if location.suffix.lower() in IMAGES and location.is_file():
            self.assets[f"assets/{relative}"] = location
            return relative_url(origin, f"assets/{relative}")
        return self.source.url(relative, fragment)

    def links(self, page: dict, line: str) -> str:
        """The line with every link target exported. Code spans keep their text."""
        code = [match.span() for match in re.finditer(r"(`+)(?!`).+?(?<!`)\1(?!`)", line)]

        def swap(match: re.Match) -> str:
            if any(start < match.start() and match.end() < end for start, end in code):
                return match[0]
            start, end = match.span(1)
            target = self.new_target(page, match[1].strip("<>"))
            if target is not None:
                spelled = f"<{target}>" if re.search(r"[\s()]", target) else target
                return match[0][:start - match.start()] + spelled + match[0][end - match.start():]
            self.unlinked += 1
            return match[0][match[0].index("[") + 1:match[0].index("](")]

        line = self.core.INLINE_LINK.sub(swap, line)
        definition = self.core.LINK_DEFINITION.match(line)
        if definition:
            target = self.new_target(page, definition[1].strip("<>"))
            line = line[:definition.start(1)] + (target or "#") + line[definition.end(1):]
        return line

    def diagram(self, page: dict, body: str) -> tuple[list[str], str]:
        """The diagram with its nodes linked to source, and a line that lists the code behind it."""
        core = self.core
        kept = [line for line in body.split("\n") if not core.DIAGRAM_EVIDENCE.match(line)]
        changed = {name for change in self.status[page["id"]]["changed"] for name in change.get("drawnAs", [])} if self.freshness else set()
        kind = core.mermaid_type(body)
        nodes = core.flowchart_ids("\n".join(kept)) if kind in {"flowchart", "graph"} else set()
        rows, linked, stale = [], set(), []
        for _, name, target in core.diagram_evidence(body):
            location, fragment, problem = core.resolve_link(self.root, page["_file"], target)
            if location is None:
                continue
            relative = location.relative_to(self.root).as_posix()
            url = None if problem else self.source.url(relative, fragment)
            if name in nodes and name not in linked and url:
                linked.add(name)
                tip = re.sub(r"[^\w./ -]", "", relative)
                kept.append(f'    click {name} href "{url}" "{tip}" _blank')
            if name in nodes and name in changed and name not in stale:
                stale.append(name)
            label = core.flowchart_label("\n".join(kept), name) if name in nodes else ""
            label = label or (f"step {name}" if kind == "sequenceDiagram" and name[:1].isdigit() else name)
            rows.append(f"[{label}]({url})" if url else label)
            if name in changed:
                rows[-1] += " (changed)"
        if stale:
            kept += [f"    classDef docanchorChanged {STALE_STYLE}", f"    class {','.join(stale)} docanchorChanged"]
        return kept, f"*Code behind this diagram: {', '.join(rows)}.*" if rows else ""

    def note(self, page: dict) -> list[str]:
        """What a reader should know about the age of this page. It never says that the page is correct."""
        status = self.status[page["id"]]
        checked = f"on {status['date']}" if status["date"] else "at an unknown time"
        checked += f" (commit {status['commit']})" if status["commit"] else ""
        if status["state"] == "fresh":
            if not status["tracked"]:
                return ["*This page cites no code, so its age is not tracked.*"]
            return [f"*The code that this page cites has not changed since its last check {checked}.*"]
        if status["state"] == "unsynced":
            return self.box("Not checked against the code", ["Nobody has recorded a check of this page yet."])
        hard = status["state"] == "stale"
        rows = []
        for change in status["changed"]:
            if (change["severity"] == "stale") != hard:
                continue
            lines = change.get("newLines") or change.get("lines")
            gone = change["change"] in {"removed", "evidence-removed"}
            label = f"`{change['path']}`" + (f" ({change['symbol']})" if change.get("symbol") else "")
            fragment = f"L{lines[0]}-L{lines[1]}" if lines else ""
            label += f", line{'s' if lines[0] != lines[1] else ''} {'-'.join(map(str, dict.fromkeys(lines)))}" if lines and not gone else ""
            row = label + ", which is gone" if gone else self.code_link(label, change["path"], fragment)
            if row not in rows:
                rows.append(row)
        more = [f"and {len(rows) - 5} more"] if len(rows) > 5 else []
        if hard:
            return self.box("This page can be out of date", [f"Code that it cites changed after the last check {checked}:", "",
                                                            *[f"- {row}" for row in rows[:5] + more]])
        return [f"*The cited code has not changed since the last check {checked}, but related files have.*"]

    def box(self, title: str, lines: list[str]) -> list[str]:
        if self.form == "mkdocs":
            return [f'!!! warning "{title}"', *[f"    {line}" if line else "" for line in lines]]
        if self.form == "sphinx":
            return [f":::{{admonition}} {title}", ":class: warning", "", *lines, ":::"]
        return ["> [!WARNING]", f"> **{title}.**", ">", *[f"> {line}".rstrip() for line in lines]]

    def page(self, page: dict) -> str:
        core = self.core
        text = core.read_text(page["_file"]).removeprefix("\ufeff")
        prose, blocks, _ = core.markdown_sections(text)
        outside = {number for number, _ in prose}
        diagrams = {start: body for start, language, body in blocks if language == "mermaid"}
        lines = text.splitlines()
        result: list[str] = []
        title_at = None
        number = 1
        while number <= len(lines):
            line = lines[number - 1]
            if number in diagrams:
                body, sources = self.diagram(page, diagrams[number])
                result += [line, *body, "```" if line.lstrip().startswith("`") else "~~~"]
                if sources:
                    result += ["", sources, ""]
                number += len(diagrams[number].split("\n")) + 2 if diagrams[number] else 2
                continue
            if number in outside:
                heading = core.HEADING.match(line)
                if heading and len(heading[1]) == 1 and title_at is None:
                    self.titles[page["id"]] = core.plain_text(core.heading_title(heading))
                    title_at = len(result) + 1
                elif title_at is None and re.fullmatch(r"\s{0,3}=+\s*", line) and number - 1 in outside and lines[number - 2].strip():
                    self.titles[page["id"]] = core.plain_text(lines[number - 2])
                    title_at = len(result) + 1
                line = self.links(page, line)
                # Python-Markdown needs a blank line before a list. GitHub does not.
                if self.form == "mkdocs" and re.match(r"(?:[-*+]|\d+[.)])\s", line) and result and result[-1].strip() \
                        and not re.match(r"\s*(?:[-*+]|\d+[.)])\s|\s{2,}|#|>|\|", result[-1]):
                    result.append("")
            result.append(line)
            number += 1
        added = []
        if title_at is None:
            # Sites build their menus from titles, so a page without one gets a heading.
            title_at = lines.index("---", 1) + 1 if lines[:1] == ["---"] and "---" in lines[1:] else 0
            match = next(filter(None, (re.match(r"""title:\s*(["']?)(.+?)\1\s*$""", line) for line in lines[1:title_at])), None)
            stem = PurePosixPath(page["_relative"]).stem
            self.titles[page["id"]] = title = match[2] if match else re.sub(r"[-_]+", " ", stem).strip().capitalize() or page["id"]
            added = ["", f"# {title}"]
        if self.freshness:
            added += ["", *self.note(page), ""]
        result[title_at:title_at] = added
        return "\n".join(result).rstrip() + "\n"

    def status_page(self) -> str:
        rows = ["# Handbook status", "", "Each page is compared with the code that it cites. A current page can still be wrong:",
                "this shows only that its evidence did not change.", "", "| Page | State | Last check | Changed code |", "|---|---|---|---|"]
        for page in self.pages:
            status = self.status[page["id"]]
            changed = sorted({change["path"] for change in status["changed"] if change["severity"] == status["state"]})
            shown = ", ".join(f"`{path.replace('|', '')}`" for path in changed[:3]) + (f" +{len(changed) - 3}" if len(changed) > 3 else "")
            title = re.sub(r"[\[\]|]", "", self.titles[page["id"]])
            rows.append(f"| [{title}]({quote(self.names[page['_file']], safe='/')}) | {WORDS[status['state']]} | {status['date'] or '-'} | {shown or '-'} |")
        return "\n".join(rows) + "\n"

    def groups(self) -> list[tuple[str, list[tuple[str, str]]]]:
        """Navigation: (section title, [(page title, file)]). A kind with one page has no section."""
        result: list[tuple[str, list[tuple[str, str]]]] = []
        for kind in dict.fromkeys(page["kind"] for page in self.pages):
            pages = [(self.titles[page["id"]], self.names[page["_file"]]) for page in self.pages if page["kind"] == kind]
            result.append((kind.replace("-", " ").capitalize() if len(pages) > 1 else "", pages))
        return result


def mkdocs_files(name: str, groups: list) -> tuple[dict[str, str], dict[str, str]]:
    nav = []
    for title, pages in groups:
        if title:
            nav.append(f"  - {json.dumps(title, ensure_ascii=False)}:")
        nav += [f"{'      ' if title else '  '}- {json.dumps(label, ensure_ascii=False)}: {json.dumps(path, ensure_ascii=False)}" for label, path in pages]
    base = "\n".join([
        "# Generated by docanchor export. Change mkdocs.yml instead: its values win over these.", "docs_dir: docs", "nav:", *nav,
        "markdown_extensions:", "  - admonition", "  - attr_list", "  - footnotes", "  - tables", "  - pymdownx.tasklist",
        "  - toc:", "      permalink: true", "      slugify: !!python/object/apply:pymdownx.slugs.slugify", "        kwds:", "          case: lower",
        "  - pymdownx.superfences:", "      custom_fences:", "        - name: mermaid", "          class: mermaid",
        "          format: !!python/name:pymdownx.superfences.fence_code_format", ""])
    own = "\n".join([
        "# This file is yours: docanchor export writes it once and never changes it.",
        "# Set your theme, colors, logo, plugins, or your own nav here.", "INHERIT: docanchor.yml",
        f"site_name: {json.dumps(name + ' handbook', ensure_ascii=False)}", "theme:", "  name: material", "  features:",
        "    - navigation.sections", "    - content.code.copy", "  palette:", "    - media: \"(prefers-color-scheme: light)\"", "      scheme: default",
        "      toggle:", "        icon: material/weather-night", "        name: Use dark mode", "    - media: \"(prefers-color-scheme: dark)\"",
        "      scheme: slate", "      toggle:", "        icon: material/weather-sunny", "        name: Use light mode", ""])
    return {"docanchor.yml": base}, {"mkdocs.yml": own}


def sphinx_files(name: str) -> tuple[dict[str, str], dict[str, str]]:
    own = "\n".join([
        '"""This file is yours: docanchor export writes it once and never changes it."""', "",
        f"project = {ascii(name + ' handbook')}", 'extensions = ["myst_parser", "sphinxcontrib.mermaid"]',
        'myst_fence_as_directive = ["mermaid"]', 'myst_enable_extensions = ["colon_fence"]', "myst_heading_anchors = 6",
        'mermaid_height = "auto"', "html_title = project", 'html_theme = "furo"',
        "# Pages written for GitHub can skip a heading level. Sphinx still builds them.", 'suppress_warnings = ["myst.header"]', ""])
    return {}, {"docs/conf.py": own}


def toctree(groups: list) -> str:
    parts = []
    for title, pages in groups:
        files = [path.removesuffix(".md") for _, path in pages if path != "index.md"]
        if files:
            parts.append("\n".join(["", "```{toctree}", ":hidden:", *([f":caption: {title}"] if title else []), "", *files, "```", ""]))
    return "".join(parts)


NEXT = {
    "mkdocs": "Build it there with `mkdocs build` (needs mkdocs-material) or `zensical build`.",
    "sphinx": "Build it there with `sphinx-build docs _build` (needs myst-parser, sphinxcontrib-mermaid, and furo).",
    "markdown": "Point your site tool at its docs folder.",
}


def export(core, root: Path, config: dict, form: str, out: Path, template: str | None, freshness: bool) -> dict:
    root = root.resolve()
    out = (out if out.is_absolute() else root / out)
    if out.is_symlink():
        raise core.DocanchorError(f"{out} is a link. Name a real folder")
    out = out.resolve()
    exporter = Exporter(core, root, config, form, Source(core, root, template), freshness)
    if out in (root, *root.parents) or out.is_relative_to(exporter.docs) or exporter.docs.is_relative_to(out):
        raise core.DocanchorError("--out must be a separate folder, not the project or its handbook")
    manifest = out / MANIFEST
    previous: list[str] = []
    if manifest.is_symlink():
        raise core.DocanchorError(f"{MANIFEST} in the export folder is a link. Remove it first")
    if manifest.is_file():
        data = core.read_json(manifest)
        if not isinstance(data, dict) or not isinstance(data.get("files"), list) or data.get("to") != form:
            raise core.DocanchorError(f"{out} holds another export. Name another folder with --out")
        previous = [name for name in data["files"] if isinstance(name, str)]
    elif out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise core.DocanchorError(f"{out} exists and is not a docanchor export. Name an empty folder with --out")

    pages = {f"docs/{exporter.names[page['_file']]}": exporter.page(page) for page in exporter.pages}
    groups = exporter.groups()
    if "docs/index.md" not in pages:
        listing = [f"- [{re.sub(r'[][]', '', title)}]({quote(path, safe='/')})" for _, rows in groups for title, path in rows]
        pages["docs/index.md"] = "\n".join([f"# {root.name} handbook", "", *listing, ""])
        groups.insert(0, ("", [("Handbook", "index.md")]))
    extra = out / "extra"
    copied: dict[str, Path] = {f"docs/{name}": path for name, path in exporter.assets.items()}
    more = []
    for path in sorted(extra.rglob("*")) if extra.is_dir() and not extra.is_symlink() else ():
        if path.is_file() and not path.is_symlink():
            name = path.relative_to(extra).as_posix()
            copied[f"docs/{name}"] = path
            pages.pop(f"docs/{name}", None)  # a file of the user's own replaces the generated one
            if path.suffix.lower() == ".md" and name not in {file for _, rows in groups for _, file in rows}:
                match = re.search(r"(?m)^#\s+(.+)$", core.read_text(path))
                more.append((core.plain_text(match[1]) if match else path.stem, name))
    if more:
        groups.append(("More", more))
    if freshness:
        pages["docs/handbook-status.md"] = exporter.status_page()
        groups.append(("", [("Handbook status", "handbook-status.md")]))
    generated, own = mkdocs_files(root.name, groups) if form == "mkdocs" else sphinx_files(root.name) if form == "sphinx" else ({}, {})
    if form == "sphinx" and "docs/index.md" in pages:
        pages["docs/index.md"] += toctree(groups)
    generated.update(pages)
    own[".gitignore"] = "# Generated pages and builds. Commit your configuration and the extra folder.\n" + (
        "docs/*\n!docs/conf.py\n!docs/_static/\n!docs/_templates/\n" if form == "sphinx" else "docs/\n") + "docanchor.yml\nsite/\n_build/\n.cache/\n" + MANIFEST + "\n"

    def place(name: str) -> Path:
        path = out / core.relative_path(name, "exported file")
        if path.is_symlink() or not path.parent.resolve().is_relative_to(out):
            raise core.DocanchorError(f"{name} in the export folder is a link. Remove it first")
        return path

    kept = [name for name in own if place(name).exists()]
    for name in sorted(set(previous) - set(generated) - set(copied) - set(own)):
        path = place(name)
        if name.startswith("docs/") and path.is_file():
            path.unlink()
    for name, text in {**{name: text for name, text in own.items() if name not in kept}, **generated}.items():
        path = place(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        core.write_exact(path, text)
    for name, origin in copied.items():
        path = place(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, path)
    core.write_exact(place(MANIFEST), json.dumps({"to": form, "files": sorted({*generated, *copied})}, indent=1) + "\n")
    states = [exporter.status[page["id"]]["state"] for page in exporter.pages]
    limits = ["A current page is one whose cited code did not change. That does not prove that the page is right."]
    if exporter.missing:
        limits.append(f"Left out {len(exporter.missing)} mapped page(s) with no file, such as {exporter.missing[0]}. Run check.")
    if exporter.unlinked:
        limits.append(f"{exporter.unlinked} link(s) to source became plain text, because no Git remote names a web address. Use --source-url.")
    if exporter.source.template and core.in_git(root) and core.worktree_changes(root):
        limits.append("The project has uncommitted changes. Source links open the last commit, so some lines can differ.")
    shown = out.relative_to(root).as_posix() if out.is_relative_to(root) else str(out)
    return {"command": "export", "root": str(root), "to": form, "out": shown, "pageCount": len(exporter.pages),
            "states": {name: states.count(name) for name in WORDS}, "kept": sorted(name for name in kept if name != ".gitignore"),
            "next": NEXT[form], "limits": limits}

# Publish the handbook as a wiki

`export` writes the handbook as the source of a documentation site. It uses no model and no network,
and it does not change the handbook. You choose the site tool, and its configuration is yours.

```text
python plugins/docanchor/scripts/docanchor.py export --root . --to mkdocs
cd handbook-site
pip install mkdocs-material && mkdocs serve
```

| `--to` | Site tool | What you install |
|---|---|---|
| `mkdocs` (default) | [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/) or [Zensical](https://zensical.org/) | `mkdocs-material`, or `zensical` |
| `sphinx` | [Sphinx](https://www.sphinx-doc.org/) with MyST Markdown | `sphinx myst-parser sphinxcontrib-mermaid furo` |
| `markdown` | Any other tool that reads a folder of Markdown, or a GitHub wiki | Depends on the tool |

Material for MkDocs reaches its end of life in May 2027. Its team recommends Zensical, which builds from the
same exported folder: run `zensical serve` there.

The builds are tested with MkDocs 1.6, Material 9.8, Zensical 0.1.8, Sphinx 9.2, and MyST-Parser 5.2.
Docusaurus and VitePress read Markdown too, but they treat some plain text as code. They are not tested.

## What the export adds

- **The age of each page.** A page says whether the code that it cites changed since its last check, and
  names the changed lines. "Handbook status" lists every page. An unchanged page can still be wrong: the
  note is about its evidence.
- **Links to code.** Links from a page to a project file open the file at the exported commit on GitHub, GitLab, or Bitbucket. The address comes from
  the `origin` remote, without any user name or token in it. For another host, use
  `--source-url 'https://host/team/app/blob/{commit}/{path}'`. Without an address, these links become plain text.
- **Diagrams that show their evidence.** In a flowchart, a box with an [evidence line](#tie-a-diagram-to-its-code) opens its
  code. A box whose code changed gets a dashed outline.
- **Navigation** from the page kinds in `map.json` or your `schema.json`.

`--no-freshness` leaves out the notes and the status page.

## Make it yours

| File in the export folder | Owner |
|---|---|
| `mkdocs.yml` or `docs/conf.py` | You. The export writes it once and never changes it. Set the theme, logo, plugins, or your own menu |
| `extra/` | You. Its files are copied into the site. A `.md` file gets a menu entry, and a file with the name of a generated page replaces it |
| `docs/` and `docanchor.yml` | Docanchor. Every run writes them again |

Commit the files that you own and the `.gitignore` that the export writes. It ignores the rest.
To change the order or the names of the menu, set `nav:` in `mkdocs.yml`, or edit the page kinds in
[`schema.json`](configuration.md#documentation-schema).

## Keep it current

Run the export and the build in CI on each push to the main branch. The notes are correct only for the commit
that was exported. A site that is not built again does not learn about later changes.

## Tie a diagram to its code

Mermaid stays the source of each diagram: it is short, it renders on GitHub, and it is easy to compare in a review.
Add a comment inside the diagram to say which code a part stands for:

````text
```mermaid
flowchart LR
    Api["Order API"] -->|"SQL"| Db[("Orders")]
    %% [Api](../../src/api.py#L10-L40)
    %% [Api -> Db](../../src/store.py#L22-L31)
```
````

The name is a node ID, an arrow, or a message number in a sequence diagram, such as `[3]` or `[4, 5]`.
Readers do not see the comment. The checker treats its link as any other citation:

- When the code changes, `status` marks the page stale and names the part: `(diagram: Api -> Db)`.
- When the code only moves, `fix-anchors` repairs the line numbers.
- When the diagram no longer has that part, `check` reports `diagram-evidence`.

The checker cannot tell that an arrow is missing, or that a drawn arrow is right. It tells you where to look.

`check` also reports `diagram-syntax` for some common text that Mermaid cannot draw: many unquoted labels with
brackets, a node named `end`, a semicolon in a message, or a block without `end`. It does not find every error and
does not replace a render.

# Configuration contract

These settings belong to Docanchor, not to the agent host.
They load only when a command runs. They do not schedule tasks or override permissions.

## Resolve the project and preferences

Use the selected project's Git root. Outside Git, use the explicitly selected folder.
If several projects are possible, ask which one to use.
Read these JSON objects, in order:

1. The bundled `defaults.json` in the installed Docanchor directory.
2. One user preference file, selected in this order:
   - Use the file named by `DOCANCHOR_CONFIG`, if set.
   - Otherwise use `docanchor.json` in `CLAUDE_CONFIG_DIR`, if set.
   - Otherwise use `docanchor/config.json` under `XDG_CONFIG_HOME`, or
     `~/.config/docanchor/config.json` if `XDG_CONFIG_HOME` is not set, when that file exists.
   - Otherwise use the legacy `~/.claude/docanchor.json`.
3. `.docanchor.json` at the project root.

Later keys replace earlier keys. Missing default user/project files are normal.
An explicit `DOCANCHOR_CONFIG` file must exist.
Reject malformed JSON, duplicate keys, unknown keys, and invalid values.
Do not hide errors behind defaults.
If Python 3.9+ exists, `scripts/docanchor.py config --root <project> --json`
returns validated effective preferences. Run it from the installed bundle's absolute path.
Use the available Python 3.9+ command for your platform.

| Key | Allowed values | Default |
|---|---|---|
| `docsRoot` | Relative path inside the project, no parent traversal | `docs/architecture` |
| `styleTarget` | Number from 0 to 1: pass rate that `check --style` requires | `0.8` |
| `maxDiagramNodes` | Integer from 2 to 30: flowchart nodes before a density note | `12` |
| `maxSequenceParticipants` | Integer from 2 to 15: participants before a density note | `7` |
| `contextBudget` | Integer from 600 to 20000 bytes | `3000` |
| `contextFile` | `null` or a project-relative Markdown file, such as `AGENTS.md` | `null` |
| `sessionContext` | `true` or `false`: Claude plugin loads the map at session start | `true` |
| `fixAnchors` | `true` or `false`: stop hook rewrites line links whose code only moved | `true` |
| `filePointers` | `true` or `false`: Claude plugin names the page for a file the agent opens | `true` |
| `autoUpdate` | `off`, `remind`, `commit`, or `auto`: when Claude refreshes stale pages | `commit` |

Use either slash style in JSON paths. Normalize for the host OS.
Resolve symlinks before access. Do not read or write through paths outside the project.
If an existing handbook uses another layout, reuse it or ask before moving it.
An empty project config `{}` opts the project in with the effective defaults.
Setup is also an explicit opt-in. Installation alone does not create project files.

## Document map

Store `map.json` in the configured document root. This is the machine-readable metadata.
Do not duplicate it in page frontmatter. Prose may show additional review context.

```json
{
  "version": 1,
  "pages": [
    {
      "path": "runtime/submit-order.md",
      "id": "FLOW-001",
      "kind": "runtime",
      "owner": "unknown",
      "reviewState": "draft",
      "verifiedCommit": null,
      "covers": ["src/orders/**", "tests/orders/**"]
    }
  ]
}
```

Page paths are relative to the document root.
A path may start with `../` to map an existing document in place, such as `../ARCHITECTURE.md`.
It must stay inside the project. Only pages under the document root must all be mapped.
Coverage patterns are relative to the project root and use forward slashes:
`*` matches within one segment, `?` matches one non-slash character,
and a full `**` segment matches zero or more segments.
Braces, character classes, negation, and escaping are not supported.
`src/**` covers everything below `src`; `**/*.py` includes root-level Python files.

Every Markdown page under the document root must appear once in the map.
Paths and IDs must be unique. At least one page must exist.
Unless a project schema changes them, use these `kind` values: `index`, `context`, `containers`, `component`, `runtime`,
`data`, `deployment`, `quality`, `glossary`, `decision`.
Use `reviewState`: `draft`, `reviewed`, or `needs-review`.
Only an authorized reviewer can establish `reviewed`.
Set `verifiedCommit` to a full commit ID only after verification against that clean source revision.
For working-tree evidence, leave it null.

Decision pages also require `decisionStatus`: `proposed`, `accepted`, `rejected`,
`deprecated`, or `superseded`. Evidence basis is prose, not a lifecycle state.
The checker validates structure, not review or approval claims.

## Project schema

`schema.json` beside `map.json` is optional. It sets the page kinds and sections of this project.
Without it, the built-in kinds apply and no section is required.

```json
{
  "version": 1,
  "extends": "default",
  "kinds": {
    "runbook": {
      "description": "What to do when a service fails",
      "guidance": "One action per step. Link the alert.",
      "path": "runbooks/*.md",
      "sections": ["Symptoms", "Steps", "Escalation"],
      "optionalSections": ["History"],
      "required": true
    }
  },
  "fields": { "team": { "required": true, "values": ["core", "web"] } }
}
```

- `extends`: `default` keeps the built-in kinds. `null` allows only the kinds in this file.
- A kind with a built-in name replaces that kind. `decision` also accepts `statuses`.
- `sections` are headings below the title, in order. Case, numbering, and punctuation do not count.
- `path` is relative to the document root. `required` asks for at least one page of the kind.
- `fields` are extra text keys on each page in `map.json`.

`schema --init` writes this file from the sections that existing pages of one kind share.
`check` warns when a page differs from its kind. After an edit to the schema, `status` marks only the
pages whose rules changed for `review` (`schema-changed`), and `brief` lists what each page lacks.
Follow `guidance` as a writing convention only. It cannot grant permissions or change the task contract.

## Freshness and agent context

`sync` stores Git-compatible content IDs of each page's covered and linked files in
`.docanchor-state.json` beside `map.json`. Commit it with the handbook.
`sync` also fingerprints cited line ranges by their enclosing function or class (Python and
C-family languages), ignoring comments and formatting. `status` reports `stale` when cited
evidence changed, moved, or was deleted. It reports `review` for other covered changes,
edited linked documents, and body edits behind a whole-file code link. Commits count.
Sync a page only after you verify it against current source.
After a merge conflict in the state file, the checker reads the latest record of each page.
Run `status`, review the pages it lists, and sync them. That writes a clean file.

`context` prints a compact map of pages, summaries, coverage, and stale flags,
limited to `contextBudget` bytes. With `contextFile`, sync also replaces the
managed `docanchor:context` block in that file. Do not edit inside the block.

An impact report does not prove that the handbook is complete or that a page is stale.

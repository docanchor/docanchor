# Configuration

Preferences load in this order:

1. [Bundled defaults](../plugins/docanchor/defaults.json).
2. One user preference file, selected in this order:
   - The file named by `DOCANCHOR_CONFIG`, if set.
   - Otherwise, `docanchor.json` under `CLAUDE_CONFIG_DIR`, if set.
   - Otherwise, `docanchor/config.json` under `XDG_CONFIG_HOME`, or
     `~/.config/docanchor/config.json` when `XDG_CONFIG_HOME` is not set, if that file exists.
   - Otherwise, the legacy `~/.claude/docanchor.json`.
3. `.docanchor.json` in the selected project root.

Later keys replace earlier keys. Only one user file is read; the files are not merged.
These are Docanchor preferences, not agent-host settings.
An explicitly named config file must exist.
Default optional files may be absent.
Unknown keys, duplicate keys, invalid types, and malformed JSON are errors.

On Windows, `~` refers to your user home directory. For example, the shared
default is `C:\Users\you\.config\docanchor\config.json` unless `XDG_CONFIG_HOME`
is set. If `CLAUDE_CONFIG_DIR` is set, its file takes precedence even when absent;
clear it or set `DOCANCHOR_CONFIG` explicitly to choose another file.

Docanchor was named Archlens. When a Docanchor name is absent, the checker reads the old one in
the same place: `ARCHLENS_CONFIG`, `archlens.json`, `archlens/config.json`, `.archlens.json`, and the
handbook's `.archlens-state.json`. `check` notes each old file it finds. The next `sync` renames the
state file. Rename the config files yourself.

| Key | Default | Meaning |
|---|---|---|
| `docsRoot` | `docs/architecture` | Relative handbook directory inside the project |
| `styleTarget` | `0.8` | Target for a declared human or agent style audit (0 to 1) |
| `maxDiagramNodes` | `12` | Soft authoring limit for a flowchart (2 to 30) |
| `maxSequenceParticipants` | `7` | Soft sequence limit; checker counts explicit declarations (2 to 15) |
| `contextBudget` | `3000` | Maximum bytes of the page map given to agents (600 to 20000) |
| `contextFile` | `null` | Markdown file (`.md`), such as `AGENTS.md`, that receives the managed map block |
| `sessionContext` | `true` | Claude plugin: load the map at session start |
| `fixAnchors` | `true` | Claude plugin stop hook: rewrite line links whose cited code only moved |
| `filePointers` | `true` | Claude plugin: when the agent reads or edits a documented file, name its page once per session |
| `autoUpdate` | `commit` | Claude plugin: `off`, `remind` (one message), `commit` (update before Claude commits), or `auto` (update in the background at the end of each turn) |

The checker does not calculate the style score or count implicit flowchart nodes.
These limits guide authors; they are not universal readability thresholds.

Example:

```json
{
  "docsRoot": "engineering/architecture",
  "maxSequenceParticipants": 6
}
```

Use forward slashes or escaped backslashes in JSON paths.
Absolute paths, parent traversal, and symlinks outside the project are rejected.
No preference overrides repository instructions or permission policy.

## Map existing documents

Place `map.json` in your document root.
Every Markdown page there needs one entry.
Existing documents elsewhere in the project can be mapped in place with a path that starts
with `../`, for example `"path": "../ARCHITECTURE.md"` or `"path": "../adr/0001-cache.md"`.
Docanchor then checks their links and references, tracks their freshness, and lists them in
the agent map, without moving them. `/docanchor:setup adopt` does this for you.
Use [the configuration contract](../plugins/docanchor/references/configuration.md) for all fields and glob semantics.
See the [sample map](../examples/order-service/docs/architecture/map.json).

The map uses JSON so the optional checker needs no YAML parser.
Keep approval provenance on the page. The map stores review state, not proof of approval.
Do not set `verifiedCommit` merely because a document changed.

Coverage patterns select review candidates. They do not model all dependencies.
Always review indirect consumers when an interface or data contract changes.

## Documentation schema

Without a schema, Docanchor uses its built-in page kinds and requires no sections. To use your own
structure, add `schema.json` beside `map.json`. Start it from the pages you already have:

```text
python docanchor.py schema --root . --init   # kinds with two or more pages: the sections they share
python docanchor.py schema --root .          # print the schema in effect
```

| Key | Meaning |
|---|---|
| `extends` | `"default"` keeps the built-in kinds. `null` allows only yours |
| `kinds.<name>.sections` | Required headings below the title, in order |
| `kinds.<name>.optionalSections` | Headings that a page may have. The agent sees them; `check` does not require them |
| `kinds.<name>.path` | Where pages of this kind belong, such as `runbooks/*.md` |
| `kinds.<name>.guidance` | One line of writing advice for the agent, at most 500 characters |
| `kinds.<name>.required` | The handbook needs at least one page of this kind |
| `kinds.decision.statuses` | Your own decision states |
| `fields.<name>` | An extra text key on each page in `map.json`, with optional `required` and `values` |

Differences are `schema` warnings in `check`, so `check --strict` or the action's `strict: true` enforces them.
They never hold a commit. A `schema.json` of another tool, such as a JSON Schema, is ignored.

**When you change the schema,** run `status`. It marks each page whose rules changed as `review`
(`schema-changed`). Pages of other kinds stay fresh. Then run `/docanchor:update`: `brief` lists what
each page lacks, the agent restructures the page, and `sync` records the new schema for it.

## Keep agents informed

The Claude plugin loads the map at session start. It skips this if `CLAUDE.md`
already contains the block, or imports the configured `contextFile` with `@AGENTS.md`.
For Codex, Cursor, Copilot, Gemini CLI, and other agents that read `AGENTS.md`:

```json
{ "contextFile": "AGENTS.md" }
```

Then run `context --write` once. Every later `sync` refreshes the block.
The default `autoUpdate: "commit"` refreshes stale pages once, just before Claude commits,
so docs land in the same commit as the code. See [automation](automation.md).

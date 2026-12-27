# What data does Docanchor use?

Docanchor stores no central project database.
The user's handbook, map, and freshness state hold durable documentation data.
Reports are transient output unless the user or task saves them locally.

```mermaid
flowchart LR
    D["Bundled defaults"] --> C["Validated preferences"]
    U["User preferences"] --> C
    P["Project overrides"] --> C
    C --> R["Checker"]
    M["Document map and optional schema"] --> R
    G["Markdown and Git state"] --> R
    R -->|"sync writes"| S["Freshness state"]
    S -->|"status reads"| R
    R -->|"context"| X["Agent map or context block"]
    R --> O["Full report or bounded summary"]
    R -->|"export"| W["Wiki source folder"]
    %% [C](../../plugins/docanchor/scripts/docanchor.py#L175-L204)
    %% [M](../../plugins/docanchor/scripts/docanchor.py#L454-L516)
```

Later preference layers replace earlier keys. One selected user preference file
may be shared across agents. Project preferences override it.
The checker rejects unknown keys and duplicate JSON keys.

| Data | Owner | Lifetime and access |
|---|---|---|
| Skill resources | Project maintainer | Installed and updated by the selected distribution |
| User preferences | User | Local config file until the user removes it |
| Project preferences | Project team | Version or ignore according to team policy |
| Handbook, map, and optional `schema.json` | Project team | Normal repository history and review |
| `.docanchor-state.json` | Project team | Committed beside the map; rewritten by `sync`, and by `fix-anchors` or `precommit` when cited code moved. An old `.archlens-state.json` is read when this file is absent, and `sync` renames it. One line per page, so syncs of different pages merge; with conflict markers, the latest record of each page is used |
| Context block in `contextFile` | Project team | Rewritten by `sync` or `context --write`; text outside the block is kept |
| Hook markers | Local user | Per session: the starting commit, the last reminder and commit-hold hashes, and pages and files already pointed to. Per project: an index of each page's links. All in the plugin data folder or a private temp folder |
| Update lock | Local user | `docanchor-update.json` in the Git folder: the pages a running update is on and their file hashes. Written by `brief`, cleared by `sync`; each page is ignored 15 minutes after its brief. Never committed |
| Wiki source folder | Project team | Written by `export`. Pages are written again each time; the site configuration and `extra/` stay |
| Checker reports | Caller | Standard output, or an explicitly saved local file |
| Agent context | Coding-agent host/provider | Governed by the host and provider policy |

The state file maps each page ID to short Git-compatible content IDs of its covered
and linked files, plus the sync time and commit. Each cited line range also has a
fingerprint: a hash of the enclosing function or class (Python syntax tree, or C-family tokens without
comments), plus a hash of the range's own content when the range is not exactly that symbol.
A range that no single symbol holds has only the hash of its content. Short hashes of the code
just before and after tell a citation from its copies. A whole Python function also keeps
a fingerprint of its text, for when the local Python cannot parse the file. Records from 0.6.0 and earlier are
compared with the old reader until the next `sync` of a fresh page upgrades them. Whole-file links to code also record a short hash of each
of the file's declared names, and a page also follows Git-reported file renames. It holds no file content.
The checker uses no network API and sends no telemetry.
Source content selected by the agent follows the host's provider and retention policy.

**Implementation observed:** [config, state, and reports](../../plugins/docanchor/scripts/docanchor.py).
**Unknown:** any particular user's provider policy, storage encryption, or backup settings.

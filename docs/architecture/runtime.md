# How does the handbook stay current?

Docanchor records what each page was last checked against.
It flags a page as stale when the evidence the page cites changes, and for review
when only other covered files change. An agent then fixes those pages and records the new baseline.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Host as Coding agent
    participant Hook as Plugin hooks
    participant CLI as Python checker
    participant Task as Update skill
    Host->>Hook: Session starts
    Hook->>CLI: hook session-start
    CLI-->>Host: Compact handbook map with stale flags
    User->>Host: Ask for a code change
    Host->>Hook: Read or edit a documented file
    Hook->>CLI: hook file-pointer
    CLI-->>Host: Name of the page that documents it, once per session
    Host->>Host: Edit source
    Host->>Hook: Turn stops
    Hook->>CLI: hook stop
    CLI-->>User: Reminder, or a request to start update in the background (auto mode)
    Host->>Hook: Run git commit
    Hook->>CLI: hook commit-gate
    CLI-->>Host: Hold the commit while pages are stale or an update is running on them
    Host->>Task: Run update (Sonnet, background)
    Task->>CLI: brief
    CLI-->>Task: Changes, citing sections, and diff hunks inside cited ranges, then writes the update lock
    Task->>Task: Read cited lines and edit affected pages
    Task->>CLI: sync reviewed pages with --expect, then release the lock
    Task-->>User: Return changed pages, checks, and gaps
```

The map comes from `map.json`, page titles, and first sentences.
It stays within `contextBudget` bytes and loads only where a handbook exists.
In other projects, every hook prints nothing.

| Condition | Behavior | Evidence |
|---|---|---|
| The function or class around a cited line range changed (Python or C-family), including its annotations, or a linked non-code file changed | Page is stale | [page_changes](../../plugins/docanchor/scripts/docanchor.py) |
| A cited range sits inside a larger function, and only other lines of that function changed | Not stale; the range's own code lines still match | [check_anchor](../../plugins/docanchor/scripts/docanchor.py) |
| A whole-file link to code: bodies changed or names were added, or a declared name was removed or renamed | Review, or stale for a removed or renamed name | [outline](../../plugins/docanchor/scripts/docanchor.py) |
| A linked document, configuration or CI file, or README was edited, or any linked file was deleted | Review for the edit; stale for the deletion | [page_changes](../../plugins/docanchor/scripts/docanchor.py) |
| A cited function or text block moved | Stop hook rewrites the line link without a model, except on pages a running update holds; `fix-anchors` does the same on demand | [fix_anchors](../../plugins/docanchor/scripts/docanchor.py) |
| Only other covered files changed, or comments and formatting inside cited code, such as wrapped arguments | Page needs review, not stale | [Anchor tests](../../tests/test_docanchor.py#L1093-L1355) |
| Change was already committed | Still stale; content IDs do not depend on a base ref | [Freshness tests](../../tests/test_docanchor.py#L566-L824) |
| Cited code changed or vanished, and an identical copy stood elsewhere at the last sync | Page is stale; the link is not moved to the copy | [locate_span](../../plugins/docanchor/scripts/docanchor.py) |
| The project schema changed for a page's kind | Review; it never holds a commit | [schema_hash](../../plugins/docanchor/scripts/docanchor.py) |
| Same stale set seen in this session | Stop hook stays silent | [hook_stop](../../plugins/docanchor/scripts/docanchor.py) |
| `autoUpdate` is `auto` and the hook has not already blocked | Agent is asked to start update in the background; pages an update is already on are skipped | [hook_stop](../../plugins/docanchor/scripts/docanchor.py) |
| `autoUpdate` is `commit` (default) or `auto`, and an agent `git commit` would leave pages stale | Commit is held once; the agent updates the pages, stages them, and commits again | [hook_commit](../../plugins/docanchor/scripts/docanchor.py) |
| An update from `brief` is still running on those pages (lock under 15 minutes old) | Commit attempts are held until `sync` releases the lock, at most three times | [hook_commit](../../plugins/docanchor/scripts/docanchor.py) |
| The only doc change is rewritten line links | Commit goes through with those pages and the state file staged, if the moved code is staged and no file the rewrite changed had other uncommitted edits; otherwise it is held once | [stage_fixed_links](../../plugins/docanchor/scripts/docanchor.py) |
| A page's files changed after its brief | `sync --expect` leaves the page stale and exits 1 | [locked_sync](../../plugins/docanchor/scripts/docanchor.py) |
| `contextFile` is set | Sync rewrites the managed block, without stale flags | [write_context](../../plugins/docanchor/scripts/docanchor.py) |
| The agent committed during the session | Stop hook also compares against the session's starting commit; after a switch to a branch that lacks it, from the new head | [session_changes](../../plugins/docanchor/scripts/docanchor.py) |
| Base ref supplied to update | Impact report adds branch changes and uncovered files | [impact_report](../../plugins/docanchor/scripts/docanchor.py) |
| A commit runs the `docanchor` pre-commit hook, and a staged file changes cited code | Commit fails until someone checks and syncs the page; a page that was already stale gives only a note | [precommit](../../plugins/docanchor/scripts/docanchor.py) |
| A reader needs one part of a page | `query` returns ranked sections, one diagram, or one table row, each with a line range | [query_handbook](../../plugins/docanchor/scripts/docanchor.py) |
| Page summaries do not all fit the map budget | A folder of four or more decision records becomes one line of file names | [build_context](../../plugins/docanchor/scripts/docanchor.py) |
| Hook input or configuration is invalid | Hook exits 0. Session start prints one line about a broken configuration or state file; other hooks print nothing | [run_hook](../../plugins/docanchor/scripts/docanchor.py) |
| A Bash or PowerShell call is not a commit, or the project has no handbook and no Docanchor config | The hook entry exits before it loads the checker | [hook entry](../../plugins/docanchor/scripts/hook.py) |
| A cited file has the same content as at the last sync | `status` does not parse it | [page_changes](../../plugins/docanchor/scripts/docanchor.py) |
| A comment or blank line is added inside a cited range, in any file type | Not stale; fingerprints leave comments out | [source_units](../../plugins/docanchor/scripts/docanchor.py) |

If Python is absent, the skills use Git and the map directly and state that limit.
Portable hosts do not run the plugin hooks. They use the `contextFile` block,
the [pre-commit hooks](../../.pre-commit-hooks.yaml), the [GitHub Action](../../action.yml), or other CI for the same signals.
A stale flag is a review candidate. It does not prove that the prose is wrong.

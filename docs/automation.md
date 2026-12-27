# Keep the handbook current automatically

Docanchor separates two jobs:

1. **Detect drift.** This is deterministic, needs no model, and costs no tokens.
   `status` compares each page's covered and linked files with the content
   recorded at its last `sync`.
2. **Rewrite prose.** This needs a coding agent. The `update` operation reviews only
   stale pages, edits what changed, and syncs the pages it verified.

Pick the automation level that matches your workflow.

| Where | Detects drift | Rewrites prose | Setup |
|---|---|---|---|
| Claude Code plugin | Stop hook after each turn; commit gate before each agent commit | `commit` (default) or `auto` runs the update in a background task | Install the plugin |
| Any agent that reads `AGENTS.md` | The map block tells the agent to run `status`; pair it with pre-commit or CI | Ask the agent to run the Docanchor update operation | `contextFile` |
| Git (any editor or agent) | `pre-push` hook | Developer or agent | pre-commit |
| CI | Pull request check | Optional agent job | Workflow below |

## Claude Code

The plugin hooks work after installation. Choose when stale pages are refreshed in
`.docanchor.json` or your user preferences:

```json
{ "autoUpdate": "commit" }
```

| Mode | After each turn | When Claude runs `git commit` | Model tokens |
|---|---|---|---|
| `off` | Nothing | Nothing | None |
| `remind` | One message per new set of stale pages | Nothing | None |
| `commit` (default) | One message | Holds the commit, runs the update, then commits code and docs together | One update per commit that leaves pages stale |
| `auto` | Starts the update in the background; you keep working | Waits for a running update, then commits code and docs together | One update per turn that leaves pages stale |

In every mode except `off`, the hooks first rewrite line links whose cited code only moved (`fixAnchors`).
`commit` is the best default for most work: code that changes over several turns is
documented once, when it is done, and the docs ship in the same commit.
Use `auto` when you want pages rewritten as you go without waiting, and `remind` when you never want
the agent to spend tokens on docs without asking. Commits you make yourself in a terminal
are not held; the turn-end message and the `docanchor-stale` pre-push hook still catch them.

The update runs on Sonnet in a background task and starts from `brief`, which gives it only the
cited sections and the diff hunks inside them. While it runs, the commit gate holds commits that
would leave its pages stale, and the stop hook does not start a second update for them.
A commit whose only doc change is rewritten line links goes through, with those pages staged,
when the moved code is staged too. Otherwise the gate asks once for you to stage both.

The gate looks only at what the commit would hold: staged files, files that `-a` or a path adds, or files
that `git add` stages in the same command. Commits in other repositories pass. If an update does not
finish, the gate holds the commit at most three times.

A held commit tells the agent which pages are stale and how to finish. If the user said not to
touch documentation, the agent runs the same commit again and Docanchor lets it through.
There is no need to add update instructions to `CLAUDE.md`: the hooks run deterministically
and cost no context until a page is actually stale.

## Other agents: Codex, Cursor, Copilot, Gemini CLI, OpenCode, and more

Set a context file and write it once:

```json
{ "contextFile": "AGENTS.md" }
```

```text
python <skill-dir>/scripts/docanchor.py context --root . --write
```

The agent then sees the page map in every session. Every `sync` refreshes the block.
The block has no stale flags, because freshness changes between commits. It tells the
agent to run the Docanchor `status` check before relying on a page, and to update stale
pages before it commits code, in the same commit. If you also use Claude Code with `CLAUDE.md` containing `@AGENTS.md`,
the plugin skips its own session map to avoid duplication.

## Git hooks with pre-commit

Add Docanchor to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/docanchor/docanchor
    rev: v0.7.0
    hooks:
      - id: docanchor-check
      - id: docanchor-stale
```

`docanchor-check` runs on every commit and fails on structural errors.
`docanchor-stale` runs on `pre-push` and fails while covered source changed
after the last sync. Install both stages with `pre-commit install --hook-type pre-commit --hook-type pre-push`.

### One gate per commit

From release 0.5.0, one hook can replace both.

```yaml
    hooks:
      - id: docanchor          # add `args: [--stale, warn]` to report without failing
```

The `docanchor` hook runs [`precommit`](cli.md#precommit) on every commit:

| Step | What happens | Model |
|---|---|---|
| Moved code | Rewrites the line links and fails once, so you stage the rewrite | None |
| Structure | Fails on broken links, anchors, fences, and map errors | None |
| Cited code changed | Fails when a staged file changes code that a page cites | None |

The third step is the pragmatic part. A page that was already stale does not block an unrelated
commit, so a team can adopt the hook on a repository with old drift. To pass, check the page,
edit it if needed, run `sync --page <ID>`, and stage the page with `.docanchor-state.json`.
`args: [--style]` adds a gate on the mechanical style pass rate.

## CI

This GitHub Actions job fails a pull request whose code changes leave pages stale, and annotates the changed code.

```yaml
name: architecture-docs
on: pull_request
permissions:
  contents: read
jobs:
  freshness:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: docanchor/docanchor@v0.7.0
        with:
          fail-on: stale    # stale, review, or none
          strict: "false"   # "true" also fails on warnings, such as a missing schema section
          # root: services/api   # for a handbook in a folder of a monorepo
```

The action needs no token. A shallow checkout is enough. On other CI systems, run
`docanchor.py check --root .` and `docanchor.py status --root . --fail-on-stale` from a clone or a release.

To rewrite stale pages in CI, run your coding agent's headless mode with the
Docanchor update operation, and open a pull request for human review.
Never let an automated job mark pages `reviewed` or decisions `accepted`.

## Limits

- A stale flag means "review this page". It does not prove the prose is wrong.
- Files outside a page's `covers` patterns and links are not tracked for that page.
- `sync` trusts the caller. Sync only pages that someone checked against current source.

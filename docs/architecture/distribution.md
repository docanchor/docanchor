# How does one source become a plugin and a portable skill?

The Claude plugin in `plugins/docanchor/` is the single source of truth.
A generator copies it into the portable Agent Skill in `skills/docanchor/`.
Tests, pre-commit, and CI fail when the two copies drift.

```mermaid
flowchart LR
    P["Claude plugin: skills, references, script, defaults"] -->|"sync_portable.py"| G["Portable skill: workflows, references, script"]
    R["Hand-written router SKILL.md"] --> G
    G -->|"--check in tests, pre-commit, CI"| V["Drift check"]
    P --> Z["Release ZIP"]
    G --> Z
    G -->|"skills CLI"| A["Codex, Cursor, Copilot, Gemini CLI, and others"]
    %% [P -> G](../../tools/sync_portable.py#L35-L46)
    %% [V](../../tools/sync_portable.py#L60-L85)
    %% [Z](../../tools/package_release.py#L12-L40)
```

## Generation rules

The generator is [`tools/sync_portable.py`](../../tools/sync_portable.py).

| Input | Output | Change |
|---|---|---|
| `plugins/docanchor/skills/<op>/SKILL.md` | `skills/docanchor/workflows/<op>.md` | Drops frontmatter. Replaces `${CLAUDE_PLUGIN_ROOT}` with `<skill-dir>` and `$ARGUMENTS` with "the relevant part of the user's request" |
| `/docanchor:setup` in a command | Same workflow | Becomes "the Docanchor setup operation" |
| Claude-only sentences, such as the session map | Same workflow | Reworded for hosts without plugin hooks |
| `references/*.md`, `scripts/docanchor.py`, `scripts/docanchor_export.py`, `defaults.json`, `LICENSE` | Same paths | Copied byte for byte |
| Router `skills/docanchor/SKILL.md` | Not generated | Maintained by hand; links each workflow once |

`--check` reports missing, stale, unexpected, and symlinked resources without writing.
It refuses to write through a symlink.

## Enforcement and release

| Gate | What it checks | Evidence |
|---|---|---|
| Unit tests | Generated files match; no Claude placeholders remain | [Distribution tests](../../tests/test_distribution.py) |
| Pre-commit and CI | `sync_portable.py --check` and prompt budgets | [CI workflow](../../.github/workflows/ci.yml) |
| Installer test | The skills CLI installs the bundle for ten agents, project and global | [Installer test](../../tests/test-skills-install.mjs) |
| GitHub Action | Runs the same checker from the tagged checkout; no second copy exists | [Action](../../action.yml) |
| Release | Reproducible, allowlisted ZIP with fixed timestamps and a SHA-256 sum | [Release packager](../../tools/package_release.py) |

The plugin hooks exist only in the Claude plugin. Portable hosts use the
`contextFile` block, pre-commit hooks, or CI instead. See the [freshness runtime](runtime.md).

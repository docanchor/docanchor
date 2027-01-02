<p align="center">
  <img src="docs/assets/hero.svg" alt="Docanchor: architecture docs that keep up with your code" width="100%">
</p>

<p align="center">
  <a href="https://github.com/docanchor/docanchor/actions/workflows/ci.yml"><img src="https://github.com/docanchor/docanchor/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/docanchor/docanchor/releases/latest"><img src="https://img.shields.io/github/v/release/docanchor/docanchor" alt="Release"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/docanchor/docanchor"><img src="https://api.scorecard.dev/projects/github.com/docanchor/docanchor/badge" alt="OpenSSF Scorecard"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT license"></a>
  <a href="https://www.conventionalcommits.org/"><img src="https://img.shields.io/badge/commits-conventional-fe5196.svg" alt="Conventional Commits"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-3776ab.svg" alt="Python 3.9+">
</p>

<p align="center">
  <b><a href="https://docanchor.pages.dev/">Website</a></b> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/benchmarks.md">Benchmarks</a> ·
  <a href="examples/order-service/README.md">Example</a> ·
  <a href="docs/automation.md">Automation</a>
</p>

# Docanchor: living architecture docs for Claude Code and AI coding agents

**Docanchor keeps a small architecture handbook in step with your code, gives your coding agent
a map of the whole project in a few hundred tokens, and teaches you the codebase while you work.**
It runs as a Claude Code plugin and as a portable Agent Skill for Codex, Cursor, GitHub Copilot,
Gemini CLI, OpenCode, and other agents.

## Why Docanchor

| What goes wrong today | What Docanchor does | Measured |
|---|---|---|
| Docs go stale a week after they are written | Fingerprints the exact functions and line ranges each page cites, and flags the page when that code changes, even after a commit | **0 false alarms** in 4,478 harmless edits, 1,847 of 1,847 real edits detected; checks 50,000 files in **0.2 s** |
| Moved code breaks every `#L120` link | Rewrites links whose cited code only moved, or whose file was renamed. No model, no tokens | Automatic after each Claude turn |
| Agents re-explore the repository every session | Loads a compact page map at session start, or writes it into `AGENTS.md` | About **400 tokens** for this repo; capped at 3,000 bytes |
| Context files bloat every turn | One model-visible description; everything else loads only when used | **180 bytes** in every session |
| AI wikis invent plausible details | Every claim links to source, tests, or decisions. Unknowns stay unknown. A checker catches dead links, moved anchors, and vanished symbols | Not measured yet |
| You ship code you do not understand | `/docanchor:learn` answers questions, gives a tour, quizzes you, and explains your branch | Inline, so you can ask follow-ups |

## Results

**A year of real commits.** We cited 82,147 functions in **27 popular repositories**, such as React, VS Code, Kubernetes, Django, and Node.js,
as they stood in December 2025, and checked the citations against December 2026:

| | Docanchor | Plain `#L10-L20` link |
|---|---:|---:|
| Unchanged code: still points at the right lines | **62,276 of 62,313** | 28,990 of 62,313 |
| Changed code: flagged | **14,394 of 14,403** | Never |

The other 9 changed functions were only reformatted. Independent parsers give the expected answers. 13 of the repositories were new to the checker:
its first run on them, before any fix, got 99.6% of the unchanged functions right. [Benchmarks](docs/benchmarks.md#4-drift-detection-accuracy) has each repository, the bugs that this found, and the limits.

**Controlled edits.** We made 6,325 single edits to 998 functions in **13 public repositories, one for each of 13 languages**, and asked
whether a page that cites the function is out of date:

| | Docanchor | Comparing the text at the cited lines |
|---|---:|---:|
| Real edits detected | **1,847 of 1,847** | 1,847 of 1,847 |
| False alarms on harmless edits | **0 of 4,478** | 3,691 of 4,478 |

Harmless edits are comments, blank lines, wrapped arguments, and changes elsewhere in the file. The commits are
pinned, no model is involved, and `python tools/language_benchmark.py` repeats it in about ten seconds after the
download. The first run had 1 miss and 16 false alarms; [benchmarks](docs/benchmarks.md) explains each and lists the limits.

**How it is tested.** Each number is from a script in this repository, and the raw results are in [benchmarks/results](benchmarks/results).

| Question | Test | Result |
|---|---|---|
| Is it fast in a large repository? | `tools/benchmark.py`, 50,000 synthetic files | Drift check at the end of a turn: 0.3 s |
| Does it find the right section without a model? | `tools/query_benchmark.py`, 8 fixed questions on this handbook | The first 3 sections hold 71% of the key terms, the whole handbook 89%. [Limits](docs/benchmarks.md#5-section-retrieval-without-a-model) |
| Does it work on each system? | Unit tests in CI on each pull request | Linux, macOS, and Windows, with Python 3.9 and 3.13 |
| Does it fit its own project? | Docanchor checks this repository's handbook in CI | 0 stale pages, or the build fails |

**We withdrew our agent-savings numbers.** Earlier versions of this page said that agents used 31% fewer
input tokens with Docanchor. An audit found that the test workspaces contained the answer key, and that
some answers used it. The harness no longer copies it. Until a clean run on public repositories is
published, we make no claim about agent cost or answer quality. See [benchmarks](docs/benchmarks.md).

## Quick start

### Claude Code

```text
/plugin marketplace add docanchor/docanchor
/plugin install docanchor@docanchor
/docanchor:setup
```

That is all. Setup writes a handbook under `docs/architecture/`, records a freshness baseline,
and from then on the plugin keeps it in step with your edits. If the project already has
architecture docs, setup adopts them in place: it maps them, fixes statements the code
contradicts, and tracks them from then on. Run `/docanchor:setup new` for a separate handbook instead. Choose **user scope** when asked,
so Docanchor works in every project. Python 3.9+ on `PATH` as `python3` enables the hooks and
checks (the macOS system Python works); the commands still run without it. **On Windows**, check that
`python3 --version` prints a version. The python.org installer adds only `python` and `py`, and then the hooks do not run.

### Codex, Cursor, Copilot, Gemini CLI, and other agents

```text
npx skills@1.12.2 add docanchor/docanchor --skill docanchor --agent codex --copy --yes
```

Replace `codex` with `cursor`, `github-copilot`, `gemini-cli`, `opencode`, `roo`, or `devin`.
Then ask your agent: *"Use the Docanchor skill to set up architecture documentation for this project."*
Setup offers to write the page map into `AGENTS.md`, which these agents read every session.
See the [installation guide](docs/installation.md) for global installs, updates, and host caveats.

### Any editor: Git and CI checks

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/docanchor/docanchor
    rev: v0.8.0
    hooks:
      - id: docanchor   # one gate: fix moved links, check structure, stop when cited code changed
```

### GitHub Actions

```yaml
- uses: actions/checkout@v7
- uses: docanchor/docanchor@v0.8.0
  with:
    fail-on: stale   # or review, or none to only annotate
```

The action annotates the changed lines that a page cites. It needs no token and makes no model or network calls.

### Moving from Archlens

Docanchor was named Archlens until December 2026. Your handbook keeps working: the checker still
reads `.archlens.json`, `.archlens-state.json`, and the old user config names, and the next `sync`
renames the state file (stage the removal with the `git rm --cached` command that `sync` prints).
Reinstall the plugin or skill under the new name:

```text
/plugin uninstall archlens@archlens
/plugin marketplace remove archlens
/plugin marketplace add docanchor/docanchor
/plugin install docanchor@docanchor
```

For the portable skill, run `npx skills@1.11.0 remove archlens --yes` (later versions leave some copies behind), then the `npx skills` command above.
For pre-commit, change the repository URL to `https://github.com/docanchor/docanchor` and the hook
IDs from `archlens*` to `docanchor*`. Rename `.archlens.json` to `.docanchor.json` when convenient.

## How it works

```mermaid
flowchart LR
    S["Session starts"] -->|"page map, ≤ 3 KB"| A["Agent works"]
    A -->|"opens a documented file"| P["Pointer to its page"]
    P --> A
    A -->|"turn ends"| H{"Cited code changed?"}
    H -->|"only moved"| F["Rewrite line links<br/>no model"]
    H -->|"changed"| R["Remind, or run update<br/>in an isolated task"]
    H -->|"no"| A
    R -->|"edit stale pages, then sync"| S
    F --> A
```

1. **Pages cite evidence.** A page links to source, often with a line range such as
   `order_service.py#L20-L38`. For Python, Docanchor records the syntax tree of the function
   around that range, so comments and formatting do not count and a moved function is followed.
2. **`sync` records a baseline** of every cited range and covered file after someone checks a page.
3. **`status` compares** current code with that baseline. Cited evidence that changed makes a page
   `stale`. Changes elsewhere in covered files only mark it for `review`.
4. **Hooks close the loop** in Claude Code. Session start loads the map, opening a documented file
   names its page once, and the end of each turn fixes moved links and reports stale pages.
   By default (`"autoUpdate": "commit"`), when the agent commits, Docanchor holds the commit once,
   the agent runs the update in a background task, and the docs land in the same commit as the code.

What the agent sees at session start (real output from the [example](examples/order-service/README.md)):

```text
## Architecture handbook (Docanchor)
Pages live in `docs/architecture/` (6 pages, 0 stale). Use them to find the right code fast and
to learn why it is built this way. Pages summarize; source is authoritative: confirm names, limits,
and behavior in the linked source before you answer or change code. ...

- `README.md` Understand the order example: The library stores an order and returns its ID. [covers order_service.py]
- `runtime/submit-order.md` What happens when the caller submits an order?: The library validates the input before it starts a write. [covers order_service.py]
- `decisions/ADR-001.md` ADR-001: Identify repeated submissions with a request key [covers order_service.py]
```

What `status` reports after someone changes the validation rule, and after a new header line
moves every function down (real output; `fix-anchors` then rewrites the moved links by itself):

```text
STALE docs/architecture/runtime/submit-order.md [FLOW-001] evidence-changed order_service.py#L20-L38 (submit_order); review: modified order_service.py
STALE docs/architecture/data.md [DATA] evidence-moved order_service.py#L10-L17 (connect) -> #L11-L18, evidence-moved order_service.py#L20-L38 (submit_order) -> #L21-L39; review: modified order_service.py
```

## Commands

| Command | What it does | Edits files |
|---|---|---|
| `/docanchor:setup [adopt \| new]` | Writes a small handbook from source evidence, or adopts existing docs in place, and records the baseline | Docs only |
| `/docanchor:update` | Fixes stale pages first, confirms review pages, then syncs them | Docs only |
| `/docanchor:check` | Audits evidence, links, anchors, diagrams, stale references, and freshness | No |
| `/docanchor:explain <scenario>` | Traces one flow with a diagram and a source-linked step table | No |
| `/docanchor:decide <choice>` | Drafts a decision record with options, tradeoffs, and a review trigger | Docs only |
| `/docanchor:learn [question \| tour \| quiz \| changes]` | Tutors you on the codebase | No |

Five commands run in an isolated task, so exploration never fills your conversation.
`update` runs in the background on Sonnet and starts from `brief`.
`learn` runs inline so you can keep asking. In other agents, ask for the same operations by name.

## What you get

```text
docs/architecture/
  README.md              Reading path, coverage table, and known gaps
  context.md             Users, boundaries, and external systems
  runtime/               Important flows: branches, failures, and recovery
  data.md                Ownership, lifecycle, and retention
  decisions/ADR-*.md     Why the design is this way, with alternatives
  glossary.md            One term per concept
  map.json               Which code each page covers
  .docanchor-state.json  Freshness baseline written by sync
```

Pages use Mermaid diagrams, short sentences, and plain words (an STE-inspired style).
Docanchor starts small: context, main units, and one important journey, then grows by risk.
See the complete [order-service example](examples/order-service/README.md).

## How it compares

| | Docanchor | OpenWiki | deepwiki-skill | claude-code-auto-memory | DeepWiki |
|---|---|---|---|---|---|
| Drift detection | Cited symbols and line ranges, no model | Claim evidence, skips model when clean | Model-driven update | Updater agent after changed turns or commits | Hosted regeneration |
| Your own page kinds and sections | `schema.json`, checked without a model | Not stated | Not stated | Not applicable | Steering file |
| Moved code or renamed files | Links rewritten automatically | Not stated | Not stated | Tracks moved files, no line links | Not applicable |
| Always-loaded cost | 180 B, plus ≤ 3 KB map | `AGENTS.md` block, size not stated | About 526 B, plus up to 70 KB per task | About 784 B, plus `CLAUDE.md` sections | MCP tools |
| Published benchmark | Drift accuracy on 27 popular repositories and 13 languages | Claim accuracy and coding tasks | None found | None found | None found |
| Tutor for the human | Questions, tour, quiz, changes | No | No | No | Chat |
| Runs | Locally, MIT, no telemetry | Local, MIT | Local, MIT | Local, MIT | Hosted |

Sources and the full review are in [benchmarks](docs/benchmarks.md#1-how-docanchor-compares).
OpenWiki and repowise have far larger communities and support more agents. Code-graph tools answer
"who calls this" better. [Fiberplane drift](https://github.com/fiberplane/drift) is a good choice if you
only want drift checks on documents you already have.

## Your own documentation schema

Docanchor ships with page kinds such as `runtime`, `data`, and `decision`. If your team has its own
structure, describe it in `docs/architecture/schema.json`:

```json
{
  "version": 1,
  "extends": "default",
  "kinds": {
    "runbook": {
      "path": "runbooks/*.md",
      "sections": ["Symptoms", "Steps", "Escalation"],
      "guidance": "One action per step. Link the alert.",
      "required": true
    }
  }
}
```

`docanchor.py schema --init` writes a first version from the sections your pages already share.
Setup writes new pages to your schema, and `check` reports pages that differ from it. When you edit the
schema later, only the pages it affects are marked for review, and `/docanchor:update` restructures them.
See [configuration](docs/configuration.md#documentation-schema).

## Publish it as a wiki

```text
python plugins/docanchor/scripts/docanchor.py export --root . --to mkdocs   # or sphinx, or markdown
```

The export writes a site folder for Material for MkDocs, Zensical, Sphinx, or any tool that reads Markdown.
Theme, menu, plugins, and extra pages are yours to change. Each page tells its readers whether the code that it cites
changed since the last check, and links open that code. In a flowchart, a box whose code changed gets a dashed outline.
See [wiki export and diagram evidence](docs/wiki.md).

## Configuration

Defaults work. To change them, add `.docanchor.json` to a project, or
`~/.config/docanchor/config.json` for every project:

```json
{
  "docsRoot": "docs/architecture",
  "contextBudget": 3000,
  "contextFile": "AGENTS.md",
  "autoUpdate": "commit",
  "fixAnchors": true,
  "filePointers": true
}
```

`autoUpdate` is `off`, `remind` (one message, no tokens), `commit` (default: the agent updates
stale pages in an isolated task before it commits, so docs ship with the code), or `auto`
(update in the background at the end of every turn). See [configuration](docs/configuration.md) and [automation](docs/automation.md).

## Command line

The checker is one dependency-free Python file:

```text
python plugins/docanchor/scripts/docanchor.py status --root .        # fresh, stale, review, unsynced
python plugins/docanchor/scripts/docanchor.py fix-anchors --root .   # rewrite moved line links
python plugins/docanchor/scripts/docanchor.py check --root . --strict
python plugins/docanchor/scripts/docanchor.py context --root . --write AGENTS.md
python plugins/docanchor/scripts/docanchor.py brief --root . --page FLOW-001   # what an update needs, with a sync --expect command
python plugins/docanchor/scripts/docanchor.py sync --root . --page FLOW-001
python plugins/docanchor/scripts/docanchor.py query --root . retry limit   # sections with line ranges
python plugins/docanchor/scripts/docanchor.py precommit --root .           # one gate: fix links, check, cited code
```

Use `python3` or `py -3` where needed. Everything except `sync`, `fix-anchors`, `precommit`
(which rewrites moved links), `brief` (which writes an update lock in the Git folder), and
`context --write` is read-only. See the [CLI reference](docs/cli.md).

## Trust and limits

- A stale flag means "check this page". It does not prove the prose is wrong.
- Code shows what happens, not why a person chose it. Decisions stay `proposed` until a human accepts them.
- Python and C-family files (JavaScript, TypeScript, Go, Rust, Java, C#, C/C++, and others) get
  symbol-level fingerprints; the C-family reader is a tokenizer with a structure heuristic, not a full parser. Other files and ranges
  outside one symbol use their content lines, without comments.
- "Fresh" means that the cited evidence did not change. It does not mean that the page is correct.
- When cited code changes and an identical copy stood elsewhere at the last sync, Docanchor reports a change and
  does not guess. If someone pastes a copy directly beside the code and edits the original in the same change,
  the link can follow the copy, because the result looks the same as new code added next to it.
- In a Python file that the local Python cannot parse, functions are compared as text, so reformatted code counts as changed.
  With an unclosed bracket or string in the file, every citation of it counts as changed.
- Ruby is compared as text. If a method is deleted and an identical one between the same lines is added to another
  class, the link follows it.
- Known misses: a `#` in YAML block text counts as a comment, and code that only a compiler can read,
  such as macros that hide brackets, falls back to a wider range or to text.
- Plugin hooks use the handbook at the Git root. In a monorepo with a handbook in a subfolder, start the agent
  in that folder, or check it with the GitHub Action's `root` input or `--root`.
- We have no valid measurement yet of agent cost, answer quality, or coding tasks.
- Docanchor has no server, no telemetry, and no network calls. Your agent's provider policy still applies.
- The writing style is STE-inspired, not certified ASD-STE100.

## Learn more

- [Benchmarks, competitor review, and raw data](docs/benchmarks.md)
- [Automation for Claude Code, other agents, Git, and CI](docs/automation.md)
- [Wiki export and diagram evidence](docs/wiki.md)
- [Installation, updates, and troubleshooting](docs/installation.md)
- [Context architecture and budgets](docs/context-efficiency.md)
- [How Docanchor itself works](docs/architecture/README.md), documented with Docanchor
- [Method and research](docs/methodology.md)
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Support](SUPPORT.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md)

MIT licensed. Independent project; not affiliated with Anthropic or ASD.

# Benchmarks

Three questions matter for a documentation skill:

1. **Context cost.** How much does it add to every session, and to each task?
2. **Speed at scale.** Can drift detection run after every agent turn?
3. **Answer quality.** Do agents answer project questions better or cheaper with it?

All numbers below come from scripts in this repository. Rerun them before you rely on them.

## 1. How Docanchor compares

Reviewed on 8 November 2026 from each project's own documentation and files.
Star counts and vendor claims are as published, not verified by us.

| Tool | How it stays current | Always-loaded cost | Accuracy safeguards | Agents |
|---|---|---|---|---|
| **Docanchor** | Local fingerprints of cited functions, line ranges, and covered files. Hooks, pre-commit, or CI flag drift; an isolated task rewrites | 180 B description, plus a map of at most 3 KB only where a handbook exists | Evidence links, symbol-level drift, moved-anchor detection, stale prose references, "unknown" rule | Claude plugin with hooks; portable skill; `AGENTS.md` block |
| [OpenWiki](https://github.com/langchain-ai/openwiki) | Claims tied to line-range evidence; clean updates skip model work. Manual run or scheduled CI PR | A managed `AGENTS.md` block; size not stated | Grounded claims with versioned evidence | Runs through the host agent's session or its own provider |
| [repowise](https://github.com/repowise-dev/repowise) | Per-commit incremental index; path, symbol, and command drift checks | Up to 10 MCP tools | Symbol findings need proof from Git | MCP clients |
| [Fiberplane drift](https://github.com/fiberplane/drift) | Doc anchors to `file#Symbol` with a normalized AST hash; CI fails when stale | Near zero | Symbol-level, ignores reformatting | Skill; detection only |
| [Swimm](https://docs.swimm.io/) | Docs coupled to code snippets and tokens; auto-sync check on PRs | Not stated | Element-level coupling | IDE and MCP; commercial |
| [deepwiki-skill](https://github.com/natsu1211/deepwiki-skill) | Model-driven `--update` | About 526 B descriptions; 3.7 KB skill plus up to 70 KB references per task | Line citations, Mermaid validation | Skill hosts |
| [claude-code-auto-memory](https://github.com/severity1/claude-code-auto-memory) | Starts an updater agent at turn end whenever files changed | About 784 B descriptions plus managed `CLAUDE.md` sections | None stated | Claude Code |
| [DeepWiki](https://docs.devin.ai/work-with-devin/deepwiki) | Hosted regeneration | MCP tools, on demand | Code links; users report stale and wrong pages | Web and MCP |
| [Aider repo map](https://aider.chat/docs/repomap.html), [CodeGraph](https://github.com/colbymchenry/codegraph), [Serena](https://github.com/oraios/serena) | Recomputed from code | Symbol maps or MCP tools | Deterministic, but no rationale or design history | Varies |

What Docanchor does that none of the reviewed tools combine: a hard always-loaded budget
enforced in CI, model-free drift detection on cited symbols, published answer-quality
benchmarks including a failed run, and a built-in tutor for the human (`/docanchor:learn`).

Where others are ahead: OpenWiki and repowise have far larger communities;
code-graph tools answer "who calls this" questions that a handbook does not;
Swimm couples individual tokens, not just functions and line ranges.

## 2. Speed at scale

`python tools/benchmark.py` builds synthetic Git repositories, syncs every page,
changes 25 files, and times each operation (median of three runs).
Apple Silicon laptop, Python 3.9.6.

| Synthetic repo | sync | status | context | Stop hook | check | Map bytes | State file |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1,000 files, 20 pages | 50 ms | 38 ms | 39 ms | 60 ms | 10 ms | 2,264 | 37,035 |
| 10,000 files, 100 pages | 84 ms | 80 ms | 89 ms | 110 ms | 29 ms | 2,990 | 361,186 |
| 50,000 files, 300 pages | 230 ms | 194 ms | 212 ms | 273 ms | 73 ms | 2,993 | 1,840,768 |

Every synthetic page cites a line-range anchor, so these times include anchor checks.
The map stays inside its 3,000-byte budget at 300 pages. It keeps each page's summary before its
coverage list, fills them in reading order while they fit, and lists how many pages it left out
only when even titles do not fit.
The first implementation scanned every file for every page and took 4.1 s at 50,000 files.
Sorted prefix ranges cut that to about 0.3 s, fast enough for a per-turn hook.
The stop hook now skips its second freshness pass when no link moved, which keeps it under 0.3 s
even with symbol fingerprints for C-family files and per-range tracking inside functions.

| Session map | Bytes | ~Tokens | Handbook bytes | Map / handbook |
|---|---:|---:|---:|---:|
| This repository | 1,618 | 405 | 20,650 | 7.8% |
| Order example | 1,105 | 277 | 7,469 | 14.8% |

### Hook latency in a real session

The table above times functions inside one process, on synthetic files of a few lines.
Claude Code starts one process for each hook, and real source files are long.
`python tools/hook_benchmark.py` measures that: the median of nine real processes for each event,
here on the trial monorepo (22 pages, 81 line-range citations) on the same laptop.

| Event | How often | 0.4.0 | 0.5.0 |
|---|---|---:|---:|
| Bash call that is not a commit | Every Bash call | 36 ms | 14 ms |
| Any tool call in a project without a handbook | Every Read, Edit, Write, and Bash call | 36 ms | 14 ms |
| Read or Edit of a documented file | Every Read, Edit, and Write call | 55 ms | 34 ms |
| Session start | Once | 213 ms | 100 ms |
| Turn end | Every turn | 218 ms | 103 ms |
| Agent commit | Every commit | 219 ms | 103 ms |

Starting Python alone takes 10 ms on this machine. Two changes made the difference.
A small hook entry answers the common cases before it loads the checker, which Python otherwise
compiles again for every call. And `status` no longer parses a cited file whose content is unchanged:
on the trial monorepo that parse was 156 of 225 ms.

## 3. Answer quality and cost with real agent sessions

`python tools/model_benchmark.py` copies one snapshot of this repository into three workspaces
and asks Claude Code (Sonnet, read-only tools: Read, Grep, Glob) eight architecture questions,
three times each, under each condition:

- **no-handbook:** `docs/architecture/` removed. The other docs remain.
- **handbook:** the handbook exists, but nothing tells the agent about it.
- **docanchor:** the handbook plus the Docanchor plugin, which loads the page map at session start.

A separate Sonnet call grades each answer blind against a fixed answer key
([questions and keys](../benchmarks/questions/docanchor.json)). User settings, plugins,
and MCP servers are excluded from every session. Raw answers, grades, and usage are in
[`benchmarks/results/model-sonnet.json`](../benchmarks/results/model-sonnet.json).

| Condition | Key-fact recall (95% CI) | Wrong claims / answer | Input tokens | Uncached input | Output | Turns | Cost | Time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| no-handbook | 86% (79%-94%) | 0.12 | 24,952 | 4,184 | 861 | 4.2 | $0.022 | 9.6 s |
| handbook | 84% (76%-92%) | 0 | 23,778 | 3,493 | 858 | 3.9 | $0.020 | 9.3 s |
| docanchor | 89% (82%-95%) | 0.04 | 17,253 | 2,579 | 651 | 3.1 | $0.015 | 7.0 s |

![Benchmark chart](assets/benchmark.svg)

**Result:** with Docanchor, answers were at least as good (the intervals overlap) and used
31% fewer input tokens, 26% fewer turns, 32% less cost, and 27% less time than without a handbook.
A handbook alone saved almost nothing: the agent rarely looked for it.
This matches Vercel's finding that always-loaded context beats on-demand discovery.
The `docanchor` sessions also had the file-pointer hook, which names a file's page when the agent opens it.

| Question | no-handbook | handbook | docanchor |
|---|---:|---:|---:|
| config-order | 100% | 100% | 100% |
| hook-safety | 100% | 100% | 78% |
| isolation | 83% | 92% | 75% |
| json-map | 92% | 67% | 100% |
| other-agents | 58% | 75% | 100% |
| portable-sync | 92% | 75% | 100% |
| staleness | 67% | 67% | 60% |
| summary-limit | 100% | 100% | 100% |

The first grading used an answer key written before the `review` tier existed, so the judge
marked correct statements about it as wrong. We corrected the key and re-graded every stored
answer with `--rejudge`; no session was re-run. Grades moved by up to 4 points per condition,
which shows the size of judge noise.

### What the first run taught us

The first version of the map said "read pages before source".
Agents then treated a page summary as the whole answer. One answer said it had
"only read the README" and had not opened the generator. Recall fell to 80%,
against 90% without a handbook ([raw run](../benchmarks/results/model-sonnet-map-v1.json)).
Two fixes closed the gap:

1. The map now says that pages summarize and source is authoritative.
2. The run exposed a real coverage gap. This handbook had only one table row about
   how the portable skill is generated. A [distribution page](architecture/distribution.md)
   now covers it, and `portable-sync` recall rose from 17% to 100%.

A thin page can make an agent less thorough than no page.
Keep coverage gaps listed in the index, and keep summaries accurate.

### Limits

- One small repository (about 100 files). Agents can search it quickly without help,
  so savings on large repositories are likely larger, but they are not measured here.
- 24 answers per condition. Differences in recall below about 8 points are noise.
- The judge is a model. It is blind to the condition, but it can be strict or lenient.
- Questions are about architecture and rationale. This does not measure coding tasks.
- The final run cost $1.36 for 72 answers, plus about $0.30 for each grading pass.

## 4. Drift detection accuracy

`python tools/drift_benchmark.py` copies each cited file to a temporary folder, applies one edit
with a known right answer, and asks the checker what changed. A real change is a literal or operator
edited inside the range, deleted lines, a Python statement moved out of its block, or a renamed symbol.
A harmless edit is lines added above the file, a comment added inside the range or at the end of a
line, added blank lines and trailing spaces, or an edit outside the cited symbol or sub-range.
Python edits are verified with the syntax tree, so the expected answer is certain.

| Citations | Version | Real changes detected | Harmless edits flagged |
|---|---|---:|---:|
| Trial monorepo handbook: 81 citations | 0.4.0 | 213 of 217 (98.2%) | 52 of 420 (12.4%) |
| | 0.5.0 | 226 of 226 (100%) | 0 of 420 (0.0%) |
| Every Python function and class in its engine: 1,140 | 0.5.0 | 3,260 of 3,260 | 0 of 5,683 |
| Every TypeScript function in its web client: 192 | 0.5.0 | 351 of 353 | 1 of 868 |
| This repository's handbook: 5 citations | 0.5.0 | 15 of 15 | 0 of 25 |

Citations that authors write by hand are less tidy than whole functions, and that is where 0.4.0
failed. A range that ended one blank line after a function, covered two functions, or covered
module-level constants fell back to a hash of the raw text. A new comment then counted as a change.
A cited sub-range also ignored indentation, so a Python statement that moved out of its `if` block
was missed. 0.5.0 fingerprints every range by its content lines: comments and blank lines are left
out, and indentation is kept where it has meaning.

The three wrong answers on TypeScript are limits of this benchmark and of duplicates. One comment
was inserted inside a template literal, which is a real change. Two deleted blocks had an identical
copy elsewhere in the file, so the checker reported them as moved.

Limits: one edit at a time. The 0.4.0 row has fewer real edits because that version found no
enclosing symbol for some ranges. The monorepo is not part of this repository, so only the last row can be rerun here
([`benchmarks/results/drift.json`](../benchmarks/results/drift.json)); use `--root` on your own project.
The benchmark tests fingerprints, not whether a page's prose is still right.

## 5. Section retrieval without a model

`python tools/query_benchmark.py` asks the `query` command the same eight questions and compares
three ways to load handbook text. Key-term recall is the share of the answer key's content words
that the loaded text contains. It shows whether the needed text was loaded. It does not show
answer quality. Results: [`benchmarks/results/query.json`](../benchmarks/results/query.json).

| Load | This repository: bytes | Key-term recall | Trial monorepo: bytes | Key-term recall |
|---|---:|---:|---:|---:|
| Every mapped page | 21,371 | 89% | 220,507 | 100% |
| Whole pages of the top 3 sections | 8,989 | 82% | 31,393 | 97% |
| Top 3 sections | 6,589 | 71% | 6,281 | 84% |
| Top 5 sections | 10,109 | 78% | 10,145 | 91% |

What this says:

- On a small handbook, sections save about a quarter of the bytes and lose 11 points of recall.
  Reading whole pages is the better default there, so the session map names `query` only
  from eight pages up.
- On the trial monorepo, with long adopted documents, the top three sections are a fifth of the
  bytes of their whole pages, for 13 points less recall. Five sections close half of that gap.
- Treat a section as a first read. Widen to the page when the answer is not there.

Limits: the trial monorepo is not part of this repository, so its column cannot be rerun here, and its
eight answer keys were written from its own handbook. The question text is the query; an agent can
choose better words. No model was called, so the effect on answer quality and cost is not measured.

We also tried 18 ranking variants at fixed byte budgets: larger retrieval units, merged small
sections, and a page-level score. None moved recall by more than 3 points on these 16 questions,
which is noise, so the ranking is unchanged.

## Rerun

```text
python tools/drift_benchmark.py
python tools/hook_benchmark.py
python tools/query_benchmark.py
python tools/benchmark.py
python tools/model_benchmark.py --questions benchmarks/questions/docanchor.json --reps 3
python tools/model_benchmark.py --report benchmarks/results/model-sonnet.json
python tools/render_charts.py
```

Use `--repo` and your own question file to benchmark another project with a handbook.
The model benchmark spends real usage; start with `--reps 1`.

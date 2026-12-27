# Benchmarks

Three questions matter for a documentation skill:

1. **Context cost.** How much does it add to every session, and to each task?
2. **Speed at scale.** Can drift detection run after every agent turn?
3. **Answer quality.** Do agents answer project questions better or cheaper with it?

All numbers below come from scripts in this repository. Rerun them before you rely on them.

## 1. How Docanchor compares

Reviewed on 27 December 2026 from each project's own documentation and files. We did not run these tools
side by side. Vendor claims are as published, not verified by us.

| Tool | How it stays current | Always-loaded cost | Accuracy safeguards | Agents |
|---|---|---|---|---|
| **Docanchor** | Local fingerprints of cited functions, line ranges, and covered files. Hooks, pre-commit, or CI flag drift; an isolated task rewrites | 180 B description, plus a map of at most 3 KB only where a handbook exists | Evidence links, symbol-level drift, moved-link repair, project schema, "unknown" rule | Claude plugin with hooks; portable skill; `AGENTS.md` block; GitHub Action |
| [OpenWiki](https://github.com/langchain-ai/openwiki) | Claims tied to line-range evidence; clean updates skip model work. Manual run or scheduled CI PR | Managed `AGENTS.md` and `CLAUDE.md` blocks; size not stated | Grounded claims with versioned evidence; published claim and coding-task evaluations | Ten agent integrations; local MCP search |
| [repowise](https://github.com/repowise-dev/repowise) | Per-commit incremental index; path, symbol, command, link, and heading checks without a model | MCP tools and a managed instruction file | Symbol findings need proof from Git; decision capture; published benchmarks | Hooks for Claude Code, Codex, and Cursor; MCP; PR bot. AGPL-3.0 |
| [Fiberplane drift](https://github.com/fiberplane/drift) | Doc anchors to `file#Symbol` with a normalized AST hash; CI fails when stale | Near zero | Symbol-level, ignores reformatting | Skill; detection only |
| [deepwiki-skill](https://github.com/natsu1211/deepwiki-skill) | Model-driven `--update` | About 526 B descriptions; 3.7 KB skill plus up to 70 KB references per task | Line citations, Mermaid validation | Skill hosts |
| [claude-code-auto-memory](https://github.com/severity1/claude-code-auto-memory) | Starts an updater agent after changed turns, or only on commits | About 784 B descriptions plus managed `CLAUDE.md` sections | Tracks moved and deleted files | Claude Code |
| [DeepWiki](https://docs.devin.ai/work-with-devin/deepwiki) | Hosted regeneration, with a steering file | MCP tools, on demand | Code links | Web and MCP |
| [Understand-Anything](https://github.com/KnowifyLab/Understand-Anything) | Knowledge graph with change impact | Not reviewed | Not reviewed | Guided tours and a visual dashboard |
| [CodeGraph](https://github.com/colbymchenry/codegraph), [Graphify](https://github.com/Graphify-Labs/graphify), [Serena](https://github.com/oraios/serena) | Recomputed from code; CodeGraph syncs automatically | MCP tools | Deterministic code structure. Serena adds memories, Graphify adds rationale nodes | Many |

We found this combination in none of the reviewed tools: a hard always-loaded budget enforced in CI,
drift detection on cited ranges and symbols without a model, automatic repair of moved line links,
and page structure from a project schema. Each part alone exists elsewhere, except that we did not
find link repair in the documentation we read.

Where others are ahead: OpenWiki and repowise have far larger communities, more agent integrations, and
benchmarks of answers or coding tasks. Code-graph tools answer "who calls this" questions that a
handbook does not. Fiberplane drift uses real parsers. Understand-Anything has richer tours.

## 2. Speed at scale

`python tools/benchmark.py` builds synthetic Git repositories, syncs every page,
changes 25 files, and times each operation (median of three runs).
Apple Silicon laptop, Python 3.9.6.

| Synthetic repo | sync | status | context | Stop hook | check | Map bytes | State file |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1,000 files, 20 pages | 94 ms | 50 ms | 52 ms | 98 ms | 11 ms | 2,289 | 38,156 |
| 10,000 files, 100 pages | 118 ms | 80 ms | 91 ms | 128 ms | 30 ms | 2,995 | 366,787 |
| 50,000 files, 300 pages | 288 ms | 219 ms | 473 ms | 322 ms | 78 ms | 2,983 | 1,857,569 |
| 50,000 files, version 0.6.0 on the same day | 261 ms | 191 ms | 443 ms | 285 ms | 77 ms | 2,983 | 1,840,768 |

The new source reader makes this about 5 to 15% slower than 0.6.0. Timings vary between days: an earlier
run of 0.6.0 took 212 ms for `context`.

Every synthetic page cites a line-range anchor, so these times include anchor checks.
The map stays inside its 3,000-byte budget at 300 pages. It keeps each page's summary before its
coverage list, fills them in reading order while they fit, and lists how many pages it left out
only when even titles do not fit.
The first implementation scanned every file for every page and took 4.1 s at 50,000 files.
Sorted prefix ranges cut that to about 0.3 s, fast enough for a per-turn hook.
The stop hook now skips its second freshness pass when no link moved, which keeps it near 0.3 s
even with symbol fingerprints for C-family files and per-range tracking inside functions.

| Session map | Bytes | ~Tokens | Handbook bytes | Map / handbook |
|---|---:|---:|---:|---:|
| This repository | 1,613 | 404 | 24,090 | 6.7% |
| Order example | 1,106 | 277 | 7,469 | 14.8% |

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

## 3. Answer quality and cost: withdrawn

**Do not rely on the numbers in this section.** `tools/model_benchmark.py` copied the whole repository
into each test workspace, including the answer key in `benchmarks/questions/`. In December 2026 we
audited the stored answers. Four of the 72 answers in the final run, and nine in the first run, cite that file.
None of the four was in the `docanchor` condition, but the other conditions did not get a fair test, so the
comparison is not valid. The harness now leaves out the questions, past answers, and reports about them.
We have not repeated the run. The old tables stay here so that the correction is visible.

Method: eight architecture questions about this repository, three times each, in three workspaces
(no handbook, handbook only, handbook with the plugin), Claude Sonnet with read-only tools, and a
blind model judge. Raw data: [`model-sonnet.json`](../benchmarks/results/model-sonnet.json) and
[`model-sonnet-map-v1.json`](../benchmarks/results/model-sonnet-map-v1.json).

| Condition | Key-fact recall (95% CI) | Wrong claims / answer | Input tokens | Uncached input | Output | Turns | Cost | Time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| no-handbook | 86% (79%-94%) | 0.12 | 24,952 | 4,184 | 861 | 4.2 | $0.022 | 9.6 s |
| handbook | 84% (76%-92%) | 0 | 23,778 | 3,493 | 858 | 3.9 | $0.020 | 9.3 s |
| docanchor | 89% (82%-95%) | 0.04 | 17,253 | 2,579 | 651 | 3.1 | $0.015 | 7.0 s |

One observation does not depend on the comparison. The first version of the session map said "read pages
before source", and one answer reported that it had "only read the README". The map now says that pages
summarize and that source is authoritative.

A valid run needs public repositories that we did not write, questions with keys kept outside the
workspace, more than one judge, and coding tasks with tests.

## 4. Drift detection accuracy

### Public repositories, thirteen languages

`python tools/language_benchmark.py` fetches [13 public repositories](../benchmarks/repos.json) at pinned
commits and makes one edit at a time to up to about 100 functions in each. It takes about ten seconds after the
download and uses no model. Anyone can rerun it.

- **Real edits:** a number, operator, string, or called name changed, or a statement deleted.
- **Harmless edits:** lines added above the function, a comment or blank line added inside it, a comment at
  a line end, call arguments wrapped over several lines, or a number changed in other code of the file.
- **Expected answers** come from the edit itself and from line layout, not from the checker's reader.
- **Baseline:** compare the text at the cited line numbers, which is what a plain `#L10-L20` link gives you.

| Language | Repository | Functions | Real edits detected | False alarms | False alarms, 0.6.0 | False alarms, line text |
|---|---|---:|---:|---:|---:|---:|
| Python | [pallets/click](https://github.com/pallets/click/tree/fb0a8e1a6283e5267478120a6cc0a01909fff3b0) | 51 | 88 of 88 | 0 of 213 | 0 of 213 | 167 of 213 |
| TypeScript | [vuejs/core](https://github.com/vuejs/core/tree/2f58b13776679d67f1de87f45e148d72ea73ef9e) | 101 | 172 of 172 | 0 of 488 | 14 of 488 | 406 of 488 |
| JavaScript | [expressjs/express](https://github.com/expressjs/express/tree/43fca52d28a422c8be48fd489cbd4f2d6152bab6) | 19 | 32 of 32 | 0 of 94 | 4 of 94 | 77 of 94 |
| Go | [spf13/cobra](https://github.com/spf13/cobra/tree/7e347144575b042e329f09a3d14110197f6d293a) | 50 | 78 of 78 | 0 of 227 | 8 of 227 | 181 of 227 |
| Rust | [sharkdp/fd](https://github.com/sharkdp/fd/tree/d5e53849ce96ee1dd8a9a8daa50942bc820d7811) | 71 | 101 of 101 | 0 of 295 | 1 of 295 | 252 of 295 |
| Java | [apache/commons-lang](https://github.com/apache/commons-lang/tree/9f8fbc028f3d2b85c851fd1f194331cbe2eb0bd2) | 102 | 278 of 278 | 0 of 487 | 20 of 487 | 416 of 487 |
| Kotlin | [square/moshi](https://github.com/square/moshi/tree/fda59acd68a0fc884c16f659fcaa899d67d3e7ec) | 102 | 214 of 214 | 0 of 474 | 15 of 474 | 402 of 474 |
| C | [curl/curl](https://github.com/curl/curl/tree/8614f13ce32f25de58a7d523348060c6a9017d13) | 100 | 232 of 232 | 0 of 488 | 14 of 488 | 393 of 488 |
| C++ | [fmtlib/fmt](https://github.com/fmtlib/fmt/tree/eef3f7c2ac652512f11a784cef7916486d68ba09) | 58 | 140 of 140 | 0 of 277 | 2 of 277 | 219 of 277 |
| C# | [JamesNK/Newtonsoft.Json](https://github.com/JamesNK/Newtonsoft.Json/tree/52fa3aef1f2cadcd3a3f874251eddc98d3efbbaa) | 100 | 167 of 167 | 0 of 450 | 43 of 450 | 383 of 450 |
| Swift | [Alamofire/Alamofire](https://github.com/Alamofire/Alamofire/tree/e2b7fd322870326a017e5612c99d66862e4256d2) | 100 | 159 of 159 | 0 of 471 | 5 of 471 | 393 of 471 |
| Ruby | [rack/rack](https://github.com/rack/rack/tree/9ea4721aa55ca62e02f2083ffa1e3a1a2cea730e) | 100 | 141 of 141 | 0 of 357 | 0 of 357 | 289 of 357 |
| PHP | [guzzle/guzzle](https://github.com/guzzle/guzzle/tree/69dc6662a952afe802faaf64798b6c3da5697fda) | 44 | 45 of 45 | 0 of 157 | 0 of 157 | 113 of 157 |
| **All** | | **998** | **1,847 of 1,847** | **0 of 4,478** | 126 of 4,478 | 3,691 of 4,478 |

For every harmless edit, Docanchor also reported the right new line range (4,478 of 4,478).
The baseline's false alarms are mostly lines that only moved.

**How we got here.** We chose these repositories after the reader was written. The first run detected 1,857 of
1,858 real edits and raised 16 false alarms in 4,550. We examined all 17. Seven were a checker bug with C#
verbatim strings, which we fixed. The other ten were wrong labels in the benchmark: "code" inside
a Go raw string or a C comment. We corrected the labels, so the table is no longer a blind test.

Limits: synthetic edits, one at a time, in functions with a regular layout. Zero in this table does not mean
zero in your project. Known misses are in [the README](../README.md#trust-and-limits). A detected change means that
the cited code changed, not that the page is wrong.

### A year of real commits in 27 popular repositories

`python tools/history_benchmark.py` takes a commit from about December 2025 in each of
[27 popular repositories](../benchmarks/history-repos.json), cites up to 4,000 functions as they stood, and asks the
checker about a commit from about December 2026. These are the edits that people made, not edits that we made up.

- **Expected answers** come from [tree-sitter](https://tree-sitter.github.io/) grammars, which share no code with the checker.
  A function changed when its syntax tree changed, apart from comments and layout.
- **Baseline:** a plain link with the old line numbers. It is wrong when other text now stands at those lines.
  A link still counts as right when only a comment inside the function changed.
- The commits are pinned, and no model is involved. The checker needs 0.5 ms for each citation.

| Repository | Language | Functions | Unchanged code: plain link points at the wrong lines | Unchanged code: kept or followed to the right lines | Changed code: flagged | Name gone: flagged, or followed to the same text |
|---|---|---:|---:|---:|---:|---:|
| [vercel/next.js](https://github.com/vercel/next.js/tree/3274eaaf893629062452d8b2ac2311235cabbbce) | TypeScript | 3,745 | 1,163 of 2,529 | 2,527 of 2,529 | 779 of 779 | 437 of 437 |
| [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp/tree/f81a5a79b057ddc4f09ca02718eaa037b16dc07b) | C++ | 1,497 | 658 of 759 | 759 of 759 | 403 of 403 | 335 of 335 |
| [golang/go](https://github.com/golang/go/tree/203c30e5a71d9c7be4c271af79364a1120c6c541) | Go | 4,011 | 1,181 of 3,589 | 3,589 of 3,589 | 293 of 293 | 129 of 129 |
| [nodejs/node](https://github.com/nodejs/node/tree/ab69a4f23711d37b0afd7ceba6960deac1910fda) | JavaScript | 2,357 | 1,080 of 1,540 | 1,533 of 1,540 | 555 of 555 | 262 of 262 |
| [home-assistant/core](https://github.com/home-assistant/core/tree/840c3e475f4d5e45888debe12966d94c469d2b16) | Python | 4,001 | 1,211 of 1,359 | 1,356 of 1,359 | 2,223 of 2,230 | 412 of 412 |
| [git/git](https://github.com/git/git/tree/5ee38162b53799059288bc672b6c525737654afb) | C | 4,001 | 1,574 of 3,167 | 3,167 of 3,167 | 722 of 722 | 112 of 112 |
| [discourse/discourse](https://github.com/discourse/discourse/tree/caa0adc8fb0db8c22c22dd734e8ba3c5aab7ea06) | Ruby | 4,005 | 924 of 2,973 | 2,971 of 2,973 | 704 of 704 | 328 of 328 |
| [square/okhttp](https://github.com/square/okhttp/tree/eaf0ced0d2ee4b50ac3312bff1df82cfb3f6ed51) | Kotlin | 1,199 | 422 of 1,069 | 1,069 of 1,069 | 88 of 88 | 42 of 42 |
| [apache/kafka](https://github.com/apache/kafka/tree/6def8f0aa71bae54dee3412140d408818abcc8b1) | Java | 4,002 | 1,544 of 3,533 | 3,533 of 3,533 | 281 of 281 | 188 of 188 |
| [tokio-rs/tokio](https://github.com/tokio-rs/tokio/tree/664b1d866772c69aa8358a0fe9059919c70bbf22) | Rust | 2,606 | 1,111 of 2,142 | 2,142 of 2,142 | 379 of 379 | 85 of 85 |
| [AvaloniaUI/Avalonia](https://github.com/AvaloniaUI/Avalonia/tree/d07d5a0aa784adb6e7d095a551d62ee11d7d95ea) | C# | 4,003 | 1,188 of 3,007 | 3,007 of 3,007 | 658 of 658 | 338 of 338 |
| [symfony/symfony](https://github.com/symfony/symfony/tree/6613575f71bfbe46738b583631651821501af298) | PHP | 4,000 | 736 of 3,462 | 3,459 of 3,462 | 519 of 519 | 19 of 19 |
| [vapor/vapor](https://github.com/vapor/vapor/tree/7bb6ad2c83fd7e9b2f68306c2255dd0e5e14f7f0) | Swift | 402 | 29 of 36 | 36 of 36 | 133 of 133 | 233 of 233 |
| [facebook/react](https://github.com/facebook/react/tree/b8346a23d1f3d2d9343c87efcae3bd9421cd3047) | JavaScript | 842 | 159 of 708 | 708 of 708 | 48 of 48 | 86 of 86 |
| [microsoft/vscode](https://github.com/microsoft/vscode/tree/efda38e70c05a91a89e6d8261990aa2463b935bd) | TypeScript | 4,001 | 1,432 of 3,059 | 3,059 of 3,059 | 630 of 630 | 312 of 312 |
| [kubernetes/kubernetes](https://github.com/kubernetes/kubernetes/tree/5a0d3e2fd9a437f38c0243f8f8c0dc8c726d3086) | Go | 4,002 | 1,490 of 3,010 | 3,010 of 3,010 | 808 of 808 | 184 of 184 |
| [fastapi/fastapi](https://github.com/fastapi/fastapi/tree/48f3584d8bf2326e26b5ccd4fc26156a49e6937b) | Python | 253 | 50 of 75 | 75 of 75 | 97 of 97 | 81 of 81 |
| [bitcoin/bitcoin](https://github.com/bitcoin/bitcoin/tree/97d3e0c9f7b8ed07bfdcd0280d091edc077fec8c) | C++ | 3,516 | 1,553 of 2,582 | 2,582 of 2,582 | 766 of 766 | 168 of 168 |
| [django/django](https://github.com/django/django/tree/75c356457b9c742933124e6dc2eb7422135c5c30) | Python | 3,619 | 1,584 of 3,316 | 3,316 of 3,316 | 261 of 262 | 41 of 41 |
| [spring-projects/spring-boot](https://github.com/spring-projects/spring-boot/tree/3b8ef95bb4d1642988bd7f1a74bc31fd50d77479) | Java | 4,008 | 3,641 of 3,649 | 3,649 of 3,649 | 175 of 175 | 184 of 184 |
| [redis/redis](https://github.com/redis/redis/tree/41eb2cb372fb7b90b72004f4fe455a0195823f59) | C | 1,168 | 553 of 986 | 986 of 986 | 170 of 170 | 12 of 12 |
| [jellyfin/jellyfin](https://github.com/jellyfin/jellyfin/tree/6d6fd2e6cb1f90ee3c24b49db4846550d08a342d) | C# | 3,395 | 1,087 of 2,736 | 2,736 of 2,736 | 580 of 580 | 79 of 79 |
| [rails/rails](https://github.com/rails/rails/tree/1aa97e7f4933d1f85f5f95d48626505479c8b5f9) | Ruby | 4,003 | 2,236 of 3,168 | 3,154 of 3,168 | 648 of 648 | 187 of 187 |
| [astral-sh/ruff](https://github.com/astral-sh/ruff/tree/3945055f401c53bfb392732823518ce29e0aaba9) | Rust | 4,008 | 1,721 of 2,319 | 2,315 of 2,319 | 877 of 877 | 812 of 812 |
| [laravel/framework](https://github.com/laravel/framework/tree/49be9fa4207424902560070094aad8e81493caef) | PHP | 4,007 | 2,700 of 3,121 | 3,121 of 3,121 | 839 of 839 | 47 of 47 |
| [ktorio/ktor](https://github.com/ktorio/ktor/tree/8e2dd499899f54b6010eca571308ff596c7822b9) | Kotlin | 3,769 | 1,544 of 2,870 | 2,868 of 2,870 | 631 of 632 | 264 of 267 |
| [apple/swift-nio](https://github.com/apple/swift-nio/tree/6323f1689970aba0c20c5b8c531e610e478c5a05) | Swift | 1,727 | 752 of 1,549 | 1,549 of 1,549 | 127 of 127 | 51 of 51 |
| **All** |  | **82,147** | **33,323 of 62,313** | **62,276 of 62,313** | **14,394 of 14,403** | **5,428 of 5,431** |

**First run on code it had not seen.** We used 14 of the repositories to find and fix bugs in the reader. Then we added
13 more and ran them once before we changed anything: 29,053 of 29,165 unchanged functions were right (99.6%), and
7,737 of 7,744 changed ones were flagged ([raw data](../benchmarks/results/history-first-run.json)). Of the 112 false alarms, 97 were in Home Assistant. It uses Python 3.14
syntax, and the checker ran on Python 3.13. The run also found bugs in the TypeScript and C# readers. We fixed these, so the table above is not a blind test.

**What is left.** We examined every disagreement in the table. The 9 changed and 3 gone functions that were not flagged
have the same behavior as before: long strings split over lines, optional parentheses, and blank lines. The 37 false alarms are
Ruby methods whose neighbors all changed (16), functions whose outer function got another name, and code that only got a
new layout.
Three of them are not wrong: a blank line was added inside a PHP help text, which the grammar does not report.

Limits: whole functions of 3 to 80 lines, up to 12 from one file. The sample leaves out tests, examples, documentation, benchmarks,
migrations, generated code, and folders for copied dependencies, such as `vendor`, `third_party`, and the `staging` folder of Kubernetes.
It also leaves out files over 400,000 characters. C++ means `.cpp` and `.h` files. A function that the grammar cannot read, or
whose name occurs twice in one scope, is left out. Citations of a few lines inside a function are harder and are not in this table.

### Hand-written citations

`python tools/drift_benchmark.py` does the same for the line ranges that a handbook really cites.
Whole functions are the easy case: authors also cite parts of functions, or several at once.
This table is from 0.5.0. The trial monorepo is private, so only the last row can be rerun
([`drift.json`](../benchmarks/results/drift.json)). This benchmark uses the checker's own reader to choose
edits, so it is weaker evidence than the table above.

| Citations | Version | Real changes detected | Harmless edits flagged |
|---|---|---:|---:|
| Trial monorepo handbook: 81 citations | 0.4.0 | 213 of 217 | 52 of 420 |
| | 0.5.0 | 226 of 226 | 0 of 420 |
| This repository's handbook: 5 citations | 0.5.0 | 15 of 15 | 0 of 25 |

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
python tools/language_benchmark.py
python tools/history_benchmark.py   # needs the tree-sitter packages that its first lines name
python tools/drift_benchmark.py
python tools/hook_benchmark.py
python tools/query_benchmark.py
python tools/benchmark.py
python tools/model_benchmark.py --questions benchmarks/questions/docanchor.json --reps 3
python tools/model_benchmark.py --report benchmarks/results/model-sonnet.json
```

Use `--repo` and your own question file to benchmark another project with a handbook.
The model benchmark spends real usage; start with `--reps 1`.

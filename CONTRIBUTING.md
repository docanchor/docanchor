# Contributing

Thank you for helping improve Docanchor. By taking part, you agree to follow the
[Code of Conduct](CODE_OF_CONDUCT.md). For questions, use
[Discussions](https://github.com/docanchor/docanchor/discussions) and see [SUPPORT.md](SUPPORT.md).

## Workflow

1. For a non-trivial change, open an issue or discussion first. See [GOVERNANCE.md](GOVERNANCE.md).
2. Fork the repository and create a branch from `main` named `type/short-description`,
   for example `fix/config-precedence`. The `feat/`, `fix/`, and `docs/` prefixes set a PR label.
3. Install the Git hooks (below) and make focused commits.
4. Write commit messages and the PR title as described in
   [Commit and pull request conventions](#commit-and-pull-request-conventions).
5. Open a pull request and complete the template. The `CI passed` and `license/cla` checks, a
   code owner approval, and resolved review threads are required. See
   [Repository rulesets](#repository-rulesets).
6. Pull requests are merged by squash (preferred) or rebase. `main` keeps a linear history.

## Contributor License Agreement

Before a first contribution can be merged, its author signs the
[Individual Contributor License Agreement](CLA.md). It is based on the Apache
Individual CLA. You keep the copyright in your work and grant the maintainer
copyright and patent licenses for it, including the right to sublicense.
The project is released under the [MIT License](LICENSE).

On your first pull request, the CLA Assistant bot posts a comment with a link.
Sign in with GitHub and accept the agreement once. It covers all of your later
pull requests. The bot sets the `license/cla` status on each pull request.
If the status does not update after you sign, use the recheck link in the bot's comment.

## AI-assisted contributions

AI tools are welcome here. An agent-assisted pull request is fine when you direct the work,
review every line, run the tests, and can explain every change.

- **A person owns each change.** A fully agentic pull request, where an agent writes the code, the
  tests, and the description with no human review, is not accepted. We may close it without a detailed review.
- **Agents do not act on their own.** An agent must not open issues or pull requests, post comments,
  or mention maintainers unless the person it works for asked for that action.
  [AGENTS.md](AGENTS.md) gives agents the commands and rules for this repository.
- **Write in your own words.** The description, issues, and replies to reviewers should show your
  understanding of the change. Answer reviewer questions yourself.
- **Say what you used.** Name the AI tools and the parts of the change they helped with in the pull
  request description. The template has a field for this.
- **Test for real.** A test for a bug fix fails without the fix. Take expected values from an
  independent source, such as the specification or a hand-checked case, not from the code under test.
- **Match the project.** Follow the style of the surrounding code. Do not add comments or long
  docstrings that a human author would not write.
- **Submit only what you may license.** Contribute code only if you can license it under the
  [MIT License](LICENSE) and the [CLA](CLA.md). Check that generated code does not copy
  material with an incompatible license.

## Automated review

[CodeRabbit](https://www.coderabbit.ai) reviews every pull request and posts a summary.
Its settings are in [.coderabbit.yaml](.coderabbit.yaml). Its comments are suggestions:
a maintainer decides what is required. Reply in a thread to discuss a comment,
or mention `@coderabbitai` in a comment to ask it something, for example
`@coderabbitai explain this change` or `@coderabbitai review` to review again.

The CodeRabbit GitHub App must be installed on the organization that owns the repository. It can wait for a
request in open-source repositories with fewer than 10 stars. If no summary appears within ten minutes,
comment `@coderabbitai full review`. A review by CodeRabbit does not replace a review by a person.
Resolve its threads when they are addressed, because the ruleset requires resolved threads.

## Commit and pull request conventions

Commits and PR titles use [Conventional Commits 1.0](https://www.conventionalcommits.org/en/v1.0.0/):

```text
type(scope)!: subject

body

footers
```

- **type** (required): `feat`, `fix`, `docs`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`,
  `style`, or `revert`. `feat` and `fix` are user-facing; use `refactor`, `test`, or `chore` for
  changes that are not.
- **scope** (optional): `plugin`, `skill`, `checker`, `docs`, `site`, `ci`, `deps`, or `bench`.
  Leave it out when a change spans several areas.
- **`!`** marks a breaking change. Add a `BREAKING CHANGE:` footer that says how to migrate.
- **subject**: imperative mood ("add", not "added" or "adds"), lowercase first word, no final period.
  The whole first line is 72 characters or fewer.
- **body** (optional): explain what changed and why, not how. Separate it from the subject with a
  blank line and wrap it at 72 characters.
- **footers** (optional), one per line: `Closes #123`, `Refs #45`,
  `BREAKING CHANGE: <description>`, and `Co-authored-by: Name <email>`.

Examples:

```text
fix(checker): reject local links that escape the project root
feat(skill): add a guided tour to the learn workflow
docs: explain how to verify release attestations
ci(deps): bump the actions group with 3 updates
feat(checker)!: exit with code 2 on configuration errors

BREAKING CHANGE: scripts that treated every non-zero exit as "stale" must
check for exit code 1.
```

The `commit-msg` hook checks each commit, and the **PR title** check enforces the same rules on
pull requests. A squash merge turns the PR title into the commit subject on `main`,
so keep the title accurate when the scope of a PR changes.
To start each commit from the template in [.gitmessage](.gitmessage), run:

```text
git config commit.template .gitmessage
```

## Git hooks

The repository uses [pre-commit](https://pre-commit.com/). Hooks check formatting, line endings,
JSON and YAML, GitHub workflows (actionlint and zizmor), Python (ruff), spelling (typos), secrets
(gitleaks), commit messages, portable-skill drift, prompt budgets, and the handbooks. Unit tests run
before each push. Ruff lints only; it does not format. Its settings are in [ruff.toml](ruff.toml).

```text
pipx install pre-commit        # or: uv tool install pre-commit, or: pip install pre-commit
pre-commit install             # installs pre-commit, commit-msg, and pre-push hooks
pre-commit run --all-files     # optional: check the whole tree
```

CI runs the same hooks, so a skipped hook still fails the pull request.
Update hook versions with `pre-commit autoupdate --freeze`. Dependabot also proposes updates.

## Tests

Use Python 3.9+ for tests. The runtime checker uses only the standard library.

```text
python -m unittest discover -s tests -v
python tools/prompt_budget.py
python plugins/docanchor/scripts/docanchor.py check --root examples/order-service --strict
python plugins/docanchor/scripts/docanchor.py check --root . --strict
python tools/package_release.py
```

If Claude Code is available:

```text
claude plugin validate . --strict
claude plugin validate ./plugins/docanchor --strict
```

For diagram and portable installer checks, use Node 22.20+:

```text
npm ci
npm run test:diagrams
npm run test:skills
```

Set `DISABLE_TELEMETRY=1` and `DO_NOT_TRACK=1` for isolated installer tests.
The tests use temporary project and home directories, not your personal agent settings.
Node dependencies are development-only for the plugin. The portable installer's
own CLI separately requires Node.

## Portable skill

The native Claude plugin is the source of truth for shared references, defaults,
the checker, and the six workflows. After changing one of those resources, run:

```text
python tools/sync_portable.py
python tools/sync_portable.py --check
python tools/prompt_budget.py
```

Commit the generated files under `skills/docanchor` with the source changes.
Do not edit generated workflows or bundled resources independently.
Edit the portable router `skills/docanchor/SKILL.md` directly when its routing changes.
The generator reports unexpected generated files instead of deleting them.

## Changes

- Keep command prompts small. Run the budget test after instruction changes.
- Add regression tests for config, path, report, or Git behavior.
- Do not add a custom YAML parser.
- Do not label heuristics as official STE compliance.
- Keep evidence-based claims separate from inference.
- Do not add hooks, MCP servers, nested agents, or automatic commands without a context-cost review.
- Update the relevant reference and user documentation.

## Release

1. Update the plugin, marketplace metadata, development package, and `CITATION.cff` versions together.
   Also update the `rev:` examples in `README.md` and `docs/automation.md`, the supported version in
   `SECURITY.md`, and the date in `CITATION.cff`.
2. Move the `Unreleased` entries in `CHANGELOG.md` under the new version.
3. Pass CI and review the [evaluation plan](docs/context-efficiency.md).
4. Run the package tool. It creates a deterministic, allowlisted ZIP and SHA-256 checksum.
5. Push a `v<version>` tag on a tested commit. The release workflow runs CI, attests the ZIP's
   build provenance, and publishes the release. See [SECURITY.md](SECURITY.md#verify-a-release).

The release archive includes the marketplace, plugin, portable skill, docs, example, tests, and development scripts.
It excludes installed dependencies, temporary tools, and local configuration.

Release tags (`v*`) are protected: they cannot be moved or deleted after publication.
Publish a new patch version instead of replacing a release.

## Repository rulesets

Branch and tag protection is defined as code in [.github/rulesets](.github/rulesets):

- `main.json`: **contributors** change `main` only through a pull request that passes the
  `CI passed` and `license/cla` (CLA Assistant) checks, has one code owner approval, has all review threads resolved, and is merged
  by squash or rebase (linear history). **The maintainer** (repository admin) may push directly
  to `main`, for example for releases and urgent fixes. CI still runs on those pushes.
- `main-integrity.json`: **nobody**, including administrators, can force-push to or delete `main`.
  This ruleset has no bypass.
- `release-tags.json` blocks moving or deleting `v*` tags. Administrators can bypass it for recovery.

Pull requests also run **Conventional PR title**, **Dependency review**, and the labeler.

A maintainer applies a changed definition with the GitHub CLI:

```text
gh api repos/docanchor/docanchor/rulesets --method POST --input .github/rulesets/main.json
gh api repos/docanchor/docanchor/rulesets/<id> --method PUT --input .github/rulesets/main.json
```

Use `POST` for a new ruleset and `PUT` with the existing ID (`gh api repos/docanchor/docanchor/rulesets`) to update one.

## Keep this project's handbook fresh

This repository uses Docanchor on itself. CI and the pre-push hook run
`status --fail-on-stale`, so a change to covered code fails until the affected
pages are reviewed. After you update or confirm those pages, record them:

```text
python plugins/docanchor/scripts/docanchor.py status --root .
python plugins/docanchor/scripts/docanchor.py sync --root . --page ARCH-RUNTIME
```

Sync only pages you checked against the new source. Commit
`docs/architecture/.docanchor-state.json` with the change.

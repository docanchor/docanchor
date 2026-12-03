# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.3.x (latest release) | Yes |
| Earlier releases | No. Upgrade to the latest release. |

## Report a vulnerability

Report privately through [GitHub private vulnerability reporting](https://github.com/docanchor/docanchor/security/advisories/new).
Include the affected version, distribution (plugin, portable skill, or checker), steps to reproduce, and impact.
Do not post exploit details, credentials, or private repository content in a public issue or discussion.

What to expect:

- Acknowledgement within 7 days.
- An initial assessment within 14 days.
- A fix, advisory, and credit (if you want it) for confirmed issues. Coordinated disclosure after a fix is released.

These are goals of a volunteer project, not contractual commitments.

## Scope and design

Docanchor adds instructions and an optional read-only local checker.
It has no telemetry, remote renderer, automatic hook, or permission bypass.
Your coding agent still processes selected content under its normal provider policy.

Review generated documents before publication. Source links and diagrams can disclose internal design.
Do not include credentials, private customer data, or sensitive configuration values.
The sample is fictional.

The checker rejects configured paths and local links that escape the project.
These checks do not turn an agent or the local filesystem into a sandbox.
Keep normal permission prompts and organizational policies in place.

## Repository safeguards

- Secret scanning and push protection are enabled.
- Dependabot security and version updates cover GitHub Actions, npm, and pre-commit hooks.
- Dependency review blocks pull requests that add dependencies with high or critical advisories.
- CodeQL code scanning and OpenSSF Scorecard run on the default branch.
- Workflow actions are pinned to full commit SHAs and use least-privilege permissions.
  Workflows triggered by `pull_request_target` never check out pull request code.
- Release archives have signed build provenance attestations.

## Verify a release

Each release publishes `docanchor-<version>.zip` and `SHA256SUMS.txt`. Check the checksum and the
provenance attestation, which proves the archive was built by this repository's release workflow:

```text
sha256sum --check SHA256SUMS.txt          # macOS: shasum -a 256 --check SHA256SUMS.txt
gh attestation verify docanchor-<version>.zip --repo docanchor/docanchor
```

Releases up to 0.2.0 have checksums but no attestation.

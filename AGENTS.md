# Working on CodeScape

Start with [the handover](docs/SESSION_HANDOVER.md), then [the architecture and decisions](docs/DECISION_LOG.md). Read [PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md) before coding and consult [CONTRIBUTING.md](CONTRIBUTING.md) for branches, validation and fixture changes. Use [README.md](README.md) for setup and [task_tracker.md](docs/task_tracker.md) for acceptance criteria.

1. Run `git status --short --branch` and `git log -5 --oneline`. Inspect relevant staged and unstaged diffs. Preserve unrelated edits and untracked work. A handover snapshot can age.
2. Check current behavior in source, migrations and tests. The context and original plans describe intended contracts, including unfinished features. Surface conflicts before changing a contract. Preserve the reasoning behind earlier decisions and document any agreed replacement.
3. Keep imported code inert on the host. Preserve sandbox limits, redaction, immutable snapshots, confidence labels and explicit human review. Never apply proposed patches to the source automatically. Keep live, generated, reviewed and recorded evidence distinguishable.
4. Use disposable infrastructure for integration tests. Never copy credentials, local environment values, raw user repositories or chat transcripts into documentation. Check provider requirements before sending code externally.
5. Run checks appropriate to the change. Report what ran, what skipped and what remains uncertain. Keep fixture metrics scoped to the measured workload.

## Closing a development session

Update [SESSION_HANDOVER.md](docs/SESSION_HANDOVER.md) after substantive work. Replace stale instructions with the date, baseline, relevant changes, unfinished work, checks and next reproducible step. Update the tracker when acceptance changes, the decision log when a tradeoff changes, and setup or design docs when their contracts change. Link evidence instead of copying long test reports. Review the final diff. Do not mark uncommitted work as available in a fresh clone.

For a read-only takeover, follow [the recovery check](docs/RECOVERY.md) and leave files untouched.

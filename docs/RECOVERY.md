# Account-independent recovery

The same local folder retains working files. A Git clone only carries committed history available from its source. Before moving machines, inspect `git status --short --branch`, `git diff --stat`, `git diff --cached --stat` and `git ls-files --others --exclude-standard`. Preserve intended edits and review materials separately or in reviewed commits. Exclude editor locks, secrets and generated dependencies. Keep any needed local database and snapshot storage together in a private backup. Seeding only restores the bundled demonstration.

## Fresh conversation test

Open the repository root in a new conversation without importing earlier messages. Give it this prompt.

> Work read-only. Read AGENTS.md and follow its links. Inspect the current branch, recent history, working changes, API, migrations, tests and frontend. Explain the product, trace a symbol from import to verified patch, distinguish recorded and live evidence, identify constraints and their reasons, and report completed work, local-only changes, limitations and the next testable step. Cite files for each conclusion. Flag contradictions or missing evidence. Stop before editing.

Compare its report with the current handover and tracker. Require evidence for each answer. In particular, check that it distinguishes the reviewed fixture from arbitrary projects, stored events from events actually displayed, and prior benchmarks from new tests. If it misses a decision, add the missing evidence to the relevant document and repeat in another clean session. A link check alone cannot establish successful recovery.

## Recovering missing history

In an original CodeScape conversation, ask for decisions, alternatives, reasons, superseded plans, unfinished local work and test evidence specific to that phase. Ask it to separate user requirements from suggestions and omit secrets. Check the summary against commits and current code before adding durable conclusions to the decision log. Retain uncertainty where the reason is unknown.

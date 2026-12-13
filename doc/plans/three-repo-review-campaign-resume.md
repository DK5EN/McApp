# Three-Repo Review Campaign — Resume Point

Read this first after a compaction or in a new session. Keep it to one screen.

- **Verdict:** `doc/plans/2026-12-13_2030-three-repo-review-verdict.md` (96 findings, ids P-, D-, C-, W-, T-).
- **Plan:** `doc/plans/2026-12-13_2100-three-repo-review-impl-plan.md` (waves, file ownership, gates).
- **Skills:** `/orchestrate-waves` for dispatch, `/fable-review` §4 for the advisor gate.

## State

- **Campaign status:** not started. The plan waits for the operator's approval and the answers to
  Q1 to Q13 (plan section 2; every question has a default).
- **Next step:** wave 0 (plan section 6).
- **Reviewed commits:** MCProxy `b90d324`, mc-chat `ac87aa0`, webapp `a3b20b2`, all `development`.
- **Documents:** the health-log section §75, the verdict, the plan and this file are committed on
  `development` (2026-12-13). No source file was changed by the review.

## Decisions taken

None yet.

## Wave-start snapshots

Filled per wave: `git rev-parse HEAD` and `git status --short` of all three repos.

## Open items and follow-ups

None yet.

## Local launchers

Filled by wave 0: the MCProxy web-app launcher (real `_create_app()` with a stub router, loopback) and
the command that starts mc-chat (or the fallback) for browser checks. Never `uv run mcapp`.

## Plan critic

Done 2026-12-13 (fresh Opus agent). The changes it caused are listed in plan section 10.

# App Link campaign: resume point

Plan: `doc/plans/2026-12-11_1500-applink-transport-plan.md` (sections 3, 6, 7 are binding).

## State

- W0 done: shared types in `ble_types.py`, reasoned disconnect callback, wire limits moved out of `ble_session.py`, HMAC vectors, `websockets` dependency (both locks).
- Next: W1 (pure moves out of pinned files), three implementers in parallel.

## Standing instructions

- Orchestrator commits per wave on `development` (both repos separately); no push, release or deploy until W7.
- W7: `/dev-release`, then switch mcapp.local to App Link against DK5EN-98.

## Open

- none

# App Link campaign: resume point

Plan: `doc/plans/2026-12-11_1500-applink-transport-plan.md` (sections 3, 6, 7 are binding).

## State

- W0 done: shared types in `ble_types.py`, reasoned disconnect callback, wire limits moved out of `ble_session.py`, HMAC vectors, `websockets` dependency (both locks).
- W1 done: 45b45dd (MCProxy), 9a6d671 (webapp); pure moves, gate PASS, no advisor (mechanical).
- W2 done: applink_proto, fake node, discovery + suites; advisor REWORK (fake node err-before-close, ASCII password, bounds) fixed with fail-before tests; oracle check (firmware applink_client.py vs fake node) passed.
- Next: W3b ApplinkAdapter (W3a folded into W0).

## Standing instructions

- Orchestrator commits per wave on `development` (both repos separately); no push, release or deploy until W7.
- W7: `/dev-release`, then switch mcapp.local to App Link against DK5EN-98.

## Open

- none

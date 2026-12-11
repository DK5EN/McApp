# App Link campaign: resume point

Plan: `doc/plans/2026-12-11_1500-applink-transport-plan.md` (sections 3, 6, 7 are binding).

## State

- W0 done: shared types in `ble_types.py`, reasoned disconnect callback, wire limits moved out of `ble_session.py`, HMAC vectors, `websockets` dependency (both locks).
- W1 done: 45b45dd (MCProxy), 9a6d671 (webapp); pure moves, gate PASS, no advisor (mechanical).
- W2 done: applink_proto, fake node, discovery + suites; advisor REWORK (fake node err-before-close, ASCII password, bounds) fixed with fail-before tests; oracle check (firmware applink_client.py vs fake node) passed.
- W3 + W4b written (adapter, routes) + orchestrator move main.py -> register_json.py (main.py 2011 -> 1847, baseline to lower in the W3 commit). Advisor REWORK on the adapter (disconnect during login, InvalidMessage = lost, DISCONNECTING guard, cancel safety, no_password signal, mid-session close tests): fresh high implementer running.
- Next: W4a (main.py wiring). Brief must cover (advisor notes): map `error_name` in `_error_code_for_result` (auth_failed, applink_off, locked_out, refused, no_password, protocol); `_retry_connect`/startup read `adapter.last_disconnect.stop` / `retry_after_s` (no retry into the 4401 lockout); detach the old backend's `_disconnect_callback` on a swap; schedule (not await) the connect from `on_credentials_set`; persist `stopped_reason` (taken_over) so restart does not reconnect; state file 0600 + merge-on-save + keep on disconnect + `ip` address kind; end-to-end check of a >244-char `D{` register frame through `_decode_register_frame` over App Link.

## Standing instructions

- Orchestrator commits per wave on `development` (both repos separately); no push, release or deploy until W7.
- W7: `/dev-release`, then switch mcapp.local to App Link against DK5EN-98.

## Open

- none

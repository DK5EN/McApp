# App Link campaign: resume point

Plan: `doc/plans/2026-12-11_1500-applink-transport-plan.md` (sections 3, 6, 7 are binding).

## State

- W0 done: shared types in `ble_types.py`, reasoned disconnect callback, wire limits moved out of `ble_session.py`, HMAC vectors, `websockets` dependency (both locks).
- W1 done: 45b45dd (MCProxy), 9a6d671 (webapp); pure moves, gate PASS, no advisor (mechanical).
- W2 done: applink_proto, fake node, discovery + suites; advisor REWORK (fake node err-before-close, ASCII password, bounds) fixed with fail-before tests; oracle check (firmware applink_client.py vs fake node) passed.
- W3 + W4b done: c5c0037 (ApplinkAdapter 61/61, routes 28/28, register_json move; two advisor passes, last APPROVED; open note: disconnect() after a failed connect overwrites a stop reason in last_disconnect with user/stop, and a disconnect during TCP open waits up to 5 s).
- W4a + W5a + W5b returned 2026-12-11. Gate edits done (suites registered, ApplinkService wired with hook before `ble_client.start()`, routers moved to `sse_routes/registry.py`, shared `check_lan_request`, transport fields in `start()`/`refresh_status()`, `_adapter_late` for split ble_service routers, baselines lowered). Lint/format/mypy green, ble_service 515/515, 4401 mutation red 49/52 then green 52/52. Open: advisor verdict, full gate, commit.
- Brief notes for this wave: W4a (ble_service main.py wiring) + W5a (mcapp status plumbing, meshmap identity, BLE_MODE) + W5b (mcapp password/SecretBox, connect payload, guard, redaction) in parallel; files disjoint, API frozen in plan section 7. W4a Brief must cover (advisor notes): map `error_name` in `_error_code_for_result` (auth_failed, applink_off, locked_out, refused, no_password, protocol); `_retry_connect`/startup read `adapter.last_disconnect.stop` / `retry_after_s` (no retry into the 4401 lockout); detach the old backend's `_disconnect_callback` on a swap; schedule (not await) the connect from `on_credentials_set`; persist `stopped_reason` (taken_over) so restart does not reconnect; state file 0600 + merge-on-save + keep on disconnect + `ip` address kind; end-to-end check of a >244-char `D{` register frame through `_decode_register_frame` over App Link.

## Standing instructions

- Orchestrator commits per wave on `development` (both repos separately); no push, release or deploy until W7.
- W7: `/dev-release`, then switch mcapp.local to App Link against DK5EN-98.

## Open

- Document in W7 (ADR-0023): a user disconnect or cancel after a takeover drops the persisted `stopped_reason` with the device (nothing auto-connects; the "taken over" note is simply gone after a restart).
- W3 notes still open: `disconnect()` after a failed connect overwrites a stop reason in `last_disconnect` with user/stop; a disconnect during TCP open waits up to 5 s.
- Not checked by the W4/W5 advisor: `internet_feed_identity` reads runtime.json on every identity build; `/health` (localhost, unauthenticated) now carries `peer`.

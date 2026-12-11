# App Link campaign: resume point

Plan: `doc/plans/2026-12-11_1500-applink-transport-plan.md` (sections 3, 6, 7 are binding).

## State

- W0 done: shared types in `ble_types.py`, reasoned disconnect callback, wire limits moved out of `ble_session.py`, HMAC vectors, `websockets` dependency (both locks).
- W1 done: 45b45dd (MCProxy), 9a6d671 (webapp); pure moves, gate PASS, no advisor (mechanical).
- W2 done: applink_proto, fake node, discovery + suites; advisor REWORK (fake node err-before-close, ASCII password, bounds) fixed with fail-before tests; oracle check (firmware applink_client.py vs fake node) passed.
- W3 + W4b done: c5c0037 (ApplinkAdapter 61/61, routes 28/28, register_json move; two advisor passes, last APPROVED; open note: disconnect() after a failed connect overwrites a stop reason in last_disconnect with user/stop, and a disconnect during TCP open waits up to 5 s).
- W4a + W5a + W5b done: 1e66505. Advisor REWORK (stub client AttributeError on password PUT, push-before-connect started its own login, retry loop ignored a foreign stop, getter via protocol registry, route table blind to /api/applink) fixed with fail-before tests; full gate PASS. mcapp-side Wave B tests now in `scripts/ble_mcapp_wave_b_tests.py`.
- W6 in progress (webapp, uncommitted): W6a + W6b returned; advisor REWORK + Chrome run findings dispatched to a fresh high implementer. McApp fixes from the Chrome run (uncommitted, tests red/green): `proxy=None` on the App Link connect (websockets used HTTP(S)_PROXY from the env), stale stop cleared on connect ok (`ble_client_applink.py`), `mode` in the disconnected snapshot (`sse_ble_status.py`).
  - Local stack for the Chrome check: `/tmp/applink-stack` (launcher `run_mcapp.py` redirects the config path, `fake_node.py` forwards <lan-ip>:8002 to the loopback fake node and does a 4409 takeover on SIGUSR1 to its python process, `vite.local.mjs` proxies /api and /events on :5199; config needs `node_admin.allowed_origins` for http://localhost:5199; webapp proxy setting `localhost:5199`).
  - Still to check in Chrome after rework: correct password connects and the dialog/chip follow; takeover message + Reconnect; 390 px layout.

## Standing instructions

- Orchestrator commits per wave on `development` (both repos separately); no push, release or deploy until W7.
- W7: `/dev-release`, then switch mcapp.local to App Link against DK5EN-98.

## Open

- W6 follow-ups (advisor, deferred): hide the App Link tab until a status frame with the transport keys arrived (old McApp); the BLE connect race still shows the raw "BLE connect request exceeded 45000ms" (predates the wave); the dev-server setup needs the proxy setting `localhost:<port>` because an empty `wsProxyIP` is filled with the hostname without its port (`userSettings.ts:203`).
- Document in W7 (ADR-0023): a user disconnect or cancel after a takeover drops the persisted `stopped_reason` with the device (nothing auto-connects; the "taken over" note is simply gone after a restart).
- W3 notes still open: `disconnect()` after a failed connect overwrites a stop reason in `last_disconnect` with user/stop; a disconnect during TCP open waits up to 5 s.
- Not checked by the W4/W5 advisor: `internet_feed_identity` reads runtime.json on every identity build; `/health` (localhost, unauthenticated) now carries `peer`.

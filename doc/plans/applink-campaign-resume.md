# App Link campaign: resume point

Plan: `doc/plans/2026-12-11_1500-applink-transport-plan.md` (sections 3, 6, 7 are binding).

## State

- W0 done: shared types in `ble_types.py`, reasoned disconnect callback, wire limits moved out of `ble_session.py`, HMAC vectors, `websockets` dependency (both locks).
- W1 done: 45b45dd (MCProxy), 9a6d671 (webapp); pure moves, gate PASS, no advisor (mechanical).
- W2 done: applink_proto, fake node, discovery + suites; advisor REWORK (fake node err-before-close, ASCII password, bounds) fixed with fail-before tests; oracle check (firmware applink_client.py vs fake node) passed.
- W3 + W4b done: c5c0037 (ApplinkAdapter 61/61, routes 28/28, register_json move; two advisor passes, last APPROVED; open note: disconnect() after a failed connect overwrites a stop reason in last_disconnect with user/stop, and a disconnect during TCP open waits up to 5 s).
- W4a + W5a + W5b done: 1e66505. Advisor REWORK (stub client AttributeError on password PUT, push-before-connect started its own login, retry loop ignored a foreign stop, getter via protocol registry, route table blind to /api/applink) fixed with fail-before tests; full gate PASS. mcapp-side Wave B tests now in `scripts/ble_mcapp_wave_b_tests.py`.
- NEXT: W6 webapp (two implementers, disjoint). Scout map (webapp 9a6d671):
  - W6a store/logic: `src/stores/bleStatusReducer.ts` (112, reduceBleStatus; add the five status keys, a stop with `stop_reason` never reads as reconnecting), `src/stores/bleStore.ts` (pinned 668, may not grow: put new state in a new module), `src/composables/useBtConnectionState.ts` (pinned 810; connectBT at :340 posts `{device_address, pin?}` to `/api/ble/ensure_connected`; add `transport: "applink"` path in a new composable, not here), `src/composables/btConnectErrors.ts` (new codes auth_failed, applink_off, taken_over, locked_out, refused, no_password, protocol, applink_active), `src/services/stallRedaction.ts` (BODY_DROP_PATH_PREFIXES += `/api/applink/password`, `/api/ble/ensure_connected`), `src/composables/btConnectionMachine.ts` (taken-over state instead of the endless reconnect spinner).
  - W6b UI: new `src/components/bluetooth/BtApplinkPanel.vue` (IP or discovered node via GET `/api/applink/discover`, password field PUT `/api/applink/password`, connect), tab in `BtConnectionModal.vue` (478, tab pattern `src/components/base/RangeTabs.vue`), label in `src/components/layout/TheStatus.vue` (bleLabel :54; show transport), RAK ext-UDP warning, hide BLE scan when mode is disabled. Scoped CSS, @lucide/vue icons, English strings, `useProxyAPI()` for calls.
  - mcapp API to code against: `src/mcapp/sse_routes/applink.py` (routes + payloads), `src/mcapp/ble_client.py` `BLEStatus.transport_fields()`.
  - Acceptance on the real surface (gate): browser at 390 px and desktop, fresh cache, modal shows both tabs; status label switches; stall body for the password PUT is withheld.

## Standing instructions

- Orchestrator commits per wave on `development` (both repos separately); no push, release or deploy until W7.
- W7: `/dev-release`, then switch mcapp.local to App Link against DK5EN-98.

## Open

- Document in W7 (ADR-0023): a user disconnect or cancel after a takeover drops the persisted `stopped_reason` with the device (nothing auto-connects; the "taken over" note is simply gone after a restart).
- W3 notes still open: `disconnect()` after a failed connect overwrites a stop reason in `last_disconnect` with user/stop; a disconnect during TCP open waits up to 5 s.
- Not checked by the W4/W5 advisor: `internet_feed_identity` reads runtime.json on every identity build; `/health` (localhost, unauthenticated) now carries `peer`.

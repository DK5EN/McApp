# App Link campaign end review: verdict and fix waves

Review of MCProxy e31bc04^..edbda66 and webapp 9a6d671^..ead049b (2026-12-11). 8 finders, 7 Opus
verifiers. Raw finder/verifier notes: `/tmp/applink-review/` (scratch, may be gone).

## Wave status

- R1 done (2026-12-11): F1-F19 fixed + F20 test gaps; advisor pass 1 REWORK (F3 regressed BLE persist, F17 scan dead) fixed by fresh high implementers; pass 2 APPROVED with one should-fix (reconnect ladder dialed the old BLE MAC after a post-init drop) fixed by the orchestrator with a fail-before test; full gate PASS both repos.

## Confirmed findings

| ID  | Sev  | Where                                               | Finding                                                                                                                                                                                                                      | Wave |
| --- | ---- | --------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---- |
| F1  | high | `ble_adapter_applink.py:122`, ble_service main.py   | ble_service never enforces private IPv4: legacy `connect BLE` via mcapp `/api/send` -> `/api/ble/connect` dials 127.0.0.1 / public IPs and sends the HMAC login (offline guessing oracle). Ran.                              | a+b  |
| F2  | med  | `transport_manager.py:119` `switch()`               | Two concurrent App Link connects both switch; orphan backend persists `taken_over` while the link is up. Switch also runs before the busy check (C4: App Link during BLE connect/scan waits, BLE reports pin_required). Ran. | b    |
| F3  | med  | ble_service ensure route                            | Failed App Link attempt persists `stopped_reason` but not `transport`; after restart BLE starts with that stop and never auto-connects. Ran.                                                                                 | b    |
| F4  | med  | ensure route PIN save / `transport_manager.py:78`   | New PIN not copied to manager `hello_bytes`/`pairing_passkey`; BLE->AppLink->BLE sends the open hello. Three mutations survive the suite. Ran.                                                                               | b    |
| F5  | med  | `ble_adapter_applink.py:244`                        | ESP32 HTTP 503 (both slots busy) becomes a persisted permanent `protocol` stop. Ran with firmware bytes. Fake node has no 503.                                                                                               | a    |
| F6  | med  | `src/mcapp/ble_setup.py`                            | BLE_MODE disabled: one 2 s probe at boot, stub forever if mcapp-ble is not yet listening (update runner restarts mcapp first). App Link 503 until mcapp restart. Ran.                                                        | c    |
| F7  | med  | webapp `useApplinkConnect.ts`, `BtApplinkPanel.vue` | Shared `busy` cleared by Search/Save during a connect re-enables Connect; older failure overwrites newer success. Spec mocks busy constant, guard untested. Ran.                                                             | d    |
| F8  | low  | ble_service main.py ~1471-1501, 832-842             | Early drop after App Link hello reported as `pin_required`; a `lost` in the 5 s window skips the reconnect ladder.                                                                                                           | b    |
| F9  | low  | ble_service `retry_floor_s`, `switch()`             | 4429 floor (60 s) never reset; `switch` never calls `old.reset_bus()` (leak when the old adapter is already disconnected but holds a bus).                                                                                   | b    |
| F10 | low  | `ble_adapter_applink.py:271-291`                    | Unknown `t` during login aborts with persisted `protocol` stop; contract section 3 says ignore. Latent.                                                                                                                      | a    |
| F11 | low  | mcapp `main.py:2877`                                | `ble_expected` ignores App Link on a disabled-BLE box -> feed identity pi then ble.                                                                                                                                          | c    |
| F12 | low  | `src/mcapp/internet_feed_identity.py:34`            | Q4 MAC matched on base callsign; plan says same callsign.                                                                                                                                                                    | c    |
| F13 | low  | `src/mcapp/ble_client_applink.py`                   | Old `stop_reason`/transport published with the next connect's Connecting/failure frames (webapp shows "taken over" during the attempt).                                                                                      | c    |
| F14 | low  | `src/mcapp/applink_service.py`                      | Credential push single-shot; unattended box with no browser stays awaiting_credentials after one failed push.                                                                                                                | c    |
| F15 | low  | webapp                                              | App Link Disconnect calls `disconnectBT()` and wipes saved BLE MAC/node.                                                                                                                                                     | d    |
| F16 | low  | webapp panel                                        | Connect ignores typed unsaved password (answers no_password).                                                                                                                                                                | d    |
| F17 | low  | webapp                                              | HTTP 400/403/502/503 collapse to "Connect request failed (HTTP n)"; server detail dropped. Scan 409 `applink_active` ends as a false "backend is reconnecting" text.                                                         | d    |
| F18 | low  | webapp `applinkValidation.ts`                       | Accepts leading-zero octets (server 400); password length checked before trailing-space strip.                                                                                                                               | d    |
| F19 | low  | webapp discovery list                               | mDNS `al` (`off`/`nopw`/`down`) ignored; such nodes look connectable.                                                                                                                                                        | d    |
| F20 | low  | tests                                               | bleTransport connect-ok stale stop guard untested; wave_b `all()` on empty list; 300-byte write not tested as accepted; vector loops not asserted non-empty; "15 chars" label.                                               | a-d  |

## Deferred (follow-up, recorded in backlog at W7 docs step)

- Plan promise "re-resolve a stored IP by callsign once" (`resolve_call` has no caller).
- Close-code/stop-reason parity constant + vectors between ble_service and webapp (sides match today).
- mcapp-side guard on the legacy `connect BLE` command (after F1, residual risk is dialing a private LAN host).
- Firmware drops the socket after a best-effort close frame: a lost 4409 frame reads as 1006, McApp reconnects and takes the session back. Document in ADR-0023.
- Update runner restarts mcapp before mcapp-ble (F6 is fixed in mcapp instead).
- After a failed no-stop BLE attempt on an App Link box the live transport is BLE while the state file still says applink until restart (accepted by advisor; `/api/ble/status` may show the old address next to the new transport).
- A scan refused with `applink_active` still passes `_request`'s default 409 retries (~3 s delay).

## Refuted (do not re-investigate)

- `old.disconnect()` raising during switch: all three real `disconnect()` catch internally.
- Fake node lacks lockout -> hidden risk: `transport_manager_tests.py:307-329` pins one login after 4401.
- `locked_out` after hello: firmware sends 4429 only during login (`applink_conn.cpp:270-276`).
- Write guard `>` vs `>=`: firmware `APPLINK_MAX_IN 300`, closes only above 300; `>` is right.
- `normalize_password` copies differ: identical on 200k inputs.
- Raw "API error (409)" shown to the operator: mcapp retries and the webapp shows another text (see F17).

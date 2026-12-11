# ADR-0023: App Link as a second node transport

| Field         | Value                                                                                         |
| ------------- | --------------------------------------------------------------------------------------------- |
| Status        | Accepted (operator decisions Q1-Q5, 2026-12-11)                                               |
| Date          | 2026-12-11                                                                                    |
| Deciders      | Martin Werner                                                                                 |
| Affects       | `ble_service/` (transport manager, App Link adapter, routes), mcapp BLE client, webapp dialog |
| Supersedes    | -                                                                                             |
| Superseded by | -                                                                                             |

## Context

McApp reached its node only over BLE. MeshCom firmware since v4.40a.11.22 offers App Link: a
WebSocket on the LAN (`ws://<ip>:8002/applink`) that carries the BLE phone frames byte for byte,
with an HMAC login (contract `MeshCom-Firmware-DEV-Main/docs/applink-api-contract.md` v1.1). A box
without a Bluetooth adapter, or with a node out of BLE range, could not use McApp. Plan:
`../plans/2026-12-11_1500-applink-transport-plan.md`; end review:
`../plans/applink-review-verdict.md`.

## Decision

- **App Link is a second backend behind the existing `BleBackend` seam**, not a parallel stack.
  ble_service's `TransportManager` owns the active backend and swaps it on a connect with the other
  transport; frames from either transport keep `src_type: "ble_remote"`. Register decode, router,
  SSE and the webapp chat are unchanged. The operator picks the transport in the connect dialog (no
  config switch).
- **Close codes decide retries** (contract section 7): 1001/1006/1009/4408 reconnect; 4401 wrong
  password and 4403 App Link off stop at once with zero retries (a retried wrong password feeds the
  node's per-IP lockout); 4409 taken over stops and is **persisted** so a restart does not take the
  session back (Q2); 4429 waits 60 s; HTTP 503 (ESP32, both client slots busy) is `node_busy`,
  retried after 10 s; connection refused means no App Link on that node.
- **The password lives in mcapp** (Q1), SecretBox-encrypted in `applink_credentials` (migration 47,
  associated data `applink.password`), and is pushed to ble_service, which holds it in RAM only.
  After a ble_service restart its status says `awaiting_credentials` and mcapp pushes again.
- **Only private or link-local IPv4 literals, port 8002.** ble_service enforces it on every dial
  (`ApplinkAdapter.normalize_address`) and in its connect routes; mcapp's App Link routes are
  LAN-only (Host/Origin guard, as Node Admin).
- **The state file** (`/var/lib/mcapp/ble_state.json`, 0600, merged on save) records the transport,
  the address and a `stopped_reason`. Transport and address are written only on a successful connect
  or together with a node stop; a failed attempt without a stop leaves the previous transport, so a
  BLE box returns to BLE after a restart.
- **`BLE_MODE: disabled` builds the remote client too**; only BLE scanning is hidden. App Link stays
  usable on a box without a Bluetooth adapter.
- **Meshmap identity** (Q4): over App Link the box keeps the last BLE MAC seen for the same full
  callsign, else `CALL|BLE|` without a MAC.
- **Resume is deferred to phase 2.** McApp is always on; replayed frames could fall outside the
  60 min dedup window and be stored or pushed again, and a replayed `{CET}` would count as a fresh
  beacon. Phase 2 needs an age filter on the RX timestamp first.

## Consequences

- **BLE fight-back stays (Q3).** A box on BLE whose reconnect ladder runs takes the node back from
  a phone on App Link. Accepted for v1; the operator disconnects McApp first.
- **A user disconnect after a takeover drops the persisted `stopped_reason`** with the device:
  nothing auto-connects, and the "taken over" note is gone after a restart.
- **A lost close frame looks like a link loss.** The firmware drops the socket right after a
  best-effort close frame; if the 4409 frame is lost McApp sees 1006, reconnects and takes the
  session back.
- **RAK4631 + W5100S:** App Link turns ext-UDP off on the node, so McApp loses the ext-UDP `pos`
  frames with RSSI/SNR, the UDP fallback and pong forwarding on official firmware. The GUI says so
  before connecting.
- **No HTTP proxy on the dial.** `websockets` honours `HTTP(S)_PROXY` from the environment by
  default; the adapter passes `proxy=None` because a LAN node is reached directly.
- Deferred items (re-resolve a stored IP by callsign, close-code parity vectors, a mcapp-side guard
  on the legacy `connect BLE` command) are in `../backlog.md` B28.

## Alternatives considered

- A second service for App Link: rejected, it would duplicate the register path, `set_time`, node
  TZ and the post-connect setup that `BleSessionBase` already shares.
- Password in `config.json`: rejected, GUI only and encrypted at rest like QRZ and Node Admin.
- Keep fighting for the node after a takeover: rejected, it would flip the node between phone and
  McApp; the operator reconnects explicitly.

## Evidence

- `../plans/2026-12-11_1500-applink-transport-plan.md` (facts, design, decisions)
- `../plans/applink-review-verdict.md` (end review, refuted claims)
- Firmware oracle `MeshCom-Firmware-DEV-Main/tools/bench/applink_client.py`; HMAC vectors
  `ble_service/src/applink_vectors.json`

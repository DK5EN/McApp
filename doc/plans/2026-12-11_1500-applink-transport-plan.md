# App Link as a second node transport (BLE or App Link)

**Status:** approved 2026-12-11 (operator decisions in section 6). Campaign state: `doc/plans/applink-campaign-resume.md`.
**Goal:** McApp connects to its node either over BLE (as today) or over App Link (WebSocket on the LAN,
firmware contract `MeshCom-Firmware-DEV-Main/docs/applink-api-contract.md` v1.1). The operator picks the
transport in the web GUI; no config-file switch.

## 1. Facts the design rests on

- App Link carries the BLE phone frames byte for byte (app->node = BLE write, node->app = BLE notify incl.
  the two trailing zero bytes). Register decode, `set_time`/node TZ, `ble_protocol.py`, router, SSE and the
  webapp chat stay unchanged.
- ble_service has the seam: `BleBackend` Protocol (`ble_service/src/ble_types.py:180-227`), factory
  `create_backend()` (`ble_backend.py:10-27`), BlueZ and bleak backends on the transport-neutral
  `BleSessionBase` (`ble_session.py:80`, hooks `_gatt_ready`, `_gatt_write`, `_drop_transport_handles`).
- What does NOT fit today (critic findings, verified):
  - backend fixed at start by env `BLE_BACKEND` (`main.py:1321`), built before the state file is read;
  - disconnect callback carries no reason (`ble_session.py:117`, `main.py:1035`); `connect()` returns a
    bool; the reconnect loop and `_startup_auto_connect` (`main.py:1282`) retry anything, so a 4409
    takeover or a 4401 wrong password would be fought or retried into the node lockout;
  - state file rewritten whole with 4 keys, deleted on disconnect, default umask, IP classed as `mac`
    (`main.py:717-805`);
  - `BLE_MODE: "disabled"` in config.json means no `BLEClientRemote` at all (`src/mcapp/main.py:3032`):
    a box without a Bluetooth adapter, the typical App Link box, could not use it;
  - meshmap identity `CALL|BLE|<MAC>` (`internet_feed.py:116-126`) loses the MAC on App Link;
  - avahi-daemon runs on the boxes but `avahi-browse` (avahi-utils) is not installed.
- Frames from either transport keep `src_type: "ble_remote"` (about a dozen branches key on it). The
  transport is a status attribute, not a frame attribute.
- Firmware: App Link since v4.40a.11.22, v1.1 (caps, `bye` reasons, per-IP lockout, resume) since
  v4.40a.12.05, upstream via PR #1386; mDNS `_meshcom._tcp` with TXT `al` in every state since
  v4.41a.12.10. ESP32 boards and RAK4631+W5100S (RAK: no mDNS, App Link excludes ext-UDP).
- Oracle (port, never import): `MeshCom-Firmware-DEV-Main/tools/bench/applink_client.py`. HMAC vectors
  inline in `test/test_applink_auth/test_applink_auth.cpp:20-27`.
- Every hot file is pinned by the size ratchet: ble_service `main.py` 2249, `ble_session.py` 726; mcapp
  `main.py` 3730, `ble_client_remote.py` 1380, `sse_handler.py` 2039; webapp `bleStore.ts` 715,
  `useBtConnectionState.ts` 825, `stallReporter.ts` 616. Hence a pure-move wave first.

## 2. Design

```
webapp  [Bluetooth | App Link]
   |  POST /api/ble/ensure_connected {transport, address | host}
mcapp  BLEClientRemote (always built)  -- HTTP/SSE :8081 -->  ble_service
   password: SecretBox, pushed to ble_service       TransportManager (new)
                                                      |-- BLEAdapter / BleakAdapter
                                                      |-- ApplinkAdapter -> ws://<ip>:8002/applink
```

- **ApplinkAdapter** (`ble_service/src/ble_adapter_applink.py`): WebSocket via the `websockets` package,
  imported lazily (BLE-only boxes pay nothing); login HMAC, reader task, heartbeat answer, 45 s silence
  watchdog, one binary message per write; post-connect setup copied from the BLE adapters (keepalive, DST
  loop, A0 gap reset, device name from `chal.call`); `pair`/`unpair` not applicable.
- **Disconnect reasons**: the base callback gains a reason. Policy from contract section 7:
  1001/1006/1009/4408 reconnect (RAK: first retry after 45 s); 4401 stop at once, "wrong password",
  zero retries; 4403 stop, "App Link off / no password on the node"; 4409 stop, "taken over by phone
  (BLE / LAN ip)", **persisted** so a ble_service restart or reboot does not take the session back;
  4429 wait 60 s; connection refused = "node has no App Link or it is off".
- **TransportManager** (new): owns the active backend, swaps on a connect with another transport, chooses
  the backend at startup from the state file. The state file gains `transport`, `host`, `stopped_reason`;
  merge-on-save, kept on disconnect, written 0600; IP addresses get their own address kind.
- **Password**: stored by mcapp with SecretBox (as QRZ and Node Admin), never in ble_service's file.
  ble_service holds it in RAM; after a ble_service restart its status says `awaiting_credentials` and
  mcapp pushes it. Normalised like the node (trailing spaces stripped, max 14 chars). Reuses nothing from
  `node_console.password` in config.json (GUI only).
- **Guard**: the connect route refuses a foreign Host/Origin (like Node Admin), accepts only private or
  link-local IPv4 hosts, port fixed at 8002, never retries after 4401.
- **Redaction**: body of `/api/ble/ensure_connected` withheld from `stall_events` server-side and in the
  webapp's `stallReporter.ts`; `redact()` masks `*password*`; no log line carries it; status payloads
  never contain it.
- **Discovery**: separate route (works while BLE is active), browsing `_meshcom._tcp` through
  avahi-daemon's D-Bus API with the `dbus-next` ble_service already depends on: no new package, no
  converge step, no firewall change. macOS dev host: manual IP. The GUI always offers manual IP (RAK).
  A failed connect to a stored IP re-resolves by callsign once (ESP32 IPs change on new DHCP leases).
- **Status**: `ble:status` gains additive `transport`, `peer`, `stop_reason`; the SSE connect burst carries
  them; a takeover shows "taken over", not an endless reconnect spinner (`bleStore.ts:458`).
- **BLE_MODE**: mcapp builds `BLEClientRemote` whenever ble_service is reachable; `disabled` only hides
  BLE scanning, App Link stays available.
- **Meshmap identity**: keep the last BLE MAC seen for the same callsign; without one the key is
  `CALL|BLE|` (as macOS hosts already send). See Q4.
- **Resume: deferred to phase 2.** McApp is always on; replays could exceed the 60 min dedup window
  (`storage/constants.py:30`) and re-store or re-push old frames, and replayed `{CET}` would count as a
  fresh beacon. Phase 2 needs an age filter on the RX timestamp first.
- **RAK4631 + W5100S**: App Link turns ext-UDP off. McApp then loses the ext-UDP `pos` frames with
  RSSI/SNR, the UDP fallback and pong forwarding on official firmware. The GUI says so before connecting.

## 3. Waves and file ownership

Orchestrator-owned hotspots: `ble_service/pyproject.toml`, both `uv.lock` files, `ble_backend.py`
factory line, router includes in ble_service `main.py` and mcapp, `scripts/run_startup_tests.py`, both
size baselines (never raised).

| Wave | Agent(s)     | Exclusive files                                                                                                                      | Notes                             |
| ---- | ------------ | ------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------- |
| W0   | orchestrator | `ble_service/src/applink_vectors.json`, API section frozen, `websockets` dep                                                         | decisions Q1-Q5 in                |
| W1a  | implementer  | ble_service `main.py` -> new `ble_state.py` (state file) + `ble_models.py` (request/response models)                                 | pure move, no behaviour change    |
| W1b  | implementer  | mcapp `ble_client_remote.py` -> new `ble_client_status.py`; `sse_handler.py` BLE burst -> helper                                     | pure move                         |
| W1c  | implementer  | webapp `bleStore.ts`, `useBtConnectionState.ts`, `stallReporter.ts` -> extracted helpers                                             | pure move                         |
| W2a  | implementer  | `ble_service/src/applink_proto.py` + tests (HMAC, password normalise, control JSON, close-code policy)                               | parallel                          |
| W2b  | implementer  | `scripts/applink_fake_node.py` + self-test (loopback node: login, hb, every close code, config burst)                                | parallel                          |
| W2c  | implementer  | `ble_service/src/applink_discovery.py` + tests (avahi D-Bus browse, TXT parse)                                                       | parallel                          |
| W3a  | implementer  | `ble_types.py`, `ble_session.py`: reasoned disconnect callback, address kind `ip`, backend name                                      | parallel, signature frozen in W0  |
| W3b  | implementer  | `ble_adapter_applink.py` + tests against the fake node                                                                               | parallel                          |
| W4a  | implementer  | new `transport_manager.py` + tests; `ble_state.py`; ble_service `main.py` wiring (reasons, stop, startup choice)                     |                                   |
| W4b  | implementer  | new `ble_service/src/applink_routes.py` + tests (discover, guard, credential push)                                                   | parallel                          |
| W5a  | implementer  | mcapp status plumbing: `ble_client.py`, `ble_client_status.py`, `sse_handler` helper, `internet_feed.py` identity, BLE_MODE handling | parallel                          |
| W5b  | implementer  | mcapp connect payload, SecretBox password, `schemas.py`, `sse_routes/deploy.py`, `stall_middleware.py`                               | parallel                          |
| W6a  | implementer  | webapp store, state machine, new error codes, stallReporter body drop                                                                |                                   |
| W6b  | implementer  | webapp `BtApplinkPanel.vue` (new), tab in `BtConnectionModal.vue`, label in `TheStatus.vue`, RAK warning                             | parallel, W6a signatures in brief |
| W7   | orchestrator | bench on a real node, Pi RSS measurement, ADR-0023, configuration.md, CLAUDE.md section, backlog (phase 2 resume)                    | then `fable-review` lens fan-out  |

W1 is mechanical (no advisor, gate only). W2-W6 each get the Opus advisor before the full gate.

### Acceptance per wave

- W1: gate green, diff is pure moves (no behaviour test changes).
- W2: HMAC vectors match firmware; manual oracle check (outside the gated suite): the firmware's
  `applink_client.py` logs in to the fake node on loopback.
- W3: adapter against the fake node: login, hello, config burst, binary round trip, register JSON over
  244 chars whole, silence timeout, each close code produces its reason.
- W4: ble_service on the Mac against the fake node: connect, takeover (4409) then restart ble_service ->
  no reconnect; 4401 -> zero retries; foreign Host refused; public IP refused.
- W5: `ble:status` carries `transport` after an SSE reconnect; stall table never holds the password
  (truncated and non-JSON body tests); `BLE_MODE: disabled` box can still connect over App Link.
- W6: browser at 390 px and desktop, fresh cache: App Link tab, manual IP, wrong-password hint, takeover
  message instead of a spinner, BLE tab unchanged.
- W7: real ESP32 node (not mcapp.local's production node unless mcapp-ble there is stopped): connect,
  config burst, chat in and out, phone takeover stops McApp without fight-back, node reboot reconnects,
  mcapp-ble PSS with App Link on.

## 4. Cost and time (estimate)

15 implementer briefs (Sonnet medium, about 25 min each, max 3 in parallel), 5 advisor passes (Opus
medium), 1 end review fan-out. Roughly 100-140 USD, about 10-12 h wall-clock over two sessions,
plus a bench session with the operator.

## 5. Permission prompts

`git commit` on `development` in MCProxy and webapp; `uv add websockets` and `uv lock` (both locks);
`./scripts/gate.sh` and the webapp gate; W7 only: a LAN connection from the Mac to the bench node on
port 8002, which kicks any phone session on that node and may transmit (chat test, `set_time`).
No push, release or deploy inside the campaign.

## 6. Operator decisions (2026-12-11)

- Q1 password: McApp stores it encrypted (SecretBox, as QRZ and Node Admin) and pushes it to ble_service, which holds it in RAM only.
- Q2 takeover by the phone (4409): McApp stops and shows "taken over" until the operator reconnects; persisted across restarts.
- Q3 BLE-side fight-back (McApp's BLE reconnect takes the node back from a phone on App Link): stays in v1, documented.
- Q4 meshmap identity: keep the last BLE MAC seen for the same callsign, else `CALL|BLE|` without MAC.
- Q5 bench: DK5EN-98 with mcapp.local itself switched to App Link, after a `/dev-release` deploy (no second client, so no fight).

## 7. Frozen API (W0)

Landed in W0 (`ble_service/src/ble_types.py`): `DisconnectInfo(code: str, stop: bool, retry_after_s: float | None = None, detail: str | None = None)`, `DISCONNECT_LOST`; `BleBackend.name` adds `"applink"`, `address_kind` adds `"ip"` (read-only properties); `BleSessionBase._disconnect_callback: Callable[[DisconnectInfo], None]`, `_on_disconnect_detected(info: DisconnectInfo = DISCONNECT_LOST)`. Codes: `lost`, `user`, `auth_failed` (4401), `applink_off` (4403), `taken_over` (4409), `locked_out` (4429), `refused`, `protocol`. Vectors: `ble_service/src/applink_vectors.json`. Dependency: `websockets>=15` (ble_service).

`ble_service/src/applink_proto.py` (W2a), pure, no I/O:

```
APPLINK_PORT = 8002; APPLINK_PATH = "/applink"; SUBPROTOCOL = "meshcom-applink.1"
LOGIN_TIMEOUT_S = 10.0; SILENCE_S = 45.0; MAX_IN = 300; MAX_OUT = 257; PASSWORD_MAX = 14
def normalize_password(password: str) -> str            # rstrip(" "); ValueError if empty, > 14 or not printable ASCII
def compute_mac(password: str, nonce_hex: str) -> str   # normalises first; ValueError on bad nonce
def parse_control(text: str) -> dict[str, Any] | None   # None unless a JSON object with str "t"
@dataclass(frozen=True) class Challenge: nonce: str; version: int; call: str | None; fw: str | None; hw: str | None
@dataclass(frozen=True) class LoginOk: mtu: int; caps: frozenset[str]; boot: int | None
def parse_challenge(msg: Mapping[str, Any]) -> Challenge   # ValueError if malformed
def parse_ok(msg: Mapping[str, Any]) -> LoginOk            # caps/boot optional (firmware v1.0)
def build_auth(mac_hex: str) -> str; def build_hb() -> str
def close_decision(code: int | None, bye: Mapping[str, Any] | None) -> DisconnectInfo
    # None/1000/1001/1006/1009/4408 -> lost; 4401 auth_failed stop; 4403 applink_off stop;
    # 4409 taken_over stop, detail "ble" or "lan <ip>" from bye; 4429 locked_out retry_after_s 60
def is_allowed_host(host: str) -> bool   # literal IPv4 in 10/8, 172.16/12, 192.168/16, 169.254/16 only
```

`scripts/applink_fake_node.py` (W2b), test fixture, loopback only, independent HMAC (deliberate oracle, not a copy):

```
class FakeApplinkNode:
    def __init__(self, password: str = "secret", *, call: str = "DK5EN-1", fw: str = "4.41a.12.10",
                 hw: str = "HELTEC_V3", version: int = 2, caps: tuple[str, ...] = ("bye", "status"),
                 burst: tuple[bytes, ...] = (), hb_interval_s: float = 15.0, silence_s: float = 45.0) -> None
    async def start(self) -> int            # binds 127.0.0.1:0, returns the port
    async def stop(self) -> None
    received: list[bytes]                   # binary frames from the client, in order
    logins_ok: int; logins_failed: int
    async def send_frame(self, data: bytes) -> None
    async def close_session(self, code: int, bye: dict[str, Any] | None = None) -> None
    def set_silent(self, silent: bool) -> None   # stop heartbeats and answers
    refuse_logins_with: int | None          # 4403/4429: after auth send err disabled/locked, then close (as firmware)
```

On a hello frame (0x10) it sends `burst`. Messages over 300 bytes close with 1009.

`ble_service/src/applink_discovery.py` (W2c):

```
@dataclass(frozen=True) class ApplinkNode: host: str; port: int; call: str | None; fw: str | None; hw: str | None; al: str | None
@dataclass(frozen=True) class DiscoverResult: nodes: list[ApplinkNode]; error: str | None   # "avahi_unavailable", "avahi_error"; empty LAN = None
def parse_txt(txt: Sequence[bytes]) -> dict[str, str]
async def discover(timeout_s: float = 3.0, *, bus_factory: Callable[[], Awaitable[Any]] | None = None) -> DiscoverResult
async def resolve_call(call: str, timeout_s: float = 3.0, *, bus_factory: ... = None) -> ApplinkNode | None
```

Avahi D-Bus (`org.freedesktop.Avahi`, `ServiceBrowserPrepare` then `ResolveService`, IPv4 only) via `dbus-next`; `bus_factory` injects a fake for tests. No subprocess.

`ble_service/src/ble_adapter_applink.py` (W3b):

```
class ApplinkAdapter(BleSessionBase):
    name = "applink"; address_kind = "ip"; capabilities = {"pair": False, "unpair": False}
    def __init__(self, notification_callback=None, hello_bytes=OPEN_HELLO, register_lookup=None,
                 password_lookup: Callable[[], str | None] = lambda: None, port: int = APPLINK_PORT) -> None
    async def connect(self, mac: str, max_retries: int = 1) -> bool   # mac = IPv4 host; login; reader task
    async def ensure_connected(self, mac, pin=None, *, user_initiated=False) -> EnsureConnectedResult
    last_disconnect: DisconnectInfo | None; challenge: Challenge | None; login: LoginOk | None
```

`start_notify` no-op (reader runs from connect); `pair`/`unpair` raise `BackendUnsupportedError`; `scan()` returns `[]` (discovery has its own route); `reset_bus()` no-op; `normalize_address` strips and validates IPv4. The close code is authoritative, never the `err` code (4401 auth, 4403 disabled, 4429 locked all send `err` first). Every close goes through `close_decision` and `_on_disconnect_detected(info)`. No password -> `ensure_connected` fails with stage `credentials`, `error_name` `no_password`.

ble_service HTTP (W4a/W4b): `EnsureConnectRequest` adds `transport: Literal["ble", "applink"] = "ble"`; status (`GET /api/ble/status` and SSE status events) adds `transport`, `peer`, `stop_reason`, `stop_detail`, `awaiting_credentials`. New `POST /api/applink/credentials {password}` -> `{ok}` (RAM only), `GET /api/applink/discover?timeout=3` -> `{nodes, error}`. Both behind the existing API key.

mcapp HTTP (W5b): `PUT /api/applink/password {password}` -> `{set: true}`, `GET` -> `{set}`, `DELETE` -> `{set: false}`; `POST /api/ble/ensure_connected` accepts `transport` + `device_address` (IPv4 for applink, `is_allowed_host`); `GET /api/applink/discover`. All App Link routes use Node Admin's Host/Origin guard. Ciphertext in a new single-row table (migration + `LATEST_SCHEMA_VERSION`). SSE `ble:status` adds `transport`, `peer`, `stop_reason`, `stop_detail`.

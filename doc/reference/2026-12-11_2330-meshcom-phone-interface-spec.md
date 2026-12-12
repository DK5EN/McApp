# MeshCom node phone interface (BLE and App Link): implementation spec

**This is the complete interface a phone or McApp client uses to talk to a MeshCom node, over Bluetooth LE or
App Link (WebSocket on the LAN). A coding agent can implement a full client from it.** Both transports carry the
same frames byte for byte; Part A says where they differ.

- **Firmware stand:** DK5EN fork `fork-dev` at `3af7f2f0`, `v4.41a.12.11` (2026-12-11),
  repo `MeshCom-Firmware-DEV-Main`. Every claim cites `file:line` in that tree.
- **Source of truth is the firmware code.** Where its docs disagree, the code was followed and the disagreement is
  listed (Part A section 7, Part B section 20, Part C section 14). Items not provable from code are marked
  "unverified".
- **Written by:** three code-reading passes, merged 2026-12-11. Not checked on a bench as a whole; individual
  behaviours that McApp already uses are live-verified (see ADR-0023 and the App Link campaign docs).
- **Companion docs:** `MeshCom-Firmware-DEV-Main/docs/applink-api-contract.md` (App Link contract v1.1),
  `doc/reference/2026-10-04_1500-node-tz-ble-contract.md` (time zone), ADR-0023 (McApp's App Link transport).

## Contents

- Part A: transports (BLE GATT, App Link), frame layer, session lifecycle
- Part B: JSON register frames (`D{"TYP":...}`) the node sends
- Part C: `--commands` the node accepts from the phone

## MeshCom node phone interface, Part A: transports, frame layer, session lifecycle

Scope: BLE GATT and App Link (WebSocket) as seen by a client (phone app, proxy). Commands (`--...`) and register
contents (`I`, `SN`, `MH`, ...) are Part B/C; this part only points at them.

Source of truth: firmware repo `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main`, branch `fork-dev`,
HEAD `3af7f2f0`, firmware `4.41a`. All `file:line` citations are relative to that repo root and refer to the code,
not the docs. Where a doc disagrees with the code, the code wins and the disagreement is listed in section 7.
"unverified" marks anything the code in this tree does not prove (external libraries, on-air behaviour, phone stacks).

Shorthand: `contract` = `docs/applink-api-contract.md` (v1.1 draft), `wire-format` = `docs/architecture/11-wire-format.md`.

Byte order: multi-byte integers inside phone frames are little-endian (`msg_id`, time from phone, floats/int32 from
phone) except where stated big-endian (time tag on node->phone frames, FCS). Hex like `0x3A` is a byte value.

---

### 1. Architecture in one page

```
phone/app ──BLE write──> bleQueue(5) ──┐
phone/app ──WS binary──> ioOnFrame ────┴─> readPhoneCommand(buf,len,src) ──> hello / time / text / ...
                                                   (src/phone_commands.cpp:309)

LoRa/UDP/commands ──> addBLEOutBuffer()  ──> phoneRing    (data: text, pos, ack, MH live, command text replies)
                 └──> addBLEComToOutBuffer() ─> phoneComRing (JSON registers: I, SN, ..., CONFFIN, MH list)
                                                   │ drain, one frame per window (sendToPhone / sendComToPhone)
                              owner==BLE ──> NimBLE/Bluefruit notify      owner==NET ──> WebSocket binary message
```

- One phone session at a time. Owner is `PL_BLE` or `PL_NET` (App Link); `src/phone_link.h:8-47`.
- Everything the node says to the phone is one **frame**; the same bytes go over BLE (one notify) and App Link (one
  WebSocket binary message). Transport differences are listed in 4.8.
- Frames are built from two ring buffers (`byte_fifo_t`): `phoneRing` (1024-3072 B depending on board,
  `src/configuration_global.h:347-392`) and `phoneComRing` (3072 B, same lines). Ring cells hold at most 255 B
  (`src/byte_fifo.h:71-76`).

---

### 2. Transport 1: BLE GATT

#### 2.1 Discovery and advertising

| Item                     | ESP32 (NimBLE)                                                                                                                                                                                             | nRF52 (Bluefruit)                                                                                                                                    |
| ------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| Local name               | `M` + `C` + `-` + `%02x%02x`(dmac[1], dmac[0]) + `-` + CALL, i.e. `MC-xxxx-<CALL>` (`src/esp32/esp32_main.cpp:2881`, `g_ble_dev_name="C"` at `:1456`)                                                      | `<g_ble_dev_name>-%02x%02x-<CALL>` with `g_ble_dev_name="MC"`, same `MC-xxxx-<CALL>` (`src/nrf52/nrf52_ble.cpp:130`, `src/nrf52/nrf52_main.cpp:531`) |
| Manufacturer data        | ASCII `"MCM" + g_ble_dev_name + "-" + xxxx + "-" + CALL` = `MCMC-xxxx-<CALL>` (`esp32_main.cpp:2882`); in scan response (short mode, only if <= 29 B, `:709-718`) or in the advert (long mode, `:697-702`) | none                                                                                                                                                 |
| Service UUID in advert   | only when `bBLElong` (`:697-702`); the short mode (default `bBLElong=false`, `src/loop_functions.cpp:515`) omits it, name truncated to 26 chars (`:691-693`)                                               | `0xF0A0` (16-bit) plus name and TX power, not the NUS UUID (`nrf52_ble.cpp:180-185`)                                                                 |
| Restart after disconnect | `advertiseOnDisconnect` (`:642`) plus loop self-check every 5 s (`:5136-5190`)                                                                                                                             | `restartOnDisconnect(true)` (`nrf52_ble.cpp:196`)                                                                                                    |

Consequence for a scanner: filter on the name prefix `MC` (or manufacturer data starting `MCM` on ESP32), not on the
NUS UUID. (The 4-hex group is derived from the BLE MAC bytes; after a `0x50` callsign write the nRF52 rebuilds the name
with `dmac[4],dmac[5]` instead, `src/phone_commands.cpp:559` vs `nrf52_ble.cpp:130`: the group changes. Observation only.)

#### 2.2 GATT table

Nordic UART layout on both platforms.

| Role                      | UUID                                   | ESP32 properties                                                                                                                     | nRF52 properties                                                                                                                                                                    |
| ------------------------- | -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Service                   | `6E400001-B5A3-F393-E0A9-E50E24DCCA9E` | `esp32_main.cpp:553`                                                                                                                 | same UUID, Adafruit `BLEUart` (`~/.platformio/packages/framework-arduinoadafruitnrf52/libraries/Bluefruit52Lib/src/services/BLEUart.cpp:40-62`, UUIDs RXD `...0002`, TXD `...0003`) |
| RX (phone writes to node) | `6E400002-B5A3-F393-E0A9-E50E24DCCA9E` | WRITE, READ, NOTIFY (`esp32_main.cpp:668-680`; write request and write command both accepted, `docs/nimble-boundary-20261127.md:37`) | WRITE and WRITE_WO_RESP (`BLEUart.cpp:174`)                                                                                                                                         |
| TX (node notifies phone)  | `6E400003-B5A3-F393-E0A9-E50E24DCCA9E` | READ, NOTIFY, no WRITE (`esp32_main.cpp:654-666`)                                                                                    | NOTIFY (`BLEUart.cpp:166`)                                                                                                                                                          |

- nRF52 also exposes a DFU service and the Device Information service (`nrf52_ble.cpp:143-166`); not part of the protocol.
- **Enable notifications on `...0003` before the hello.** The ESP32 sender uses `ble_gatts_notify_custom` which does
  not look at the CCCD (`esp32_main.cpp:3010-3015`); frames sent to a non-subscribed central are lost. The nRF52 sender
  reports DOWN until `notifyEnabled()` (`nrf52_ble.cpp:382-383`), so frames wait.
- The attribute max length is 300 on ESP32 (`BLE_CHR_MAX_LEN`, `esp32_main.cpp:612`).

#### 2.3 Pairing, security, PIN

- **No BLE-level pairing or encryption is required.** ESP32: `setSecurityAuth(false,false,false)`, IO cap
  DisplayOnly, no ENC/AUTHEN flag on any characteristic (`esp32_main.cpp:629-631`, `:658-680`). nRF52: `Security.setPIN("000000")`
  (`nrf52_ble.cpp:112`, `configuration_global.h:665`) but the UART service keeps default open permissions (the
  `setPermission(SECMODE_ENC_WITH_MITM...)` line is commented out, `nrf52_ble.cpp:169`; `BLEUart.cpp:168,178` open).
  Any central can write (`docs/nimble-boundary-20261127.md:101`).
- **The PIN is app-level**, carried in the hello frame (see 5.2). `bt_code` in 1..999999 enables it
  (`phone_commands.cpp:405`); `bt_code == 0` accepts the open hello.
- PIN hash = SHA-256 over the 6 ASCII bytes `"%06u"` of `bt_code` (`phone_commands.cpp:271-290`).
- A missing or wrong hash sets `ble_disconnect_requested`; the node drops the BLE link (ESP32 loop `esp32_main.cpp:5070-5076`;
  nRF52 `nrf52_ble.cpp:433-438` and `:451-458`). The failed hello does not set `isPhoneReady`.
- Until an accepted hello, every frame on BLE except the hello is dropped (log "no authenticated hello yet")
  (`phone_commands.cpp:356-368`). This gate applies to `src == PL_BLE` only.

#### 2.4 Connection parameters, MTU, limits

| Item                                 | Value                                                                                                                                                               | Citation                                                                                                    |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| Simultaneous BLE centrals            | 1 (ESP32 `CONFIG_BT_NIMBLE_MAX_CONNECTIONS=1`; nRF52 `Bluefruit.begin(1,0)`)                                                                                        | `platformio.ini:2479`; `nrf52_ble.cpp:110`                                                                  |
| Connection parameter request (ESP32) | interval 24..48 units (30-60 ms), latency 0, supervision timeout 400 (4 s)                                                                                          | `esp32_main.cpp:439`                                                                                        |
| ATT MTU, ESP32                       | node preferred/answer = 255 (NimBLE default); effective = min(255, phone's request); 23 before an exchange. The node never initiates the exchange: the central must | `.pio/libdeps/E22-DevKitC/NimBLE-Arduino/src/nimconfig.h:223-224`; `docs/nimble-boundary-20261127.md:56-59` |
| ATT MTU, nRF52                       | max 250 (`configPrphConn(250, ...)`), SoftDevice bandwidth max                                                                                                      | `nrf52_ble.cpp:103-107`                                                                                     |
| Max single write, ESP32              | MTU-3 = 252 for write request/command; up to 300 B frames via long write (prepare/execute) needs MTU >= 155                                                         | `docs/nimble-boundary-20261127.md:60-62`; `platformio.ini:2486-2489`                                        |
| Max frame the phone can send, nRF52  | 250 B (RX FIFO 256, max MTU 250)                                                                                                                                    | `docs/nimble-boundary-20261127.md:130`                                                                      |
| Inbound item queue                   | 5 items; a full queue drops silently (counter + log)                                                                                                                | `esp32_main.cpp:2889`, `nrf52_ble.cpp:96`, `ble_session.h:151-154`                                          |

Client rule derived from the code (inference, not stated in a doc): negotiate the maximum MTU right after connect and
send each frame as one write with response, because the nRF52 receive path is a byte stream (2.5).

#### 2.5 Inbound (phone -> node) write path

- ESP32: one ATT write (or one long write) = one queue item = one `readPhoneCommand` call. A write of 0 or > 300 B
  is dropped (`ble_session.h:158-165`, `esp32_main.cpp:513-532`).
- **nRF52: stream semantics.** Every write is appended to a 256-byte FIFO and the callback drains up to 300 B into one
  item (`nrf52_ble.cpp:424`; `docs/nimble-boundary-20261127.md:128`). Two writes that land before the callback runs are
  delivered as ONE concatenated item, and `readPhoneCommand` decodes only the first frame (it reads `buf[0]` as
  length and ignores trailing bytes, `src/phone_frame.h:106-117`). The second frame is lost. A FIFO overflow truncates
  (counted by `bleQueueOnOverflow`, `nrf52_ble.cpp:400-406`). Pace writes (wait for the write response; do not
  pipeline frames) when talking to an nRF52 node.
- The loop applies queue items only while no phone text is pending (`hasMsgFromPhone`), so a text is handed to the
  radio path before the next frame is read (`esp32_main.cpp:5226`, `nrf52_main.cpp:2108`).
- Stale items of a previous connection are dropped by a generation stamp (`ble_session.h:140-177`).

#### 2.6 Outbound (node -> phone) notify path

- One notify = one frame, built by the drain (4.1). Notify length is the wire length (up to 257 B, see 4.1).
- **Oversize frames.** A frame longer than MTU-3 is counted as "truncated" (`ble_phone_drain.h:20-27`, `:245-268`) and
  not split by the firmware. ESP32 sends the oversize ATT PDU as is (peer stack discards or cuts it; per the code
  comment, phone-stack behaviour unverified). nRF52 Bluefruit splits it into several notifies
  (`nrf52_ble.cpp:374-378`). There is **no length field in node->phone frames**, so a client cannot re-assemble split
  notifies reliably; avoid the case by using the largest MTU. At MTU 255 the payload limit is 252 (ESP32), at nRF52
  MTU 250 it is 247; data frames can reach 257 B, register JSON frames at most 247 B (4.4).
- Send result mapping: ESP32 `ble_gatts_notify_custom` rc 0 = SENT, `BLE_HS_ENOTCONN` = DOWN, anything else = BUSY
  (`esp32_main.cpp:3044-3050`). nRF52 `BLEUart::write == len` = SENT, notify off = DOWN, else BUSY (`nrf52_ble.cpp:380-386`).
- BUSY retries and drops: see 5.4.

---

### 3. Transport 2: App Link (WebSocket over TCP)

Availability: `HAS_APPLINK` on all ESP32 builds and on RAK4631+W5100S (`src/applink.h:19-25`). Off by default;
enabling is a command (Part B): `--applink on`, requires a password (`--passwd`).

#### 3.1 Discovery (ESP32 only, mDNS)

Service `_meshcom._tcp`, port 8002, advertised whenever the node has a network, regardless of App Link state
(`src/esp32/applink_esp32.cpp:593-649`, plan `src/applink_mdns.h:14-20`). Host name = callsign (`MDNS.begin(node_call)`, `:615`).

| TXT key | Value (code)                                                                                                                                                                  |
| ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `call`  | `meshcom_settings.node_call`                                                                                                                                                  |
| `fw`    | `SOURCE_VERSION + SOURCE_VERSION_SUB`, e.g. `4.41a` (`:622-624`, `configuration_global.h:14-15`)                                                                              |
| `hw`    | board name from `nbrHardwareName(BOARD_HARDWARE)`, else the board number as decimal text; `"no info"` also falls back to the number (`applink_auth.h:113-122`)                |
| `al`    | `off` (App Link off), `nopw` (on, no password), `on` (on, password, listener up), `down` (on, password, listener not up) (`applink_mdns.h:14-31`). Only `on` accepts a login. |

The RAK has no mDNS (IP only). Use the IP/port from the service browse; the contract advises not resolving `<CALL>.local`
(`docs/applink-api-contract.md:30-32`).

#### 3.2 TCP level

| Item                       | ESP32                                                                                                                                                                                                                                                                                                                                                                                    | RAK4631 (W5100S)                                                                                                                                                  |
| -------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Port, path                 | 8002, `/applink` (`applink_ws.h:8-9`)                                                                                                                                                                                                                                                                                                                                                    | same                                                                                                                                                              |
| Concurrent TCP connections | 2 slots (`AL_SLOTS`, `applink_esp32.cpp:36`), listen backlog 2 (`:318`). A **third** connection is answered immediately at accept with `HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n` and closed, before the client sends anything (`:404-412`, `applink_ws.cpp:227-228`). A slot is occupied from accept, i.e. also by a not-yet-logged-in client | 1 socket; while a connection (also pre-login) holds it, no listener exists: further clients get connection refused (`applink_nrf52.cpp:5-14`, `:660-700`). No 503 |
| TCP options                | `TCP_NODELAY`; keepalive idle 10 s, interval 5 s, 3 probes (dead peer noticed after ~25 s) (`:381-395`)                                                                                                                                                                                                                                                                                  | not set                                                                                                                                                           |
| Authenticated sessions     | 1 (a second successful login takes over, 3.8)                                                                                                                                                                                                                                                                                                                                            | 1                                                                                                                                                                 |

#### 3.3 HTTP upgrade (byte-exact)

Client request (must be complete within 1024 bytes, `APPLINK_HTTP_MAX`):

```
GET /applink HTTP/1.1\r\n            (a query string is ignored; "GET " and "HTTP/1." are required)
Host: <ip>:8002\r\n                  (any non-empty value; missing/empty Host -> 400)
Upgrade: websocket\r\n               (case-insensitive value)
Connection: Upgrade\r\n              (comma list; must contain "upgrade", case-insensitive)
Sec-WebSocket-Key: <24 chars>\r\n    (base64 of 16 bytes: 22 base64 chars + "==", else 400)
Sec-WebSocket-Version: 13\r\n        (anything else -> 426)
Sec-WebSocket-Protocol: meshcom-applink.1\r\n   (comma list must contain this token, CASE-SENSITIVE)
\r\n
```

(`src/applink_ws.cpp:59-70, 72-181, 240-247`.)

Status mapping: all of path, Upgrade+Connection, subprotocol, Host ok and version ok -> 101; only the version wrong ->
`426 Upgrade Required` with `Sec-WebSocket-Version: 13`; anything else (also over-long or malformed head) -> `400 Bad Request`
(`:240-247`, `applink_conn.cpp:382-392`). Rejections are `HTTP/1.1 <status> ...\r\nConnection: close\r\nContent-Length: 0\r\n\r\n`
(`applink_ws.cpp:214-238`). `Sec-WebSocket-Extensions` is ignored (no extensions).

Success response (`applink_ws.cpp:194-212`):

```
HTTP/1.1 101 Switching Protocols\r\n
Upgrade: websocket\r\n
Connection: Upgrade\r\n
Sec-WebSocket-Accept: <base64(SHA1(key + RFC6455 GUID))>\r\n
Sec-WebSocket-Protocol: meshcom-applink.1\r\n
\r\n
```

The challenge text frame follows in the same flush (`applink_conn.cpp:412-428`). The node sends nothing before it
has received a valid upgrade request.

#### 3.4 WebSocket framing rules (RFC 6455 subset)

Node -> client (`applink_ws.cpp:251-283`): unmasked, FIN set, never fragmented, header 2 bytes (len < 126) or 4 bytes
(16-bit length); opcodes used: text (control JSON), binary (phone frames), close, pong. The node never sends ping.

Client -> node (`applink_ws.cpp:297-519`):

- **Every frame must be masked** (mask bit clear -> protocol error 1002).
- RSV bits must be 0; opcodes allowed: continuation, text, binary, close, ping, pong; others -> 1002.
- Fragmentation accepted for data messages; total message limit **300 bytes** (`APPLINK_MAX_IN`), above -> 1009. 64-bit lengths
  above 300 -> 1009. Control frames: not fragmented, payload <= 125.
- Client ping -> node pong with the same payload (`applink_conn.cpp:354-358`). Client pong ignored.
- Client close: code echoed in the node's close frame; a close without code is answered with 1000
  (`applink_conn.cpp:359-361`). A close with a reserved code (< 1000, 1004-1006, 1015-2999, >= 5000) or a 1-byte payload is
  1002 (`applink_ws.cpp:346-358`).
- Text is not UTF-8-validated (`applink_ws.h:81-82`).
- Protocol errors close with the error code in a close frame (no `bye`), `applink_conn.cpp:325-327`.
- One message = one phone frame; trailing bytes beyond the frame's own length byte are ignored (`phone_frame.h:106-117`).

#### 3.5 Login exchange (byte-exact)

State: after the 101 the connection is in CHAL. Only an `auth` text message is accepted; binary -> close 4401
(`applink_conn.cpp:343-345`); other text (including `hb`) is ignored (`:328-334`). The login window is **10 s from TCP
accept** (`APPLINK_LOGIN_TIMEOUT_MS`, `applink_conn.cpp:456-460`); expiry -> close 4408 (a close frame is sent only
once the connection reached CHAL, `:225`).

1. node -> client, text, key order fixed (`applink_auth.h:124-142`):
   ```
   {"t":"chal","v":2,"nonce":"<32 lower-case hex>","call":"<node call>","fw":"<fw>","hw":"<hw>"}
   ```
   `nonce` = 16 bytes from the hardware RNG, fresh per connection (`applink_esp32.cpp:414`). `call/fw/hw` JSON-escaped (`"` and `\`
   escaped, control chars dropped). `v` is the minor version; accept any `v >= 1` (contract 9).
2. client -> node, text:
   ```
   {"t":"auth","mac":"<64 hex>"}
   ```
   `mac` = HMAC-SHA256(key = node password bytes, message = ASCII `MCAPPLINK1` (10 bytes) ++ the 16 raw nonce bytes
   (decoded from the hex)), hex either case accepted on input, send lower-case (`applink_auth.h:30-44`, `hex_digit.h:8-16`).
   The node strips trailing spaces from its password (`applink_auth.h:33-36`); an empty password never authenticates.
   Password is at most 14 characters (`applink_esp32.cpp:44`, `contract:64`).
   Known-answer vector (`test/test_applink_auth/test_applink_auth.cpp:20-29`, recomputed here):
   password `secret`, nonce hex `000102030405060708090a0b0c0d0e0f` -> mac
   `d9682ef87ae8fab2245f1e213ad150c0c66f4d4eeae96883339c22f3f1e9a4c0`.
   The parser requires `t:"auth"` plus a `mac` string of exactly 64 hex chars; any other shape is ignored silently (no
   `err`, no strike) until the 10 s timeout (`applink_auth.h:332-468`, `applink_conn.cpp:328-334`).
3. node -> client, text, on success (`applink_auth.h:145-160`, `applink_conn.cpp:283-297`):
   ```
   {"t":"ok","mtu":257,"caps":["bye","status","resume"],"boot":<uint32>}
   ```
   `mtu` = 257 = largest binary message the node sends. `caps` is `["bye","status"]` if the node has no resume history
   (both platforms in this tree pass the history callbacks, so `resume` is present). `boot` is a random non-zero uint32,
   fixed per boot (omitted if the RNG failed). `boot` can exceed 2^31: parse as unsigned.
4. On failure (checked in this order, `applink_conn.cpp:266-311`):
   | Condition                                                                                                             | node sends (text)               | then close |
   | --------------------------------------------------------------------------------------------------------------------- | ------------------------------- | ---------- |
   | IP (or all IPs) locked                                                                                                | `{"t":"err","code":"locked"}`   | 4429       |
   | node has no password                                                                                                  | `{"t":"err","code":"disabled"}` | 4403       |
   | MAC mismatch (constant-time compare)                                                                                  | `{"t":"err","code":"auth"}`     | 4401       |
   | The `err` message is followed by a close frame with the code and no reason text. The `err` is queued before the close |
   | and is normally flushed with it.                                                                                      |

After `ok` the node considers the session authenticated, starts heartbeating, and waits for the app's hello
(a binary phone frame, 5.2).

#### 3.6 Control messages (all text, JSON, field `t`)

Unknown `t` and unknown fields are ignored by the node (parser returns UNKNOWN, `applink_auth.h:467`).

| `t`      | Dir  | Fields                                          | When                                                                  |
| -------- | ---- | ----------------------------------------------- | --------------------------------------------------------------------- |
| `chal`   | N->C | `v`, `nonce`, `call`, `fw`, `hw`                | first message after the 101                                           |
| `auth`   | C->N | `mac`                                           | answer to `chal`, CHAL state only                                     |
| `ok`     | N->C | `mtu`, `caps[]`, `boot`                         | login accepted                                                        |
| `err`    | N->C | `code` in `auth`, `locked`, `disabled`          | login refused, followed by close                                      |
| `hb`     | N->C | none                                            | every 15 s after `ok` (`APPLINK_HB_INTERVAL_MS`)                      |
| `hb`     | C->N | none                                            | optional; any received byte resets the silence timer                  |
| `resume` | C->N | `boot` (uint32), `last` (uint32), both required | after `ok`, see 3.10                                                  |
| `sq`     | N->C | `n` (uint32)                                    | directly before a numbered data frame (resume mode)                   |
| `gap`    | N->C | `from`, `to` (uint32, inclusive)                | frames no longer available                                            |
| `bye`    | N->C | `reason`, optional `back` (s), `by`, `ip`       | immediately before a node-initiated close of an authenticated session |

`bye` JSON: `{"t":"bye","reason":"<r>"[,"back":<n>][,"by":"<ble|lan>"][,"ip":"<dotted>"]}` (`applink_auth.h:208-236`).
It is only sent when the session is authenticated and the close code is not 1005/1006/1015
(`applink_conn.cpp:218-243`). Reasons produced by the code:

| `reason`    | Close | `back`  | Producer                                                                                                                                                 |
| ----------- | ----- | ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `reboot`    | 1001  | 15      | `--reboot`, `--cleanflash`, delayed reboot after setssid/setpwd/wifiap (`command_functions.cpp:1696,1774`; `esp32_main.cpp:5702`; `nrf52_main.cpp:2722`) |
| `ota`       | 1001  | omitted | safeboot update (`command_functions.cpp:375`; `nrf52_main.cpp:2722`)                                                                                     |
| `deepsleep` | 1001  | omitted | `command_functions.cpp:2240`                                                                                                                             |
| `off`       | 1001  | omitted | `--applink off` (`applink_esp32.cpp:357,466`)                                                                                                            |
| `passwd`    | 4403  | omitted | password cleared (`applink_esp32.cpp:346`, `applink_nrf52.cpp:469`)                                                                                      |
| `takeover`  | 4409  | omitted | `by:"lan"` + `ip` of the NEW client (`applink_esp32.cpp:160`) or `by:"ble"` without `ip` (`phone_commands.cpp:442`)                                      |

No `bye` on network loss, TCP death (1006) or a protocol error. `applink.h:81` also lists a `wifi-change` reason in a comment;
no caller exists in this tree (grep: none).

#### 3.7 Heartbeat, silence, timeouts

| Timer                 | Value                                                                       | Behaviour                                                                                               |
| --------------------- | --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| Login                 | 10 s from TCP accept                                                        | close 4408 (`applink_conn.cpp:456-460`)                                                                 |
| Node heartbeat        | 15 s, first one 15 s after `ok`                                             | `{"t":"hb"}` (`:465-469`)                                                                               |
| Silence               | 45 s without ANY byte from the client (data, hb, ping, pong, partial frame) | close 4408 (`:463-464`). The client need not answer each hb; it must send something at least every 45 s |
| TCP keepalive (ESP32) | 10 s idle + 3 x 5 s                                                         | dead peer -> socket error -> 1006                                                                       |

Browser clients cannot send WebSocket ping frames; use `{"t":"hb"}` text.

#### 3.8 Close codes (as produced by the code)

| Code | Produced when                                                                                                                                                                                           | Client reaction (recommended, from the contract) |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------ |
| 1000 | echo of a client close without code                                                                                                                                                                     | none                                             |
| 1001 | node going away (reboot, ota, deepsleep, `off`, network loss; network loss has no `bye`). Also the internal label when the client's TCP FIN arrives without a close frame (`applink_esp32.cpp:540-543`) | auto reconnect (with `back`)                     |
| 1002 | client protocol error (unmasked frame, bad opcode, reserved close code)                                                                                                                                 | fix client                                       |
| 1009 | client message > 300 B                                                                                                                                                                                  | fix client                                       |
| 1006 | never on the wire; internal marker for a dead socket                                                                                                                                                    | reconnect                                        |
| 4401 | wrong MAC, or a binary message before `ok`                                                                                                                                                              | ask for the password, no auto retry              |
| 4403 | password empty at login (`err` `disabled`), or password cleared during a session (`bye` `passwd`)                                                                                                       | show hint, no retry                              |
| 4408 | login timeout or silence timeout                                                                                                                                                                        | auto reconnect                                   |
| 4409 | session taken over (3.9, `bye.by`)                                                                                                                                                                      | show "taken over", no auto reconnect             |
| 4429 | locked out (3.9)                                                                                                                                                                                        | retry after 60 s                                 |

HTTP-level refusals before the upgrade: 400, 426, 503 (3.2/3.3). With App Link off or no password the listener is not
running at all: the client sees TCP connection refused, not 4403 (`applink_esp32.cpp:352-361`).

#### 3.9 Lockout and takeover

Lockout (`applink_auth.h:483-606`, constants `:13-23`): a failed MAC is a strike for the client's IPv4 address. 5 strikes
within 60 s lock that IP for 60 s counted from the 5th strike; 20 strikes within 60 s from all IPs lock every IP for 60 s;
8 IPs tracked; a successful login clears that IP's strikes only. The lock check runs when the `auth` message arrives (the
client still gets `chal`): `err locked` + 4429, even with a correct MAC. A locked attempt adds no strike. The remaining
time is **not** sent on the wire (only in the node's debug log).

Session ownership:

- Second App Link login while a session is up (ESP32): on its successful login the OLD session gets
  `bye takeover by=lan ip=<new>` + close 4409 (`applink_esp32.cpp:143-164`). A failed login changes nothing.
- A BLE hello while App Link owns the phone: `bye takeover by=ble` + 4409 (`phone_commands.cpp:441-442`).
- An App Link **hello** while BLE owns the phone: the BLE central is disconnected (`phone_commands.cpp:444-446`).
  The arbitration happens at the hello, not at login (see disagreement D1).
- RAK: a second client is refused at TCP level (3.2).

#### 3.10 Resume (cap `resume`)

State and algorithm (`applink_conn.cpp:84-152`, `:479-529`; `applink_esp32.cpp:189-203`, `applink_nrf52.cpp:418-454`):

- Sequence numbers: each frame pushed to `phoneRing` (the data ring) gets `seq = n-th successful push since boot` (1-based,
  never reset, `byte_fifo.h:101-106`). **Frames of `phoneComRing` (JSON registers, CONFFIN, MH list) are unnumbered and not
  replayable** (the com-ring drain passes no seq, `phone_commands.cpp:243-245`). Text-frame replies to `--` commands and the
  live `MH` JSON frames ARE numbered (they go through `addBLEOutBuffer`), see D2.
- Client sends, after `ok` and before or after the hello (any time while authenticated):
  `{"t":"resume","boot":<ok.boot of the session where it got last>,"last":<highest seq received without a hole, 0 on first connect>}`.
  Both fields mandatory unsigned 32-bit; otherwise the message is ignored (parser BAD).
- From the `resume` on, every numbered frame is sent as the pair `{"t":"sq","n":<seq>}` (text) immediately followed by
  the binary frame; unnumbered frames are never preceded by `sq` and may sit between pairs.
- If `boot` != the node's boot id, `last` is treated as 0. Replay range = `[last+1, live)` where `live` = seq of the oldest
  UNREAD frame (`bf_seq_tail`, `applink_esp32.cpp:199-203`): frames already sent once to a phone, still in the ring.
  Frames older than the ring's oldest seq produce one `{"t":"gap","from":<a>,"to":<b>}` (inclusive range) before the
  replay. Replay starts at once, **without waiting for the hello**. Unread frames follow through the normal drain after the hello.
- A second `resume` restarts the replay. A frame the node sent before `resume` arrived can be replayed again (dedupe by seq).
- If a live seq jumps ahead of what the drain expected (frames evicted unread), the node replays what history still has and
  announces the rest as `gap` (`applink_conn.cpp:496-511`).
- Without `resume` the node pops a frame as soon as the TCP buffer accepted it; a half-dead link loses it.
- ESP32 classic with the AU BLE pause: the rings may be released; older range then becomes a gap (`contract:128-129`; unverified).

#### 3.11 RAK4631 differences

Single TCP socket and single session, no mDNS, no TCP keepalive, no 503; listener is reopened only after the session
socket is gone; `--applink on` and ext-UDP exclude each other (Part B). The close/`bye` semantics and the engine are shared
code (`applink_conn.cpp`). Peer IP for the lockout is the chip's remote address (`applink_nrf52.cpp:686-690`).

---

### 4. Frame layer

#### 4.1 Node -> phone: what is on the wire

Both drains call `blePhoneCellToWire()` (`ble_phone_drain.h:163-177`) over one ring cell:

1. zero the wire buffer; `blePhoneFrame()` writes the framed cell (`ble_phone_frame.h:65-94`);
2. wire length = `cell_len + 2` (as uint16, clamped to the buffer), so zero bytes after the framed data are sent.

Per cell type (first cell byte):

| Cell byte 0                                    | Framing                                                                                                                                                                                                             | Wire bytes               | Trailing zero bytes |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------ | ------------------- |
| `0x44` (`'D'`, JSON)                           | copied unchanged                                                                                                                                                                                                    | `cell` (= `0x44` + JSON) | **2**               |
| `0x91` (legacy MH list)                        | `cell_len-1` bytes copied. **No producer exists** (the code comments say every `0x91` producer was removed; checked: the two ring writers are `addBLEOutBuffer`/`addBLEComToOutBuffer` and no caller passes `0x91`) | n/a                      | n/a                 |
| anything else (`0x3A`, `0x21`, `0x40`, `0x41`) | wire[0] = `0x40`, then the whole cell                                                                                                                                                                               | `0x40` + cell            | **1**               |

(`ble_phone_frame.h:65-94`; `loop_functions.cpp:1053-1060` sets which cells get the time tag.) The data-ring producer appends a
**4-byte big-endian UNIX time tag** (`blePhoneTimeTag`, `ble_phone_drain.h:134-140`; value `getUnixClock()`, the node's own
clock converted to UTC, `loop_functions.cpp:1010-1031`) to every cell whose byte 0 is not `'D'` (0x44) (`loop_functions.cpp:1053-1058`). The tag
is part of the cell, so for `0x40`-wrapped frames it is followed by exactly one zero pad byte. If the node clock is not set
the tag is not meaningful (range checks live in the client).

Size ceilings (all consequences of the producer clamps):

| Frame                            | Cell max          | Wire max                           | Clamp                                                                                              |
| -------------------------------- | ----------------- | ---------------------------------- | -------------------------------------------------------------------------------------------------- |
| `0x40` data/ack                  | 251 + 4 tag = 255 | 257                                | `UDP_TX_BUF_SIZE-4` = 251 before the tag (`loop_functions.cpp:1057`, `configuration_global.h:309`) |
| `0x44` via com ring              | 245               | 247                                | `addBLEComToOutBuffer` clamps at 245 (`loop_functions.cpp:1077-1081`)                              |
| `0x44` via data ring (live `MH`) | 255               | 257 (JSON itself <= 244 so <= 247) | `loop_functions.cpp:1060`; `mh_phone.cpp:222`                                                      |

`APPLINK_MAX_OUT = 257` (`applink_ws.h:12`), advertised as `ok.mtu`.

#### 4.2 Data frame `0x40`: text, position, hey

Wire layout. `L` = wire length. The part between byte 1 and the time tag is exactly the LoRa frame of `encodeAPRS()`
(`src/aprs_functions.cpp:1045-1178`); on-air layout details: `docs/architecture/11-wire-format.md:56-153`.

| Offset   | Size | Field        | Notes                                                                                                                                                                                               |
| -------- | ---- | ------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0        | 1    | `0x40`       | phone wrapper byte                                                                                                                                                                                  |
| 1        | 1    | payload type | `0x3A` text, `0x21` position, `0x40` HEY (gateway/server path only), `0x41` ack/status (4.3 has its own layout)                                                                                     |
| 2..5     | 4    | `msg_id`     | uint32 **little-endian**                                                                                                                                                                            |
| 6        | 1    | flags + hop  | bit7 `0x80` server/gateway passed, bit6 `0x40` track, bit5 `0x20` "app was offline / catch-up / local notice, never retransmit", bit4 `0x10` mesh, bits0-3 max_hop (`aprs_functions.cpp:1058-1070`) |
| 7..      | var  | source path  | ASCII, `CALL[,relay...]`, terminated by `>`                                                                                                                                                         |
| ..       | var  | destination  | ASCII, terminated by a repeat of the payload-type byte (`:` for text, `!` for position, `@` for hey)                                                                                                |
| ..       | var  | payload      | text bytes (UTF-8, may end with the ack-request suffix `{NNN`) or the APRS position string, terminated by `0x00`                                                                                    |
| ..       | 1    | HW id        | originating node hardware id                                                                                                                                                                        |
| ..       | 1    | MOD          | `(modulation & 0x0F) \| (country << 4)` of the last hop                                                                                                                                             |
| ..       | 2    | FCS          | uint16 **big-endian**, plain byte sum over type..MOD (`aprs_functions.cpp:1142-1153`)                                                                                                               |
| ..       | 1    | FW           | originator firmware (decimal, 35 = 4.35)                                                                                                                                                            |
| ..       | 1    | LASTHW       | bit7 = last hop is the sender, bits0-6 = hw id of last hop                                                                                                                                          |
| ..       | 1    | FW sub       | ASCII char; 0x00 is written as `#`                                                                                                                                                                  |
| L-6      | 1    | `0x7E`       | end marker (integrity gate: `wire[L-6] == 0x7E`)                                                                                                                                                    |
| L-5..L-2 | 4    | time tag     | uint32 **big-endian** UNIX seconds (UTC, node clock)                                                                                                                                                |
| L-1      | 1    | `0x00`       | pad                                                                                                                                                                                                 |

Cell content origin: a received LoRa frame is copied verbatim (`lora_functions.cpp:1125`, `addBLEOutBuffer(RcvBuffer, size)`
e.g. `:2182,:2342,:2438`), so the footer is the sender's; some paths re-encode (`msg_app_offline` set, `:2322-2342`). Own sends are
echoed back to the phone as a normal text frame with the node's call as source (`loop_functions.cpp:5520-5521`). Node replies to
`--` commands are text frames with source path `response`, destination `*` (`loop_functions.cpp:1091-1114`). Back-pressure notices are text
frames from the node's own call with flag `0x20` (`bp_notice_frame.h:29-51`; 5.4).

Which frames reach the phone: LoRa text (`0x3A`) and position (`0x21`) frames; HEY (`0x40`) only via the gateway/server path
(`udp_frame.cpp:646-662`). Text frames not addressed to the node/groups are not forwarded (filters in `lora_functions.cpp:2310-2345`,
`:2437`; semantics are Part B).

**RSSI and SNR are not part of any binary phone frame.** No producer appends them (the cell is the on-air frame plus the 4-byte tag; checked in
`addBLEOutBuffer`, `blePhoneFrame`, drain). They reach a client only through the `MH` JSON register
(`mh_phone.cpp:171-203`, fields `RSSI`, `SNR`, Part C) or the Extern-UDP JSON (not a phone transport).

#### 4.3 Ack / status frame `0x41` (wrapped in `0x40`)

Built by `buildAckPhoneFrame` (`ack_attribution.h:135-151`), then framed by 4.1:

| Offset    | Size | Field                                                                                                                                                                 |
| --------- | ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0         | 1    | `0x40` wrapper                                                                                                                                                        |
| 1         | 1    | `0x41`                                                                                                                                                                |
| 2..5      | 4    | `msg_id` of the acknowledged own message, **little-endian** (peer ack: reconstructed `((GW_ID & 0x3FFFFF) << 10) \| (ackid & 0x3FF)`, `lora_functions.cpp:2017-2026`) |
| 6         | 1    | status: `0x00` node heard it, `0x01` gateway/server, `0x02` peer (destination answered), `0x03` failed (retransmit ladder gave up), `0x04` held by a store node       |
| 7         | 1    | `n` = length of the attribution appendix, 0 = none (old shape)                                                                                                        |
| 8..8+n-1  | n    | callsign of the acknowledging/holding station, `[A-Z0-9-]`, n <= 10, no NUL                                                                                           |
| 8+n..11+n | 4    | time tag, big-endian                                                                                                                                                  |
| 12+n      | 1    | `0x00` pad                                                                                                                                                            |

Wire length `13 + n` (13 B without appendix). Statuses 0x00 only with `--ackinfo on` (volatile, `bAckInfo`, reset at session end,
`phone_commands.cpp:297-301`) or when the message is not yet marked heard (`lora_functions.cpp:1800-1807`). Meaning of the statuses and client
rules: Part C/B. A client must tolerate unknown status values and appendix lengths.

Note: the 12-byte `0x41` frame in `gw_ack_frame.h:12-25` is an on-air frame, never a phone frame.

#### 4.4 JSON register frame `0x44` ("D{")

`0x44` + UTF-8 JSON object (always with a `"TYP"` key) + `0x00 0x00`. The JSON is not NUL-terminated by the node other than by the two pad bytes.
The register builders go through `sendBleJsonRegister` (`command_functions.cpp:245-260`):

1. `bleJsonFrameFailSoft(doc, buf, size, BLE_JSON_PAYLOAD_MAX)` (`ble_json_frame.h:42-60`): while the serialized document is longer
   than **244 bytes** and has more than one member, remove the **last** member that is not `"TYP"`. The result is always a
   complete, parseable JSON object, possibly missing trailing keys.
2. `addBLEComToOutBuffer(buf, len)`: clamps the cell (type byte + JSON) to **245** (`loop_functions.cpp:1081`). After step 1 this
   never cuts.
3. Wire length = `1 + json_len + 2` <= 247.

The 244-byte limit is a producer clamp that applies to **both** transports (D3). Frames from builders that bypass the fail-soft
path and exceed 245 would be cut mid-value; the repo comment warns of a historic register overflow
(`configuration_global.h:655-664`, whose uint8 overflow remark is outdated: `ble_phone_drain.h:171-175`).
Registers are enumerated in Part C; the burst order is in 5.3.

`MH` frames sent live use the data ring (`addBLEOutBuffer`, `'D'` branch: no time tag, seq-numbered under resume); the connect-time MH list uses the com ring
(`mh_phone.cpp:231-247`, `:315-344`).

#### 4.5 Legacy `0x91`

The wrapper code still has a `0x91` arm and the legacy MH-list type; nothing produces it (`ble_phone_frame.h:5-23,47`). A client may ignore it.

#### 4.6 Node -> phone type summary

| Wire[0] | Wire[1] | Meaning                                                                     | Ring                                              | Resume seq            | Section |
| ------- | ------- | --------------------------------------------------------------------------- | ------------------------------------------------- | --------------------- | ------- |
| `0x40`  | `0x3A`  | text / DM / group / command reply / echo of own send / back-pressure notice | data                                              | yes                   | 4.2     |
| `0x40`  | `0x21`  | position                                                                    | data                                              | yes                   | 4.2     |
| `0x40`  | `0x40`  | HEY (gateway path)                                                          | data                                              | yes                   | 4.2     |
| `0x40`  | `0x41`  | ack / delivery status                                                       | data                                              | yes                   | 4.3     |
| `0x44`  | `{`     | JSON register (`TYP`)                                                       | com (config, command answers) or data (live `MH`) | no (com) / yes (data) | 4.4     |
| `0x91`  | -       | legacy, never produced                                                      | -                                                 | -                     | 4.5     |

#### 4.7 Phone -> node frames

Common envelope: `[0]` = frame length (whole frame including this byte, one byte, so <= 255), `[1]` = type, then payload
(`phone_frame.h:10-24`). Rules (`phone_frame.h:95-117`, `phone_commands.cpp:345-354`):

- total bytes received `len < 2` or `len > 300` or `buf[0] > len` -> frame dropped with a serial log line and no reply;
- a field that would end beyond `len` -> dropped (no partial value);
- unknown type -> silently ignored;
- trailing bytes after `buf[0]` are ignored.

| Type   | Name           | Layout (offsets from byte 0)                                                                                                                                              | Effect                                                                                                                                                                                                                                            | Cite                                                                              |
| ------ | -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| `0x10` | hello          | `04 10 20 30` (open) or `24 10 20 30 <32 B SHA-256 of "%06u" PIN>` (len 36). Requires `buf[2]==0x20`, `buf[3]==0x30`. Hash is read only if `buf[0] >= 35` and `len >= 36` | starts/renews the session (5.2)                                                                                                                                                                                                                   | `phone_frame.h:121-142`; `phone_commands.cpp:382-456`                             |
| `0x20` | time           | `06 20 <uint32 UTC unix seconds, little-endian>` (needs len >= 6)                                                                                                         | sets the node clock if the year is valid; source label `PHONE`                                                                                                                                                                                    | `phone_frame.h:144-151`; `phone_commands.cpp:458-529`                             |
| `0x50` | callsign       | `<len> 50 <n> <n bytes>`                                                                                                                                                  | sets call (upper-cased, trimmed, normalised), short call, display; **not persisted** until `0xF0` or another save                                                                                                                                 | `phone_frame.h:153-165`; `phone_commands.cpp:531-573`                             |
| `0x55` | WiFi           | `<len> 55 <ssid_len> <ssid> <pwd_len> <pwd>`; both lengths > 0; `4+ssid_len+pwd_len <= buf[0]`; ssid/pwd cut at 63 chars                                                  | stores SSID/password; **no reboot** by itself                                                                                                                                                                                                     | `phone_frame.h:212-235`; `phone_commands.cpp:675-696`                             |
| `0x70` | latitude       | `07 70 <float32 LE degrees> <flag>` flag `0x0A` = save, other/absent = no save                                                                                            | `nodeSetLat` (range-checked)                                                                                                                                                                                                                      | `phone_frame.h:167-186`; `phone_commands.cpp:575-586`                             |
| `0x80` | longitude      | same layout                                                                                                                                                               | `nodeSetLon`                                                                                                                                                                                                                                      | `phone_commands.cpp:588-599`                                                      |
| `0x90` | altitude       | `07 90 <int32 LE> <flag>`                                                                                                                                                 | sets altitude; flag `0x0A`: `save_settings()`; otherwise triggers an immediate position (and weather) beacon on air (`posinfo_shot`, `pos_shot`, `wx_shot`)                                                                                       | `phone_commands.cpp:601-627`                                                      |
| `0x95` | APRS symbol    | `04 95 <table> <symbol>`; table must be `0x2F` (`/`) or `0x5C` (`\`), else ignored                                                                                        | sets symbol id/code (no save)                                                                                                                                                                                                                     | `phone_frame.h:188-196`; `phone_commands.cpp:629-646`                             |
| `0xA0` | text / command | `<len> A0 <text bytes>`, no NUL, `len = 2 + text_len`, text <= 253 B                                                                                                      | text starting with `--` is a command (`commandAction`, Part B); otherwise a `:` is prepended and `sendMessage()` runs (syntax `{dst}text`, limits in Part B). Only one text may be pending: later frames are held until the main loop consumed it | `phone_frame.h:198-210`; `phone_commands.cpp:648-673`; `esp32_main.cpp:5239-5257` |
| `0xF0` | save + reboot  | `02 F0`                                                                                                                                                                   | `save_settings()`, 2 s delay, hard reboot. **No answer, no App Link `bye`** (client sees a TCP drop / 1006)                                                                                                                                       | `phone_commands.cpp:698-719`                                                      |

Notes: floats are IEEE-754 binary32, copied with `memcpy` in native order (little-endian on both platforms; inference from
`phone_frame.h:149,178,182`, the comment calls it "native byte order"). The frame length byte of the 7-byte position frames is 7
(`msg_len`), the decoder only requires `len >= 6` and treats a missing flag as "no save".

Ten inbound types (hello, time, call, wifi, lat, lon, alt, symbol, text, save+reboot).

#### 4.8 What differs between BLE and App Link

| Aspect                                                  | BLE                                           | App Link                                                                                                                                                                    |
| ------------------------------------------------------- | --------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Frame bytes                                             | one notify                                    | one WS binary message, same bytes including trailing pad                                                                                                                    |
| Max node->phone                                         | MTU-3 per notify (oversize cut or split, 2.6) | 257, never cut                                                                                                                                                              |
| Hello PIN                                               | SHA-256 PIN hash checked when `bt_code` set   | login replaces it; hello accepted with or without hash, hash ignored (`phone_commands.cpp:400-404`)                                                                         |
| Hello gate                                              | frames before an accepted hello are dropped   | **no hello gate**: after `ok`, any phone frame is processed even before the hello (`phone_commands.cpp:360`, `applinkSessionUp` only needed for sending)                    |
| Inbound framing                                         | write boundaries; nRF52 may merge writes      | one message = one frame, exact                                                                                                                                              |
| Inbound max                                             | 300 (ESP32) / 250 (nRF52)                     | 300                                                                                                                                                                         |
| Flow control inbound                                    | queue of 5, drops                             | TCP window (engine stops reading while a text is pending, `applink_esp32.cpp:115-119`, `applink_conn.cpp:350-351`)                                                          |
| Numbered frames / replay                                | no                                            | optional (`resume`)                                                                                                                                                         |
| Session keepalive                                       | BLE supervision (4 s requested)               | app heartbeat 15 s / silence 45 s, TCP keepalive (ESP32)                                                                                                                    |
| Back-pressure notices (QRS/QRT/QTA/QRV, `... NOT SENT`) | delivered when BLE is connected               | **not delivered**: the gate is `g_ble_uart_is_connected` (`loop_functions.cpp:4877`), false when the phone owner is App Link (D4)                                           |
| Register frames pushed unsolicited                      | same                                          | same (gated by `isPhoneReady`)                                                                                                                                              |
| BLE debug-gated frames                                  | `bBLEDEBUG` is console only                   | `bAPPLINKDEBUG` is console only                                                                                                                                             |
| Session loss effect                                     | `phoneSessionEnded(PL_BLE)`                   | `phoneSessionEnded(PL_NET)`: same reset (`phone_commands.cpp:293-302`)                                                                                                      |
| Drain retry on full buffer                              | BUSY, up to 5 retries then drop               | BUSY (out buffer 512 B can't take the frame) with same retry cap, but numbered frames in resume mode answer DOWN instead and are never dropped (`applink_conn.cpp:515-522`) |

---

### 5. Session lifecycle

#### 5.1 Ownership and flags

Globals (`src/loop_functions.cpp:924-928`): `g_phoneLink.owner` (NONE/BLE/NET), `isPhoneReady` (hello accepted),
`config_to_phone_prepare` (burst pending), `conffin_sent`, `bAckInfo`. Drain gates (`phone_commands.cpp:147-161,220-234`):

- BLE: `g_ble_uart_is_connected && isPhoneReady == 1`;
- App Link: `applinkSessionUp() && isPhoneReady == 1`;
- no owner: frames wait in the rings.

`phoneSessionEnded(who)` (`phone_commands.cpp:293-302`): if `who` is the owner, owner := NONE, `isPhoneReady=0`,
`config_to_phone_prepare=false`, `conffin_sent=false`, `bAckInfo=false`. It is called by the BLE loop edge
(`esp32_main.cpp:5079-5097`, nRF52 via callbacks `nrf52_ble.cpp:274-292`) and by the App Link `onClosed` hook
(`applink_esp32.cpp:166-183`). **The rings are not cleared** (no caller of `bf_reset` outside the ring module); unread frames
survive into the next session (data ring frames queued while no phone was ready, and any unsent com-ring frames of a
broken burst). Whether that is intended is unverified.

#### 5.2 Hello

`readPhoneCommand` case `PFC_HELLO` (`phone_commands.cpp:382-456`):

1. Authenticate: App Link: always OK. BLE with `bt_code` 1..999999: hash must match (else disconnect requested); BLE with
   `bt_code == 0`: OK.
2. On OK: if src is BLE and App Link owns the phone -> `applinkCloseEx(4409,"takeover",0,"ble",NULL)`; then
   `phoneLinkClaim(src)`; if the previous owner was BLE and src is NET -> `ble_disconnect_requested = true`.
3. `isPhoneReady = 1`, `config_to_phone_prepare = true`, `conffin_sent = false`.

A second hello in the same session re-runs the burst; there is no guard (`:439-453`).

#### 5.3 Config burst after hello

Loop task, once `isPhoneReady == 1 && config_to_phone_prepare` (`esp32_main.cpp:5259-5275`; `nrf52_main.cpp:2286-2300`):

1. Runs each command of `config_cmds[]` through `commandAction(cmd, isPhoneReady, true)`, all in ONE loop pass. Each one appends its
   JSON register(s) to `phoneComRing`.
   - ESP32 (10): `--info --seset --wifiset --nodeset --wx --pos --aprsset --io --tel --analogset` (`esp32_main.cpp:357-358`)
   - nRF52 (9): same without `--analogset` (`nrf52_main.cpp:379-380`).
2. `mhPhoneListStart()` snapshots the MHeard list (last 12 h per the architecture doc, newest first) to be appended later.
3. `config_to_phone_prepare_timer = now`, `config_to_phone_prepare = false`.

Register frame sequence produced (TYP values; contents are Part C), by call order in `command_functions.cpp`:

| Command                    | `TYP` frames, in order                         | Cite                                |
| -------------------------- | ---------------------------------------------- | ----------------------------------- |
| `--info`                   | `I`, `IS1`, `IS2` (only if charge state known) | `:8970,8998,9010`                   |
| `--seset`                  | `SE`, `S1`                                     | `:9478,9500`                        |
| `--wifiset`                | `SW`, `S2`                                     | `:9540,9568`                        |
| `--nodeset`                | `SN`, `SN1`, `SN2`                             | `:9683,9727,9764`                   |
| `--wx`                     | `W`                                            | `:8769`                             |
| `--pos`                    | `G`                                            | `:9622`                             |
| `--aprsset`                | `SA`                                           | `:9825`                             |
| `--io`                     | `IO`                                           | `:8907`                             |
| `--tel`                    | `TM`                                           | `:8741`                             |
| `--analogset` (ESP32 only) | `AN`                                           | `:9794`                             |
| MH list                    | one `MH` per heard station                     | `mh_phone.cpp:315-344`              |
| (end)                      | `CONFFIN`                                      | `:9842`, `esp32_main.cpp:5312-5317` |

Drain schedule (`esp32_main.cpp:5276-5322`, `nrf52_main.cpp:2301-2336`):

- Nothing is drained for 3 s after the burst was queued (`config_to_phone_prepare_timer`, `:5279`).
- Then, every 4th loop pass (`iPhoneState > 3`), exactly one action, in priority order: (1) com ring non-empty -> `sendComToPhone` (one frame);
  (2) else MH list pending -> queue the next MH rows into the com ring; (3) else data ring non-empty -> `sendToPhone` (one frame);
  (4) else `CONFFIN` is queued once. ESP32 additionally spaces com-ring frames >= 300 ms and data-ring frames >= 400 ms
  (`ble_wait`, `:5290,5305`); nRF52 has no such timer in this tree.
- A frame appearing later in the com ring (e.g. an answer to a command) overtakes pending data-ring frames.
- Config burst frames are never numbered (resume). `CONFFIN` is the end marker: after it only live frames arrive.
- Hello gating: `CONFFIN` is emitted only when both rings are empty at that moment, so on a node with a backlog of unread data frames
  it arrives after the backlog, not after the registers.
- Capacity: `phoneComRing` is 3072 B and sized for 12 frames of 245 B (`loop_functions.cpp:861-862`). The burst can contain up to 16
  register frames plus MH rows (the guard `mhComRingWouldEvictUnread` throttles the MH part only, `mh_phone.cpp:269-273`). An
  overflow evicts the oldest UNREAD frame, i.e. the first registers (`byte_fifo.h:25-28`). Actual frame sizes make this
  unlikely but it is not proven; the eviction counter is shown by `--info` (`g_blePhoneStats.evicted`).

Expected duration: >= 3 s + ~0.3-0.4 s per frame on ESP32 (about 8-10 s for 20 frames), unverified on hardware.

#### 5.4 Steady state, flow control, back-pressure

Node -> phone:

- Producers push into rings; evicted unread frames are counted (`blePhonePush`, `ble_phone_drain.h:118-131`).
- The drain peeks, frames, sends, and pops only when the sink says SENT (`ble_phone_drain.h:193-306`). BUSY keeps the frame for the
  next window; on the 6th failed attempt (`fails > BLE_PHONE_MAX_RETRIES`, 5) the frame is dropped and counted; DOWN (no link, notifications off) never
  pops. One frame per window per ring.
- Frames received while no phone is ready are still queued, and for group/`*` text the BLE copy carries flag `0x20` (catch-up) when `isPhoneReady == 0`
  (`lora_functions.cpp:2318-2342`; other RX paths: unverified). Ring capacity bounds the backlog (1024-3072 B data ring).
- `addBLEComToOutBuffer` drops frames when no BLE link, no web server and no App Link owner exist (`loop_functions.cpp:1074-1075`).

Phone -> node:

- A phone text waits in a single buffer; the loop does not read the next phone frame until `sendMessage` ran (`esp32_main.cpp:5226,5239-5257`).
  On App Link the held bytes stay in a 512-byte receive buffer and TCP back-pressures the client (`applink_esp32.cpp:500-519`).
- Back-pressure of the radio TX ring (Q codes): `QRS`, `QRT`, `QTA`, `QRV` notices and the per-message `QRT NOT SENT - <text>` / `QTA NOT SENT - <text>`
  are ordinary `0x40 0x3A` text frames from the node's own callsign, flag `0x20` set, destination = the target of the message that triggered them,
  never transmitted on air (`bp_notice_frame.h:29-51`, `loop_functions.cpp:4830-4843`, `docs/backpressure-protocol.md:75-84,250-267`). Delivery
  is gated on `g_ble_uart_is_connected` (`loop_functions.cpp:4877`): **over App Link they are skipped** (D4). A client therefore cannot rely on
  the notice and the text it typed may vanish silently. `sendMessage()` return values (-1 refused, -2 dropped, -3 invalid) are not sent to the phone.
- A client must never feed such notice text back as a message (node refuses it, `docs/backpressure-protocol.md:320-345`).

#### 5.5 Later register pushes

Register frames are not only a hello thing. With a ready phone session (`isPhoneReady == 1`) any `--` command, from ANY source (phone,
serial console, web, net console), runs with `ble=true` (`command_functions.cpp:1002-1010`; `serial_command_esp32.cpp:175`) and its
handler re-sends the register(s) it changes, unsolicited, into the com ring. Examples verified in code:

| Trigger                                               | Frames pushed                                                                                         |
| ----------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `--settz <rule\|none>`                                | `SN`, `SN1`, `SN2` (via `sendNodeSetting`) then `G` (`command_functions.cpp:1459-1463`)               |
| any `--info`, `--nodeset`, ... query                  | its register frames (Part C)                                                                          |
| `--applink`, `--applink on                            | off`                                                                                                  | one `{"TYP":"AL","ON","IP","PORT","PW","SES"}` frame (`command_functions.cpp:295-305`) |
| IP address change (new DHCP lease) with a ready phone | `--wifiset` again (`SW`, `S2`), at most 1 per second (`esp32_main.cpp:361-371`; `ip_change_notify.h`) |
| `--conffin`                                           | `CONFFIN` (`command_functions.cpp:9837-9845`)                                                         |
| live traffic                                          | data frames (4.2), live `MH` (`mh_phone.cpp:231-247`, at most once per neighbour and minute)          |

Which command emits which register is Part B/C. Settings written over BLE are staged and applied from the main loop (`docs/architecture/11-wire-format.md:1135-1137`, unverified here), so the register may lag the write.

#### 5.6 Disconnect behaviour

- BLE: central disconnects -> `onDisconnect` resets session flags unless App Link owns the phone (`esp32_main.cpp:385-394,442-459`; `ble_session.h:40-54`),
  the loop releases the owner (`:5079-5097`); advertising restarts (2.1). The node never disconnects BLE on its own except for a wrong PIN, an
  App Link hello takeover, BLE switched off, or update pause (`esp32_main.cpp:808-860`).
- App Link: see 3.6-3.9. `onClosed` -> `phoneSessionEnded(PL_NET)`.
- After any end the rings keep their unread frames (5.1), and the next hello starts a fresh burst. The client must re-send the hello on each new
  connection; the node does not remember a session.

#### 5.7 Minimal client recipes

BLE (inference from the code above):

1. Scan for name prefix `MC`; connect; request MTU 255 (or the platform maximum); discover service `6E400001-...`.
2. Subscribe to notifications on `...0003`.
3. Write hello on `...0002` (`04 10 20 30`, or `24 10 20 30` + SHA-256(`"%06u"` PIN) when the node has `--btcode`). One write, wait for the response.
4. Write the time frame `06 20 <uint32 LE>` (optional but expected).
5. Read frames; parse by type (4.6); after ~3 s the config burst starts; `CONFFIN` marks its end.

App Link:

1. (ESP32) browse `_meshcom._tcp`, require TXT `al == on`; store IP, port.
2. TCP connect, send the HTTP upgrade (3.3) with `Sec-WebSocket-Protocol: meshcom-applink.1`; expect 101 (handle 400/426/503).
3. Read `chal`, answer `auth` with the HMAC (3.5); expect `ok` (`mtu`, `caps`, `boot`).
4. Optional: send `resume` (3.10).
5. Send the same hello binary message (`04 10 20 30` is enough), then the time frame; read binary messages as frames; answer `hb` and send something at
   least every 45 s.
6. On close: act per 3.8; `bye.reason` and `bye.back` explain node-initiated closes.

---

### 6. Frame/message type index (counted)

Binary frames: node->phone 6 wire types (`0x40/0x3A`, `0x40/0x21`, `0x40/0x40`, `0x40/0x41`, `0x44`, `0x91` dead) and phone->node 10 types
(`0x10, 0x20, 0x50, 0x55, 0x70, 0x80, 0x90, 0x95, 0xA0, 0xF0`) = **16** (15 live, 1 dead). App Link text control messages: `chal, auth, ok, err, hb, resume, sq, gap, bye` = **9**
(`hb` is used in both directions). Total documented: **25**.

---

### 7. Doc/code disagreements

Corrected 2026-12-11 after an independent code check (11 items).

| #   | Doc statement                                                                                               | Code                                                                                                                                                                                                            | Cite                                                                                      |
| --- | ----------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| D1  | Contract 6: "a successful App Link login closes an active BLE phone link".                                  | Login alone only closes another App Link session (4409 `by:lan`). A BLE central is dropped when the App Link client sends its **hello**.                                                                        | `applink_esp32.cpp:143-164`; `phone_commands.cpp:439-446`                                 |
| D2  | Contract 3.4: config and `--` command answers carry no number and are never replayed.                       | Only com-ring frames (JSON registers) are unnumbered. Text-frame replies to `--` commands (`addBLECommandBack` -> `addBLEOutBuffer`) and live `MH` frames go through the data ring and ARE numbered/replayable. | `loop_functions.cpp:1091-1114,1036-1060`; `phone_commands.cpp:174-180,243`                |
| D3  | Contract 4.2: "The BLE limit of 244 bytes does not apply: frames that BLE cuts arrive whole over App Link". | The 244-char JSON limit and 245-byte com-ring clamp are producer clamps and apply to both transports; only the MTU-induced cut is absent on App Link.                                                           | `command_functions.cpp:249`; `loop_functions.cpp:1077-1081`; `configuration_global.h:664` |
| D4  | Back-pressure doc: notices go to the transport that carried the triggering message.                         | For an App Link-originated message the notice is not delivered (gate on `g_ble_uart_is_connected`); the docs are silent about App Link.                                                                         | `loop_functions.cpp:4877`; `esp32_main.cpp:5248`                                          |
| D5  | Contract 3.1 example `fw` "4.35a.11.21".                                                                    | `fw` = `SOURCE_VERSION+SOURCE_VERSION_SUB` = `4.41a` (no date part).                                                                                                                                            | `applink_esp32.cpp:491`; `configuration_global.h:14-15`                                   |
| D6  | Contract 6 (ESP32): "a second client gets the challenge".                                                   | Two TCP slots in total (including logins in progress); a third gets HTTP 503 at accept. Contract has no 503.                                                                                                    | `applink_esp32.cpp:404-412`                                                               |
| D7  | Contract 7: 4403 = "AppLink disabled or no password set".                                                   | With the feature off or no password the listener is closed (connection refused). 4403 occurs for an empty password at login (`err disabled`) or a password cleared during a session (`bye passwd`).             | `applink_esp32.cpp:352-361`; `applink_conn.cpp:276-282`                                   |
| D8  | Contract 3.2: "app -> node `hb` answer to each node heartbeat".                                             | Not required: any bytes within 45 s keep the session.                                                                                                                                                           | `applink_conn.cpp:442,463`                                                                |
| D9  | Contract 7: 4429 "show wait time".                                                                          | The node sends no remaining time on the wire.                                                                                                                                                                   | `applink_conn.cpp:269-274`                                                                |
| D10 | `docs/architecture/11-wire-format.md:974-988` register table and 4.2 burst list.                            | Burst also produces `IS1`, `IS2`, `SN2` (and `AL` on query); table lists only `I`, `SN1`.                                                                                                                       | `command_functions.cpp:8998,9010,9764,298`                                                |
| D11 | `applink.h:81` comment lists `wifi-change` as a bye reason.                                                 | No code path sends it.                                                                                                                                                                                          | grep `applinkCloseEx` callers                                                             |
| D12 | `configuration_global.h:660-663` comment: `blelen+2` overflows uint8 above 253 JSON chars.                  | Fixed: wire length is computed as uint16.                                                                                                                                                                       | `ble_phone_drain.h:171-175`                                                               |
| D13 | Contract 4.1/2 does not mention masking.                                                                    | Unmasked client frames are rejected with 1002.                                                                                                                                                                  | `applink_ws.cpp:433-440`                                                                  |
| D14 | Contract 4.2: node frames include "the two trailing zero bytes".                                            | Two zero bytes only on `0x44` JSON frames; `0x40`-wrapped frames (data, ack) carry exactly one pad byte after the time tag. (wire-format 4.3 is correct.)                                                       | `ble_phone_frame.h:47-94`; `ble_phone_drain.h:171-177`                                    |

---

### 8. Unverified items and open questions

1. Phone-stack behaviour on oversize notifies (ESP32 sends PDU > MTU-3 as is): inferred from the code comment only (`ble_phone_drain.h:20-27`).
2. Exact write types accepted on nRF52 RX beyond what BLEUart declares (WRITE and WRITE_WO_RESP, `BLEUart.cpp:174`); long-write handling by the SoftDevice is closed source (`docs/nimble-boundary-20261127.md:134`).
3. Whether stale com-ring/data-ring frames of a previous session reaching the next session is intended (no `bf_reset` caller found).
4. Whether the 12-frame ring sizing (`loop_functions.cpp:861`) still holds for the 16-frame ESP32 burst plus MH rows; sizes of individual registers not measured here.
5. Catch-up flag `0x20` is demonstrably set for group/`*` text when `isPhoneReady == 0`; the other RX paths (DM, positions) were not checked individually.
6. Burst timing on hardware (3 s + 0.3-0.4 s per frame on ESP32) is derived from timers only.
7. Float/int byte order of phone->node position frames is "native" in the code; both targets are little-endian by architecture, not asserted in this tree.
8. Behaviour of an iOS client at MTU < 255 (iOS caps the MTU itself): not determinable from the firmware.
9. `ok.caps` on a node whose history callbacks are absent (`["bye","status"]`) cannot occur on the two platforms in this tree; included for completeness.
10. Whether `isPhoneReady` set by an App Link hello while a BLE central stays connected without its own hello can leak frames to the wrong sink: the drain switches on `g_phoneLink.owner`, so no; but the BLE gate (`isPhoneReady == 1 && owner == BLE`) was only read, not exercised.

## Part B: JSON register frames the node sends to the phone

Source of truth: firmware repo `MeshCom-Firmware-DEV-Main`, branch `fork-dev`, HEAD `3af7f2f0` (v4.41a.12.11).
Every `file:line` below refers to that tree. "unverified" marks what I could not confirm from code. All
statements about dates come from `git log -S` on the quoted key (first commit that added the string to the
named file); commit dates are fork-dev commit dates, and several are bulk imports (see section 0.7).

Transports: BLE GATT and App Link (WebSocket) carry the same frames. `addBLEComToOutBuffer()` accepts a frame
only when a BLE UART is connected, the web server is on, or the phone link is owned by App Link
(`src/loop_functions.cpp:1074`). Framing of the transport itself (length byte, auth, hello) is Part A.

### 0. Rules common to every register

#### 0.1 Frame shape

- A register frame is the type byte `0x44` ('D') followed by one JSON object (`src/command_functions.cpp:245-260`,
  `BLE_PHONE_TYPE_JSON 0x44` `src/ble_phone_frame.h:48`; the phone framing passes JSON through unchanged,
  `ble_phone_frame.h:80`). Clients see `D{"TYP":"..."...}`.
- Every register has a string member `TYP` that names it and is always the first member. A client must switch on
  `TYP` and must ignore unknown `TYP` values and unknown keys (the registers grow additively; section 0.6).
- JSON values are serialised by ArduinoJson. Booleans are real `true`/`false` unless a row says `0/1`. Numbers
  are plain JSON numbers. Float formatting (trailing zeros, digits) is ArduinoJson's: unverified, parse as
  doubles.

#### 0.2 Size clamp (244 JSON characters) and what is dropped

- `BLE_JSON_PAYLOAD_MAX = 244` JSON characters (`src/configuration_global.h:664`). Reason: `addBLEComToOutBuffer()`
  clamps at 245 bytes including the type byte (`loop_functions.cpp:1077-1081`); a longer frame would also overflow
  a length field that older code held in a `uint8_t` (comment `configuration_global.h:654-663`, outdated: the length is `uint16_t` now, `ble_phone_drain.h:171-175`). `MAX_MSG_LEN_PHONE-2` (298) in older
  builder comments never binds.
- All registers except MH go through `sendBleJsonRegister()` (`command_functions.cpp:245`), which calls
  `bleJsonFrameFailSoft()` (`src/ble_json_frame.h:42-60`): while the document is longer than 244 characters it
  removes the LAST-INSERTED member that is not `TYP` and re-measures. The result is always complete valid JSON
  but may lack trailing optional keys. Insertion order = the key order in the tables below, so the LAST rows of a
  table are dropped first. MH uses the same function (`src/mh_phone.cpp:222`).
- A client therefore must treat EVERY key (except `TYP`) as optional, even the ones that are always present in
  normal cases.
- Worst-case size per register is in section 17. Registers that can really overflow: `TM` (5 free-text strings),
  `SW`, `S2`, `I`, `SN`, `SN1`, `SE`, `W`.

#### 0.3 Which ring and pacing

- Registers use `addBLEComToOutBuffer()` = the command ring `phoneComRing` (`loop_functions.cpp:1072-1089`). The
  main loop sends one frame from it every 300 ms; the chat/position ring `phoneRing` only when the command ring is
  empty, 400 ms per frame (`src/esp32/esp32_main.cpp:5279-5312`). MH LIVE frames use `addBLEOutBuffer()` (chat
  ring), the MH LIST at connect uses the command ring (`mh_phone.cpp:246` vs `:337`).
- When `isPhoneReady != 1` the loop sends nothing.

#### 0.4 When registers are sent

1. Config burst after a successful hello/auth (`phone_commands.cpp:446-451` sets `config_to_phone_prepare`,
   `isPhoneReady = 1`): the node runs these commands in this order (`esp32_main.cpp:358`, `:5261-5266`):
   `--info`, `--seset`, `--wifiset`, `--nodeset`, `--wx`, `--pos`, `--aprsset`, `--io`, `--tel`, `--analogset`.
   Result order of frames: `I`, `IS1`, [`IS2`], `SE`, `S1`, `SW`, `S2`, `SN`, `SN1`, `SN2`, `W`, `G`, `SA`, `IO`,
   `TM`, [`AN`]. nRF52 omits `--analogset` (9 commands, `src/nrf52/nrf52_main.cpp:379-380`). Then the MH list
   (`mhPhoneListStart()` `esp32_main.cpp:5270`), then, once both rings are empty and 3 s have passed, `CONFFIN`
   exactly once (`esp32_main.cpp:5279-5316`).
2. On request: the phone sends the text command (table in section 0.5); the answer is the register frame(s).
3. On change: a setting command that changes state answers with the register of its class (section 0.5).
4. Spontaneous: `AN` (ADC tick), `W` (after a phone position), `SW`+`S2` (node IP changed), `MH` (live).
5. Frames are NOT gated on the `ble` flag for `SE`, `S1`, `SW`, `S2`, `SN`, `SN1`, `SN2`, `AN`, `SA`, `G`,
   `CONFFIN` (they are queued whenever a phone/web/App Link session exists); `TM`, `W`, `IO`, `I`, `IS1`, `IS2`
   are built only when `ble` is true, i.e. `isPhoneReady == 1` regardless of the command's source (`if(ble)`: `command_functions.cpp:8738`, `8764`, `8873`,
   `8960`; `ble` is set at `:1002-1007`). A console/serial `--nodeset` still pushes SN/SN1/SN2, and a serial `--info` still pushes `I` to a connected phone.

#### 0.5 Query command to register(s) (similar to the EXTUDP `reg` table, `src/ext_reg.h:48-53`, but that table lacks `AL`, which this one includes)

| Command                            | Answer frames                                  | Builder                                                       |
| ---------------------------------- | ---------------------------------------------- | ------------------------------------------------------------- |
| `--info`                           | `I`, `IS1`, `IS2` (only if charge state known) | `command_functions.cpp:8958-9021`                             |
| `--seset`                          | `SE`, `S1`                                     | `:9467-9531`                                                  |
| `--wifiset`                        | `SW`, `S2`                                     | `:9536-9580`                                                  |
| `--nodeset`                        | `SN`, `SN1`, `SN2`                             | `sendNodeSetting()` `:9645-9786`                              |
| `--analogset`                      | `AN` (not on RAK4630)                          | `sendAnalogSetting()` `:9788-9810`                            |
| `--aprsset`                        | `SA`                                           | `sendAPRSset()` `:9815-9832`; dispatch `:8606-8611`           |
| `--wx` / `--weather`               | `W`                                            | `:8762-8805`; dispatch `:4754`                                |
| `--pos`                            | `G`                                            | `sendGpsJson()` `:9615-9640`; `bPos` `:9444`                  |
| `--io`                             | `IO`                                           | `:8871-8915`; dispatch `:5767`                                |
| `--tel`                            | `TM`                                           | `:8736-8758`; dispatch `:8729`                                |
| `--conffin`                        | `CONFFIN`                                      | `sendConfigFinish()` `:9837`; dispatch `:8612-8617`           |
| `--applink` (and `applink on/off`) | `AL`                                           | `sendApplinkJson()` `:295`; callers `:3913`, `:3933`, `:3947` |

Change-triggered answers (toggle table, `command_functions.cpp:1340-1385`): a toggle row with dirty class
`NODE` answers with `SN`+`SN1`+`SN2`, `SENS` with `SE`+`S1`, `ANALOG` with `AN`, `WIFI` with `SW`+`S2`
(`TG_DIRTY_*`, `:1360-1366`). Rows with `TG_BLE_ECHO` also echo the command text (section 18). `--utcoff` and
`--settz` answer with `SN`..`SN2` + `G` (`:1415-1417`, `:1461-1463`).

Failure behaviour: a refused or out-of-range value usually produces NO register frame (only serial text); the
app should re-query (`--nodeset`, `--seset`, ...) after a few seconds (as stated in
`docs/app-handoff-ble-led-wind-20261202.md:69-71`, `:77-79`).

#### 0.6 Telling old firmware from new

- `I.FWVER` is `"%-4.4s %-1.1s"` of `SOURCE_VERSION "4.41"` and `SOURCE_VERSION_SUB "a"`, i.e. `"4.41 a"`
  (`command_functions.cpp:8963-8964`, `configuration_global.h:14-15`). It does NOT carry the date/patch part
  of v4.41a.12.11. The reliable discriminator is key presence (feature detection), see section 16 for the
  commit/date table and `IS1.BDATE` (build date, since 2026-09-25) for a coarse build age.
- Absent key = older firmware or feature not in this build/board. Never treat absent as 0/false.

#### 0.7 Date caveats

Several fork-dev commits are bulk imports: `6966c527` (2026-10-01, "neo: firmware-only delta of the DK5EN fork,
version 4.40a"), `2e874921` (2026-09-01, "Firmware-only-Schnitt fuer Upstream-PR") and `e5f21e43` (2026-12-05
"Bulk-PR"). A key first seen in such a commit may be older in the DK5EN fork. Treat the date as "not later than".

#### 0.8 Secrets

`I.BPIN` (BLE pairing code) and `SN1.WSPWD` (web GUI password) are sent in clear text on the phone link
(`command_functions.cpp:8987`, `9731`). `SW` never sends the WLAN password (`"PW"` lines are commented out,
`:9547-9551`). EXTUDP register queries filter secrets by key name (`ext_reg.h`, `extRegKeyIsSecret()`); that does
not apply to the phone link.

---

### 1. `I` info (TYP "I")

Builder `command_functions.cpp:8958-8992` (TYP at `:8970`). Sent: config burst (`--info`), on `--info` from the
phone, and after commands that set `bInfo` (e.g. `--maxv`, `--bleshort`, `--blelong`, `--setboostedgain`,
`--btcode`: `:4288`, `:4309`, `:4698`, `:5968`, `:8565`). Not periodic.
Size: worst about 252, typical about 219 (my estimate: 17 keys; the old FWDATE incident,
`docs/issue-ble-i-register-mtu-20260828.md`, is why build date moved to `IS1`). When over 244 the last keys drop
first: `BPIN`, then `BOOST`, `CTRY`, `GCB5`...

| Key        | Type   | Unit / range / encoding                                    | Meaning                                 | Set by (see Part C)                       |
| ---------- | ------ | ---------------------------------------------------------- | --------------------------------------- | ----------------------------------------- |
| FWVER      | string | `"4.41 a"` (major.minor, space, sub letter)                | firmware version, no date/patch         | firmware build                            |
| CALL       | string | up to 9 chars (`char[10]`), e.g. `DK5EN-99`                | node call sign incl. SSID               | `--setcall` `:4900`                       |
| ID         | uint32 | `_GW_ID`, 32-bit node id as decimal number                 | node id (basis of msg_id upper 22 bits) | derived                                   |
| HWID       | int    | `BOARD_HARDWARE` board id                                  | hardware model id                       | build                                     |
| MAXV       | float  | volts                                                      | battery voltage that counts as 100 %    | `--maxv` `:1565`                          |
| BLE        | string | `"long"` or `"short"`                                      | BLE advertising name length             | `--bleshort`/`--blelong` `:2843`/`:2863`  |
| BATP       | int    | percent 0..100                                             | battery percent                         | measured                                  |
| BATV       | number | volts (`global_batt` mV / 1000)                            | battery voltage                         | measured                                  |
| GCB0..GCB5 | int    | group number, 0 = slot unused, accepted 0..99999 (`:8548`) | six configured group call-back slots    | `--setgrc` `:8531`                        |
| CTRY       | string | country code, 2-3 chars (`getCountry()`)                   | node country                            | `--setctry` `:5938`                       |
| BOOST      | bool   | true/false                                                 | LoRa boosted RX gain                    | `--setboostedgain on/off` `:4276`/`:4297` |
| BPIN       | int    | 0..999999 (`bt_code`); 0 = not set (`:4667`)               | BLE pairing PIN, CLEAR TEXT             | `--btcode` `:4657`                        |

Key history: `FWVER`/`CALL`/... old; `BOOST` `54e7149f` 2025-01-22; `BPIN` `bf05f9de` 2026-05-01.

### 2. `IS1` second info (TYP "IS1")

Builder `:8996-9003`. Sent right after `I`, same trigger (burst, `--info`). Size about 39. Added `38441f08`
2026-09-25 (replaces the former FWDATE key in `I`).

| Key   | Type   | Encoding                                                                   | Meaning                                                        |
| ----- | ------ | -------------------------------------------------------------------------- | -------------------------------------------------------------- |
| BDATE | string | `"YYYYMMDD-HHMMSS"` from `__DATE__/__TIME__` (`getBuildDate()` `:318-345`) | firmware build timestamp (compile time, node tool-chain clock) |

### 3. `IS2` charge state (TYP "IS2")

Builder `:9005-9020`. Sent after `IS1`, ONLY when `global_batt_charge.state != BCS_UNKNOWN` (`:9008-9010`; boards without PMU
never send it). Added `259590b2` 2026-11-02 (BAT-04). Size about 47.

| Key   | Type   | Encoding                                                                                                                                      | Meaning         |
| ----- | ------ | --------------------------------------------------------------------------------------------------------------------------------------------- | --------------- |
| CHG   | string | one of `"no battery"`, `"charging"`, `"full"`, `"discharging"` (`src/batt_charge.h:79-89`; `"unknown"` is never sent, IS2 is skipped instead) | charge state    |
| CHGMA | int    | signed mA, + into the battery, - out of it; key absent when current not measurable (`ma_valid`)                                               | battery current |

### 4. `SE` sensor settings, part 1 (TYP "SE")

Builder `:9467-9497` (TYP `:9478`). Sent: burst (`--seset`), on `--seset`, on any `TG_DIRTY_SENS` toggle (`--bme`,
`--680`, `--811`, `--uv`, `--wind`, `--aht20`, `--sht21`, `--lps33`, `--softser`, `--onewire`, `--ina226`...).
Always answered together with `S1`. Size: worst 241 of 244 (comment `:9516`), typical about 222. All 17 keys always
emitted (no `#if`), values bool unless noted. `xxF` keys mean "found/healthy on the bus", not "switched on".

| Key     | Type | Meaning                                                            | Set by                                   |
| ------- | ---- | ------------------------------------------------------------------ | ---------------------------------------- |
| BME     | bool | BME280 switched on (`bBMEON`)                                      | `--bme on` `:2923` / `--bmx off` `:3032` |
| BMP     | bool | BMP280 switched on                                                 | `--bmp on` `:2892` / `--bmp off`         |
| BMP3    | bool | BMP390 switched on                                                 | `--390 on` `:3007` / `--390 off` `:736`  |
| BMP3F   | bool | BMP390 found                                                       | read-only                                |
| AHT     | bool | AHT20 switched on                                                  | `--aht20 on/off` `:825`                  |
| AHTF    | bool | AHT20 found                                                        | read-only                                |
| BMXF    | bool | any BMx280 found                                                   | read-only                                |
| 680     | bool | BME680 switched on                                                 | `--680 on` `:2954` / `--680 off` `:737`  |
| 680F    | bool | BME680 found                                                       | read-only                                |
| 811     | bool | CCS811 switched on                                                 | `--811 on` `:2983` / `--811 off` `:738`  |
| 811F    | bool | CCS811 found                                                       | read-only                                |
| SS      | bool | soft-serial reader on                                              | `--softser on/off` `:839`                |
| LPS33   | bool | LPS33 pressure sensor on                                           | `--lps33 on/off` `:833`                  |
| OW      | bool | 1-Wire sensor on                                                   | `--onewire on/off` `:3454`/`:3480`       |
| OWPIN   | int  | 1-Wire GPIO (config range 0..99)                                   | `--onewire gpio <n>` `:3499`             |
| OWF     | bool | 1-Wire device found                                                | read-only                                |
| USERPIN | int  | user button GPIO (`node_button_pin`, or board `BUTTON_PIN` when 0) | `--button gpio <n>` `:2374`              |

Key history: `BME BMP BMP3? ... OWPIN USERPIN LPS33` `ae20661d`/`3fafe96d` 2024-02-04/2025-01-15; `BMP3` `6214eb0d`
2025-05-05; `BMP3F`,`AHT`,`AHTF` `1afefe27` 2025-07-13; `OWF` `3f1687b6` 2025-03-25; `680`/`811`/`SS` 2024.

### 5. `S1` sensor settings, part 2 (TYP "S1")

Builder `:9498-9531` (TYP `:9500`). Sent with `SE`. Key presence depends on the build (`#if`): see "Present when".
Size: 199 without WINDC, 219 with (comment `:9516-9518`), my estimate worst about 204-220. Added `ae33c167` 2025-07-22
(register itself).

| Key    | Type  | Encoding / range                                   | Meaning                                                 | Present when    | Set by                               |
| ------ | ----- | -------------------------------------------------- | ------------------------------------------------------- | --------------- | ------------------------------------ |
| INA226 | bool  | `ina226_found`                                     | INA226 chip found (duplicate of `226F`)                 | `ENABLE_INA226` | read-only                            |
| SHUNT  | float | ohms (`--shunt 9.999`, config 0..10)               | INA226 shunt resistor                                   | `ENABLE_INA226` | `--shunt` `:2592`                    |
| IMAX   | float | amps (config 0..1000)                              | INA226 max expected current                             | `ENABLE_INA226` | `--imax` `:2629`                     |
| SAMP   | int   | 0..15                                              | INA226 averaging sample setting                         | `ENABLE_INA226` | `--isamp` `:2660`                    |
| SHT    | bool  | `bSHT21ON`                                         | SHT21 switched on                                       | always          | `--sht21 on/off` `:829`              |
| SHTF   | bool  | `sht21_found`                                      | SHT21 found                                             | always          | read-only                            |
| 226    | bool  | `bINA226ON`                                        | INA226 switched on                                      | `ENABLE_INA226` | `--ina226 on/off` `:796`             |
| 226F   | bool  | `ina226_found`                                     | INA226 found                                            | `ENABLE_INA226` | read-only                            |
| 226TX  | bool  | `node_inatx`                                       | INA226 values go in the position frame                  | `ENABLE_INA226` | `--ina226 tx on/off` `:5018`/`:5028` |
| UV     | bool  | `bUVON`                                            | UV sensor (LTR390) switched on                          | `ESP32`         | `--uv on/off` `:817`                 |
| UVF    | bool  | `ltr390_found`; `false` when build has no LTR390   | UV sensor found                                         | `ESP32`         | read-only                            |
| WIND   | bool  | `bWINDON`                                          | anemometer switched on (switch, not the measured speed) | `ESP32`         | `--wind on/off` `:821`               |
| WINDP  | int   | GPIO 0..48, 0 = not set                            | anemometer pin                                          | `ESP32`         | `--windpin` `:3181`                  |
| WINDC  | float | km/h per Hz of reed pulses, 0.1..100 (default 2.4) | anemometer calibration                                  | `ESP32`         | `--windcal` `:3226`                  |

nRF52 builds send none of `UV UVF WIND WINDP WINDC`. ESP32 boards whose build lacks anemometer support still
send `WIND/WINDP/WINDC` but reject the commands (`docs/app-handoff-ble-led-wind-20261202.md:82-85`).
Key history: `SHT SHTF` `6911821e` 2025-09-04; `226F` `6cc92828` 2026-01-21; `UV UVF WIND WINDP` `a2344886`
2026-11-02; `WINDC` `2bb60493` 2026-12-02; `226TX` `53e4e853` 2026-12-05; `SHUNT/IMAX/SAMP` `382b0ed8`/`e0ee55a4` 2025-07.

### 6. `SW` WiFi settings (TYP "SW")

Builder `:9536-9565` (TYP `:9540`). Sent: burst (`--wifiset`), on `--wifiset`, on `TG_DIRTY_WIFI` changes
(`--setssid`, `--setpwd`, `--wifiap`, `--extudp`, ...), and spontaneously when the node IP changes
(`ipChangeNotifyTick()` `esp32_main.cpp:364-371`, at most 1/s, only while `isPhoneReady == 1`;
`udp_functions.cpp:1319`). Size: worst about 271 (all four 39-char IP strings), typical about 175; `AL`/`ALPW`
are dropped first, then `SUB`... Always followed by `S2`.

| Key  | Type    | Encoding                                                                      | Meaning                                            | Set by                                                 |
| ---- | ------- | ----------------------------------------------------------------------------- | -------------------------------------------------- | ------------------------------------------------------ |
| SSID | string  | station SSID (`node_ssid`, up to 32); in AP mode the BLE/AP name (`cBLEName`) | WLAN name                                          | `--setssid` `:5372`; `--wifiap on/off` `:5476`/`:5502` |
| IP   | string  | dotted quad or empty, `char[40]`                                              | current IP                                         | DHCP / own IP                                          |
| GW   | string  | same                                                                          | gateway address                                    |                                                        |
| AP   | bool    | `bWIFIAP`                                                                     | node is an access point                            | `--wifiap`                                             |
| DNS  | string  | same                                                                          | DNS address                                        |                                                        |
| SUB  | string  | same                                                                          | subnet mask                                        |                                                        |
| AL   | int 0/1 | `bAPPLINK`                                                                    | App Link enabled; only when `HAS_APPLINK`          | `--applink on/off` `:3892`/`:3918`                     |
| ALPW | int 0/1 | 1 = an App Link password is set (non-empty `node_passwd`)                     | App Link password present; only when `HAS_APPLINK` | `--passwd` `:4622`                                     |

The WLAN password is never sent. `AL`/`ALPW` added `8b2ef2b6` 2026-12-05.

### 7. `S2` WiFi/ExtUDP settings (TYP "S2")

Builder `:9566-9580` (TYP `:9568`). Sent with `SW`. Added `770131c9` 2025-11-15 (register). Size worst about 243
(four 19-char own-network strings plus two 39-char strings), typical lower.

| Key    | Type   | Encoding                              | Meaning                                | Set by                            |
| ------ | ------ | ------------------------------------- | -------------------------------------- | --------------------------------- |
| OWNIP  | string | static IP, `char[20]`, empty = DHCP   | own (static) IP                        | `--setownip` `:5533`              |
| OWNGW  | string | same                                  | own gateway                            | `--setowngw` `:5580`              |
| OWNMS  | string | same                                  | own netmask                            | `--setownms` `:5598`              |
| OWNDNS | string | same                                  | own DNS (`3cdd04ed` 2025-10-11)        | `--setowndns` `:5552`             |
| OWNNTP | string | host name, `char[40]`                 | own NTP server (`c8057184` 2026-02-24) | `--setownntp` `:5617`             |
| EUDP   | bool   | `bEXTUDP`                             | Extern-UDP output enabled              | `--extudp on/off` `:4068`, `:751` |
| EUDPIP | string | target IP, `char[40]`                 | Extern-UDP target address              | `--extudpip` `:4101`              |
| TXPOW  | int    | WiFi TX power, dBm 2..20 (default 15) | WiFi transmit power                    | `--wifitxpower` `:5985`           |

### 8. `SN` node settings, part 1 (TYP "SN")

Builder `sendNodeSetting()` `:9645-9708` (TYP `:9683`). Sent: burst (`--nodeset`), on `--nodeset`, after about
40 setting commands (every `TG_DIRTY_NODE` toggle, `--via`, `--board led`, `--utcoff`, `--settz`, `--txpower`...). Always
followed by `SN1` and `SN2`. Size: typical 228 (`docs/plan-ble-sn2-01-20261205.md:15`), worst 252 JSON
bytes (plan `:15-17`): `GWS` (the last key) is dropped first. `WSPWD` and `ASYM` were moved to `SN1` on
2026-09-25 (`31ef8648`); a client may meet them in `SN` on older firmware.

| Key       | Type   | Unit / encoding                                                                                   | Meaning                                                      | Set by                                |
| --------- | ------ | ------------------------------------------------------------------------------------------------- | ------------------------------------------------------------ | ------------------------------------- |
| GW        | bool   |                                                                                                   | gateway mode on                                              | `--gateway on/off` `:742`             |
| WS        | bool   |                                                                                                   | web server on                                                | `--webserver on/off` `:3952`, `:748`  |
| DISP      | bool   | true = display switched OFF (`bDisplayOff`, name is inverted)                                     | display state                                                | `--display on/off` `:2174`/`:2201`    |
| BTN       | bool   |                                                                                                   | user button enabled                                          | `--button on/off` `:733`              |
| MSH       | bool   |                                                                                                   | mesh (relay) enabled                                         | `--mesh on/off` `:749`                |
| GPS       | bool   |                                                                                                   | GPS enabled                                                  | `--gps on/off` `:809`, `:2757`        |
| TRACK     | bool   |                                                                                                   | display track mode / tracking                                | `--track on/off` `:2710`/`:2736`      |
| UTCOF     | float  | hours, -12..14 (`:1393`)                                                                          | fixed UTC offset; derived from `TZ` when a POSIX rule is set | `--utcoff` `:1390`, `--settz` `:1424` |
| TXP       | int    | dBm; the unset sentinel -20 is normalised (`resolve_tx_power`)                                    | LoRa TX power                                                | `--txpower` `:6816`                   |
| MQRG      | float  | MHz (stored Hz on RAK/T114/T-Echo, converted by `radioFreqStoredToMhz`)                           | LoRa frequency                                               | `--txfreq` `:6847`                    |
| MSF       | int    | spreading factor 6..12                                                                            | LoRa SF                                                      | `--txsf` `:6923`                      |
| MCR       | int    | coding-rate DENOMINATOR 5..8 (4/5..4/8), index forms mapped by `getCR()` (`lora_setchip.cpp:145`) | LoRa CR                                                      | `--txcr` `:6952`                      |
| MBW       | float  | kHz, 125/250/500 (index 0/1/2 mapped by `getBW()` `lora_setchip.cpp:115`)                         | LoRa bandwidth                                               | `--txbw` `:6888`                      |
| GWNPOS    | bool   | `bGATEWAY_NOPOS`                                                                                  | gateway does not forward positions                           | `--gateway pos/nopos` `:3629`/`:3645` |
| NOALL     | bool   | `bNoMSGtoALL`                                                                                     | suppress messages to `*`/ALL                                 | `--nomsgall on/off` `:735`/`:739`     |
| NOPMOTHER | bool   | `node_sset3 & 0x8000`                                                                             | do not show DMs for other stations                           | `--nopmother on/off` `:740`/`:741`    |
| BLED      | bool   | ABSENT when the board has no board LED                                                            | board LED on (flash or steady)                               | `--board led on                       | steady | off` `:804-806` |
| CHGLED    | bool   | ABSENT when no PMU charge LED; true = follows charging                                            | charge LED setting                                           | `--charge led on/off` `:800-801`      |
| GWS       | string | 2-3 char country/server code (`node_gwsrv`, `char[3]`)                                            | gateway server selection                                     | `--gateway srv <cc>` `:3702`          |

Key history: `MBW` etc. 2024-02-04; `GWNPOS` `401bd140` 2025-01-12; `NOALL` `c2b8769c` 2025-01-28; `BLED`
`6ca6100c` 2025-05-13; `GWS` `9b00cbab` 2026-01-27; `NOPMOTHER` `2e874921` 2026-09-01; `CHGLED` `e31c31e1`
2026-10-11. Duplicated in `SN2`: `GWS`, `BLED`, `CHGLED` (section 10).

### 9. `SN1` node settings, part 2 (TYP "SN1")

Builder `:9712-9755` (TYP `:9727`). Created `31ef8648` 2026-09-25 (one day earlier, `d93c05a0` 2026-09-24, the same
data went out as a short-lived "SV" JSON that no longer exists). Sent with `SN`. Size: typical about 215, worst
without `LEDNF` 252 (so `BLEDS` and `LEDNF` are dropped when `VIACALL` 39 + `WSPWD` 19 + `TZ` 39 are all near
maximum, comments `:9715-9722`, `:9745-9753`). Keys marked "build" are absent when the build lacks the feature.

| Key     | Type   | Encoding                                                                                            | Meaning                        | Present when                  | Set by                                            |
| ------- | ------ | --------------------------------------------------------------------------------------------------- | ------------------------------ | ----------------------------- | ------------------------------------------------- |
| VIA     | bool   | `bVIA`                                                                                              | add-via path feature on        | always                        | `--via on/off` `:781`/`:782`                      |
| VIACALL | string | up to 39 chars, may be empty                                                                        | via call(s)                    | always                        | `--via <call>` `:4246`                            |
| WSPWD   | string | up to 19 chars, CLEAR TEXT, empty = none                                                            | web GUI password               | always                        | `--webpwd` `:3985`                                |
| ASYM    | bool   | `bGPSAutosymbol`                                                                                    | automatic APRS symbol from GPS | always                        | `--gps autosymbol` / `fixsymbol` `:2786`/`:2802`  |
| TZ      | string | POSIX TZ rule up to 39 chars, e.g. `CET-1CEST,M3.5.0,M10.5.0/3`; empty = fixed `UTCOF`              | node time-zone rule (TZ-01)    | always                        | `--settz` `:1424`; `--utcoff` CLEARS it (`:1405`) |
| MHOP    | int    | text hop limit 1..6 (`maxhop.h:19-20`); 0 = default/unset (flash default 0)                         | max hops for text messages     | always                        | `--maxhop` `:6014`                                |
| MTU     | int    | 1280..1500 (default 1280)                                                                           | Ethernet/WiFi MTU              | always                        | `--mtu`/`--ethmtu` `:5332`                        |
| VOLT    | bool   | true = display shows battery voltage, false = percent                                               | battery display mode           | always                        | `--volt`/`--proz` `:1624`/`:1642`                 |
| MWAKE   | bool   | true = a message wakes an off display                                                               | message wake                   | always                        | `--msgwake on/off` `:771`/`:772`                  |
| BEEP    | bool   | only on Heltec T114 (`BOARD_HELTEC_T114`)                                                           | beeper master switch           | T114 only                     | `--beep on/off` `:5059`/`:5074`                   |
| NCON    | bool   | `bNETCONSOLE`                                                                                       | TCP net console on             | `#ifndef DISABLE_NET_CONSOLE` | `--netconsole on/off` `:3746`/`:3760`             |
| KISS    | int    | bitmask: 1 on, 2 TX, 4 RxMeta, 8 Auth                                                               | KISS/TCP state                 | ESP32 and `!DISABLE_KISS_TCP` | `--kiss on                                        | off            | tx  | meta | auth` `:3783-3872` |
| BLEDS   | bool   | true = steady, false = flash; meaningful only while `SN.BLED` is true; ABSENT with no board LED     | board LED mode                 | board LED fitted              | `--board led steady                               | on` `:804-806` |
| LEDNF   | string | comma list of LEDs NOT fitted: `"BLED"`, `"CHGLED"` or `"BLED,CHGLED"`; key absent when both fitted | explains missing BLED/CHGLED   | any LED missing               | read-only (`ledNotFittedList` `board_led.h:124`)  |

Key history: `WSPWD`/`ASYM` in SN1 `f73cbf9e` 2026-09-25 (originally SN, `6ddc221e` 2025-01-22 / `0e6fcb23`
2026-04-08); `VIACALL` 2026-09-24; `TZ` `bcf8f083` 2026-10-04; `LEDNF` `55ad3b42` 2026-10-18; `MHOP MTU VOLT NCON KISS`
`41a49fac` 2026-10-25; `MWAKE` `e77683da` 2026-11-24; `BEEP` `85dbbe9e` 2026-11-29; `BLEDS` `2bb60493` 2026-12-02.
The app contract for the LED keys is `docs/app-handoff-ble-led-wind-20261202.md:58-71`.

### 10. `SN2` node settings, part 3 (TYP "SN2")

Builder `:9757-9786` (TYP `:9764`). Added `53e4e853` 2026-12-05 (BLE-SN-01 phase A). Sent immediately after `SN1`
from the same call (every path that answers with SN/SN1). Size about 124 worst (plan P4: 111 + `BEEP` 13), fits.
Phase A duplicates the keys: `GWS`, `BLED`, `CHGLED`, `BLEDS`, `LEDNF`, `NCON`, `KISS` also stay in SN/SN1. Plan P3
rule for clients: if an `SN2` arrived in the same burst, take these keys from `SN2`, else from `SN`/`SN1`
(older firmware). Same value expressions and guards as in SN/SN1.

| Key    | Type   | Encoding                          | Present when                                            |
| ------ | ------ | --------------------------------- | ------------------------------------------------------- |
| GWS    | string | as `SN.GWS`                       | always                                                  |
| BLED   | bool   | as `SN.BLED`                      | board LED fitted                                        |
| CHGLED | bool   | as `SN.CHGLED`                    | charge LED fitted                                       |
| BLEDS  | bool   | as `SN1.BLEDS` (true = steady)    | board LED fitted                                        |
| LEDNF  | string | as `SN1.LEDNF`                    | any LED not fitted                                      |
| NCON   | bool   | as `SN1.NCON`                     | `!DISABLE_NET_CONSOLE`                                  |
| KISS   | int    | as `SN1.KISS` bitmask             | ESP32 and `!DISABLE_KISS_TCP`                           |
| BEEP   | bool   | `node_beep`, beeper master switch | T114, or ESP32 except T-Deck/T-Deck Plus (`:9779-9781`) |

`BEEP` in `SN2` is on more boards than in `SN1` (T114 only). Pins, LED, polarity and emergency group of the beeper
are NOT on BLE (plan S3, `plan-ble-sn2-01-20261205.md:30`, and `:66-68`). Phase B (removing the duplicates from
`SN`/`SN1`) is not done in this tree.

### 11. `G` position (TYP "G")

Builder `sendGpsJson()` `:9615-9640` (TYP `:9622`). Sent: burst (`--pos`), on `--pos`, after `--utcoff`/`--settz`
(`:1416`, `:1462`), and once more when the phone's position arrives (`pos_shot` set by the ALT frame,
`phone_commands.cpp:610-618`, run at `esp32_main.cpp:5550`). The node also prints `GPS<...>` to serial. Size about 176.
Added with the register `8c7b50da` 2023-12-13 (all keys).

| Key  | Type   | Unit / encoding                                                                                                 | Meaning                                             |
| ---- | ------ | --------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| LAT  | double | signed decimal degrees (S negative) from `node_lat` + `node_lat_c`                                              | own latitude                                        |
| LON  | double | signed decimal degrees (W negative)                                                                             | own longitude                                       |
| ALT  | int    | metres                                                                                                          | own altitude (`--setalt` `:5721`)                   |
| SAT  | int    | satellite count                                                                                                 | GPS satellites                                      |
| SFIX | bool   |                                                                                                                 | GPS has a fix                                       |
| HDOP | int    | HDOP truncated to an integer (`(int)fposinfo_hdop`)                                                             | GPS dilution of precision                           |
| RATE | int    | seconds (`posinfo_interval`)                                                                                    | current beacon interval                             |
| NEXT | int    | seconds until next beacon, clamped at 0 (`posinfoNextSeconds` `posinfo_next.h:7`)                               | countdown                                           |
| DIST | double | metres since last beacon position (`posinfo_distance`, console shows `m`)                                       | distance moved                                      |
| DIRn | int    | degrees, current heading (`posinfo_direction`)                                                                  | heading now                                         |
| DIRo | int    | degrees, last beacon heading                                                                                    | previous heading                                    |
| DATE | string | `"YYYY-MM-DD HH:MM:SS"` node LOCAL time (`getDateString()` + `getTimeString()`, `loop_functions.cpp:4191-4205`) | node clock; note: not UTC, and zeros when never set |

Setters: `--setlat` `:5695`, `--setlon` `:5708`, `--postime` `:1598` (position interval), `--track`.
The node's position is also written by the phone (PFC lat/lon/alt frames, Part A).

### 12. `W` weather (TYP "W")

Builder `:8762-8805` (TYP `:8769`). Sent: burst (`--wx`), on `--wx`/`--weather` from the phone, and unsolicited
when the phone has pushed a position (`wx_shot`, set at `phone_commands.cpp:618`, consumed in the sensor loops
`esp32_main.cpp:5802`, `:5913`, `:5942`, `loop_actions_esp32.cpp:254`, nRF52 `nrf52_main.cpp:2660`, `loop_actions_nrf52.cpp:149`).
I found no other unsolicited sender (the hand-off doc says the node also sends W with its periodic weather
update, `docs/app-handoff-ble-led-wind-20261202.md:22-23`: unverified in code). Size typical about 139-214
(comment `:8790`), worst-case budgeted <= 244. The first 14 keys are always present (0 when no sensor); `UVI`,
`WSPD`, `WGST` are present only with a value.

| Key    | Type   | Unit / encoding                                                                          | Meaning                                                                     |
| ------ | ------ | ---------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| TEMP   | float  | degrees C (`node_temp`)                                                                  | main temperature                                                            |
| TOFFI  | float  | degrees C, -50..50                                                                       | offset applied to indoor temperature; set by `--tempoff in <x>` (`:4705`)   |
| TOUT   | float  | degrees C (`node_temp2`)                                                                 | second/outdoor temperature                                                  |
| TOFFO  | float  | degrees C, -50..50                                                                       | offset applied to outdoor temperature; set by `--tempoff out <x>` (`:4727`) |
| HUM    | float  | % relative humidity                                                                      | humidity                                                                    |
| PRES   | float  | hPa station pressure                                                                     | pressure                                                                    |
| QNH    | float  | hPa, sea-level pressure (`node_press_asl`)                                               | QNH                                                                         |
| ALT    | number | metres (`node_press_alt`)                                                                | altitude derived from pressure                                              |
| GAS    | float  | gas resistance (BME680, `node_gas_res`; unit unverified)                                 | VOC resistance                                                              |
| CO2    | number | ppm (`node_co2`, CCS811 eCO2)                                                            | eCO2                                                                        |
| VBUS   | float  | volts                                                                                    | INA226 bus voltage                                                          |
| VSHUNT | float  | volts (unverified scaling)                                                               | INA226 shunt voltage                                                        |
| VAMP   | float  | amps (`node_vcurrent`)                                                                   | INA226 current                                                              |
| VPOW   | float  | watts (`node_vpower`)                                                                    | INA226 power                                                                |
| UVI    | number | UV index, mean since last telemetry frame, one decimal; ABSENT when sensor off/no sample | UV index (`ENABLE_LTR390`)                                                  |
| WSPD   | number | km/h, mean since last telemetry frame, one decimal; ABSENT when anemometer off           | wind speed (`ENABLE_WIND`)                                                  |
| WGST   | number | km/h, highest 3 s mean since last telemetry frame; needs 3 samples, can lag `WSPD`       | gust (`ENABLE_WIND`)                                                        |

A missing `UVI`/`WSPD`/`WGST` means "no value", not 0. Right after the node sends telemetry the windows restart,
so the keys may briefly vanish (hand-off doc `:93-94`). Key history: `TEMP..QNH,ALT` 2024; `VBUS..VPOW`
`cdda5d34` 2025-04-01; `UVI WSPD WGST` `2bb60493` 2026-12-02.

### 13. `IO` MCP23017 I/O (TYP "IO")

Builder `:8871-8915` (TYP `:8907`). Sent: burst, on `--io`. Added `564be394` 2025-04-07. Size about 105.
Pin strings are 8 characters, index 0 = pin 0 (A0 or B0), each character `"0"` or `"1"`.

| Key      | Type   | Encoding                                                                  | Meaning                  |
| -------- | ------ | ------------------------------------------------------------------------- | ------------------------ |
| MCP23017 | bool   | `bMCP23017`                                                               | expander present/enabled |
| AxOUT    | string | 8 chars; `"1"` = pin configured as OUTPUT, `"0"` = input (bank A, A0..A7) | direction                |
| AxVAL    | string | 8 chars; level (output: commanded level, input: read level)               | state                    |
| BxOUT    | string | bank B, B0..B7                                                            | direction                |
| BxVAL    | string | bank B                                                                    | state                    |

Setters: `--setio a0-b7 in/out`, `--setio clear` (`:5775`), `--setout a0-b7 on/off` (Part C). Pin labels
(`node_mcp170..15`) are not sent.

### 14. `TM` telemetry text (TYP "TM")

Builder `:8736-8758` (TYP `:8741`). Sent: burst (`--tel`) and on `--tel`. The setters `--parm/--unit/--format/--eqns/--values/--ptime` only set `bReturn`
(`:8643-8728`, `:9597`) and do NOT send `TM`; read back with `--tel`. Size: WORST 321 with five
49-char strings (my estimate), so trailing keys are dropped: `PTIME` first, then `VALES`, `EQNS`...

| Key    | Type   | Encoding                                                                                 | Meaning                        |
| ------ | ------ | ---------------------------------------------------------------------------------------- | ------------------------------ |
| PARM   | string | up to 49 chars                                                                           | APRS telemetry parameter names |
| UNIT   | string | up to 49 chars                                                                           | units                          |
| FORMAT | string | up to 49 chars                                                                           | value format                   |
| EQNS   | string | up to 49 chars                                                                           | equations                      |
| VALES  | string | up to 49 chars (`node_values`). NOTE: key spelled `VALES`, not `VALUES` (source `:8746`) | telemetry values               |
| PTIME  | int    | minutes; `--ptime` clamps 5..120 (`prodClampPtime`), config import allows 0..1440        | telemetry interval             |

### 15. `AN` analog input (TYP "AN"), `SA` APRS settings, `AL` App Link, `CONFFIN`

#### 15.1 `AN` (TYP "AN")

Builder `sendAnalogSetting()` `:9788-9810` (TYP `:9794`). NOT built on RAK4630 (`#ifndef BOARD_RAK4630`); not in
the nRF52 burst. Sent: ESP32 burst (`--analogset`), on `--analogset`, on `TG_DIRTY_ANALOG` changes (`--analog ...`),
and spontaneously every `max(1, int(AK)/100)` seconds while the ADC is active (`adc_functions.cpp:105-116`).
Added `6ca6100c` 2025-05-13; `ADCSL ADCE1 ADCRAW` `19d1a2f3` 2025-06-09; `ADCAT` `8b83af2c` 2025-06-14. Size about 159.

| Key    | Type  | Encoding                                                                                                                                                 | Meaning                   | Set by                          |
| ------ | ----- | -------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------- | ------------------------------- |
| APN    | int   | GPIO, 99 = none (default)                                                                                                                                | analog input pin          | `--analog gpio` `:2426`         |
| AFC    | float |                                                                                                                                                          | scale factor              | `--analog factor` `:2474`       |
| AK     | float | packs two values: integer part / 100 = seconds between AN pushes (min 1 s), fractional part = filter alpha 0.001..0.999 (`adc_functions.cpp:79`, `:105`) | filter/refresh            | `--analog alpha` `:2495`        |
| AFL    | bool  | `bAnalogFilter`                                                                                                                                          | smoothing filter on       | `--analog filter on/off` `:790` |
| ACK    | bool  | `bAnalogCheck`                                                                                                                                           | analog check on           | `--analog check on/off` `:792`  |
| ADC    | float | volts (`fAnalogValue = ADCexp2/1000`)                                                                                                                    | filtered reading          | read-only                       |
| ADCRAW | int   | raw reading (`uint16_t`)                                                                                                                                 | unfiltered value          | read-only                       |
| ADCE1  | float | mV-scale smoothed value (unverified unit)                                                                                                                | first-order filter output | read-only                       |
| ADCE2  | float | second-order filter output (unverified unit)                                                                                                             | second filter output      | read-only                       |
| ADCSL  | float | 0..9.999                                                                                                                                                 | slope                     | `--analog slope` `:2516`        |
| ADCOF  | float | mV                                                                                                                                                       | offset                    | `--analog offset` `:2540`       |
| ADCAT  | float | 0..3                                                                                                                                                     | ADC attenuation           | `--analog atten` `:2564`        |

#### 15.2 `SA` APRS settings (TYP "SA")

Builder `sendAPRSset()` `:9815-9832` (TYP `:9825`). Sent: burst (`--aprsset`), on `--aprsset`, after `--symid`,
`--symcd`, `--atxt`/`--aprscomment`, `--setname` (`:4060`, `:4832`, `:4856`, `:4892`). Added `ae20661d` 2024-02-04;
`NAME` `3fafe96d` 2025-01-15. Size about 114.

| Key   | Type   | Encoding                       | Meaning               | Set by              |
| ----- | ------ | ------------------------------ | --------------------- | ------------------- |
| ATXT  | string | up to 39 chars                 | APRS comment text     | `--atxt` `:4861`    |
| SYMID | string | 1 char (`/` or `\` or overlay) | APRS symbol table     | `--symid` `:4807`   |
| SYMCD | string | 1 char                         | APRS symbol code      | `--symcd` `:4837`   |
| NAME  | string | up to 19 chars                 | operator/station name | `--setname` `:4032` |

#### 15.3 `AL` App Link status (TYP "AL")

Builder `sendApplinkJson()` `:295-306`; only when `HAS_APPLINK`. Sent in reply to `--applink`, `--applink on`,
`--applink off`. NOT in the connect burst and NOT in the EXTUDP `reg` table. Added `8b2ef2b6` 2026-12-05.
Refusal reasons for `applink on` come from `applinkOnRefusal()` `:312` (console text only).

| Key  | Type    | Encoding                                   | Meaning                     |
| ---- | ------- | ------------------------------------------ | --------------------------- |
| ON   | int 0/1 | `bAPPLINK`                                 | App Link enabled            |
| IP   | string  | `node_ip`                                  | node IP for the WebSocket   |
| PORT | int     | `APPLINK_PORT` 8002 (`src/applink_ws.h:8`) | WebSocket port              |
| PW   | int 0/1 | password set                               | an App Link password exists |
| SES  | int 0/1 | `applinkSessionUp()`                       | a session is currently up   |

#### 15.4 `CONFFIN` (TYP "CONFFIN")

Builder `sendConfigFinish()` `:9837-9847`. No keys beyond `TYP`. Sent once per connect after all queued config
frames and the MH list have been delivered (`esp32_main.cpp:5312-5317`) and on `--conffin`. Added `ca3c9392`
2024-03-04. It marks the end of the config burst; it is not a guarantee that no further live frames follow.

### 16. `MH` heard list (TYP "MH")

Builder `mhJsonBuild()` `src/mh_phone.cpp:76-223` (TYP `:174`); contract `src/mh_phone.h`. NOT built by
`sendBleJsonRegister()`; uses `bleJsonFrameFailSoft()` directly with the same 244 limit. Sent:
(a) LIVE: when a direct station is received and the minute of its direct edge changed, at most once per neighbour
per minute (`lora_functions.cpp:820-836`, `mhPhoneLive()` `mh_phone.cpp:231`), only while `isPhoneReady == 1`;
(b) LIST at connect: newest first, 12 h window (`NBR_WINDOW_MIN 720`, `nbr_matrix.h:125`), in portions via the
command ring after the config burst (`mhPhoneListStart/Step` `:275-344`). No MH frame is produced while the node
clock is not valid (year before the build year), `mh_phone.cpp:84-97`.
Size: all 19 keys about 214 typical; when over, the NEW keys at the end are dropped first (`VIA`, `GW`, `NB`, ...).
Origin: first 12 keys `ae20661d` 2024-02-04 / `c2056861` 2024-03-17 (`NCNT` `4c0d0acc` 2026-04-28); the seven
new keys `AGE HM ROLE EX NB GW VIA` arrive with `6966c527` 2026-10-01 (bulk import, "MeshCom 5" topology, wave 4).

WARNING for a client built against the older 13-member MH (TYP + 12 keys): this firmware has 20 members.
`GW` is back, but with a NEW meaning (see below), and `SRC`/`PP` do not exist.

| Key  | Type    | Encoding                                                                                                                                                                                        | Meaning                                                                           | Present when |
| ---- | ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- | ------------ |
| CALL | string  | call sign of the neighbour = LAST HOP (direct station)                                                                                                                                          | heard station                                                                     | always       |
| DATE | string  | `"YYYY-MM-DD"` node LOCAL time (node epoch = UTC + `node_utcoff`)                                                                                                                               | date of last direct reception                                                     | always       |
| TIME | string  | `"HH:MM:SS"` node local time; seconds from the slot, 0 if unknown (`0xFF`)                                                                                                                      | time of last direct reception                                                     | always       |
| PLT  | int     | payload type as ASCII code: 58 (`:` text), 33 (`!` position), 64 (`@`), 0 other/unknown (`(uint8_t)v.plt` `mh_phone.cpp:179`)                                                                   | frame type of the last frame                                                      | detail slot  |
| HW   | int     | hardware id (`msg_last_hw & 0x7F`)                                                                                                                                                              | board model of the neighbour                                                      | always       |
| MOD  | int     | packed byte: low nibble modulation, high nibble country of the SENDER; high nibble forced to `0xF` when the frame did not come straight from the sender (`lora_functions.cpp:737-738`, `:2594`) | LoRa modulation/country                                                           | detail slot  |
| RSSI | int     | dBm                                                                                                                                                                                             | RSSI of the last direct reception                                                 | detail slot  |
| SNR  | int     | dB, `int8` from the radio driver (scaling unverified); absent when unknown (-128)                                                                                                               | SNR (mean of the direct edge)                                                     | SNR known    |
| DIST | double  | km rounded to 0.1; `-1` when own or foreign position unknown                                                                                                                                    | distance to the neighbour                                                         | always       |
| PL   | int     | 0..15 path length of the last frame                                                                                                                                                             | hop count of the last frame                                                       | detail slot  |
| MESH | int     | mesh bit of the last frame                                                                                                                                                                      | mesh flag                                                                         | detail slot  |
| NCNT | int     | neighbour count last reported by the station                                                                                                                                                    | its neighbour count                                                               | always       |
| AGE  | int     | minutes since the last direct reception (0..720)                                                                                                                                                | age                                                                               | always       |
| HM   | int     | dB, SNR of the reverse edge (the neighbour hears us); absent when unknown                                                                                                                       | "heard me" SNR                                                                    | known        |
| ROLE | string  | one char: `S` super-node, `N` needed, `R` redundant; absent when not direct/unknown                                                                                                             | topology role                                                                     | known        |
| EX   | int     | `#X` topology count                                                                                                                                                                             | topology metric                                                                   | always       |
| NB   | int     | `#N` popcount of neighbours                                                                                                                                                                     | topology metric                                                                   | always       |
| GW   | int 0/1 | `NBR_FLAG_GW` from the neighbour matrix                                                                                                                                                         | neighbour flagged as gateway (matrix flag, not the retired MH `GW`/HEY semantics) | always       |
| VIA  | int 0/1 | "in my via set" (stage 4 feature; 0 until then, `nbr_views.h:48`)                                                                                                                               | via membership                                                                    | always       |

"detail slot" = the neighbour still has a detail slot; a direct station displaced from it loses `PLT MOD RSSI PL
MESH` (`mh_phone.cpp:158-169`, `:178-202`). `DIST` is always present and numeric (clients call `toFixed` on it).
Meaning of `MOD`'s high nibble matches the `0xF` marker described in the existing McApp notes (MCProxy
`CLAUDE.md`, "MHeard Register"); the country is not recoverable when `0xF`.

---

### 17. Size summary (JSON characters, limit 244)

Sources: firmware comments and the pinned test (`test/test_command_setters/test_command_setters.cpp:2513-2609`,
`:3040-3053`) where quoted; otherwise MY ESTIMATE with maximum-width strings (marked "est.").

| TYP | keys (excl. TYP) | typical                                  | worst                                  | overflow behaviour                                           |
| --- | ---------------- | ---------------------------------------- | -------------------------------------- | ------------------------------------------------------------ |
| I   | 17               | ~219 est.                                | ~252 est.                              | drops BPIN, BOOST, CTRY, GCB5.. (command ring, `:8970-8988`) |
| IS1 | 1                | ~39 est.                                 | ~39                                    | none                                                         |
| IS2 | 2                | ~47 est.                                 | ~47 (test `:2749` asserts <= 244)      | none                                                         |
| SE  | 17               | ~222 est.                                | 241 (firmware)                         | drops USERPIN first                                          |
| S1  | up to 14         | 199 / 219 (firmware, without/with WINDC) | ~220                                   | drops WINDC.. from the end                                   |
| SW  | 8                | ~175 est.                                | ~271 est.                              | drops ALPW, AL, SUB, DNS.. from the end                      |
| S2  | 8                | ~170 est.                                | ~243 est.                              | drops TXPOW first                                            |
| SN  | 19               | 228 (plan)                               | 252 (plan)                             | drops GWS, then CHGLED, BLED..                               |
| SN1 | up to 14         | ~215 est.                                | 252 without LEDNF, 274 with (firmware) | drops LEDNF, then BLEDS, KISS, NCON..                        |
| SN2 | up to 8          | ~110                                     | 124 (111 + BEEP 13)                    | fits                                                         |
| G   | 12               | ~176 est.                                | ~190                                   | drops DATE first                                             |
| W   | up to 17         | ~139-214                                 | budgeted <= 244                        | drops WGST, WSPD, UVI, VPOW..                                |
| IO  | 5                | ~105 est.                                | same                                   | none                                                         |
| TM  | 6                | ~100                                     | ~321 est.                              | drops PTIME, VALES, EQNS.. (real risk)                       |
| AN  | 12               | ~159 est.                                | ~170                                   | none expected                                                |
| SA  | 4                | ~114 est.                                | same                                   | none                                                         |
| AL  | 5                | ~93 est.                                 | same                                   | none                                                         |
| MH  | up to 19         | ~214 est.                                | ~214                                   | drops VIA, GW, NB, EX, ROLE, HM, AGE (the 7 new keys first)  |

### 18. Non-JSON replies a client may see

Not registers, but delivered on the same link as ordinary chat frames (a ':' text frame with source path
`response`, destination `*`, `msg_app_offline = true`, so it is never announced or retransmitted;
`addBLECommandBack()` `loop_functions.cpp:1091-1114`, 52 call sites in `command_functions.cpp`):

- Command echo of toggle rows with `TG_BLE_ECHO` (text is the row name, e.g. `--debug on`, `--ackinfo on`,
  `--bledebug on`; `command_functions.cpp:1380-1381`). Also echoes for `--volt/--proz` (`:1630`), rejected values
  such as `--setlat/--setlon` range (`cmdPosRange` `:1148`), `--mtu` out of range (`:5344-5350`).
- `--wrong command <text>\n` for unknown input (`:1271-1279`, `:9602-9610`).
- `--showi2c` text (I2C scan result, `:8508-8525`).
- Back-pressure notices from the node itself (`bpNoticeToPhone()` `loop_functions.cpp:4825`) use the node's own call
  sign as source, not `response`.

What a client should NOT expect: `--info`, `--nodeset`, `--seset`, `--wifiset` produce no text over the phone link.
Their human-readable output is `printfdeb()` to serial/console only and is suppressed when the command came from
the phone (`if(!bRxFromPhone)` blocks, e.g. `command_functions.cpp:8808`, `:8933`, `:9007`). The ack/status binary
frames (0x41...) and message frames are Part A.

---

### 19. Registers / keys added since 2026-09-01 (fork-dev, `git log -S`)

| Date       | Commit                 | Added                                                                                  |
| ---------- | ---------------------- | -------------------------------------------------------------------------------------- |
| 2026-09-01 | `2e874921`             | `SN.NOPMOTHER` (first appearance in the squashed import; real date earlier/unverified) |
| 2026-09-24 | `d93c05a0`             | `VIACALL` as short-lived "SV" register (gone in 4.41a)                                 |
| 2026-09-25 | `31ef8648`, `f73cbf9e` | register `SN1` (`VIA VIACALL WSPWD ASYM`); `WSPWD` and `ASYM` leave `SN`               |
| 2026-09-25 | `38441f08`             | register `IS1` (`BDATE`)                                                               |
| 2026-10-01 | `6966c527`             | `MH` keys `AGE HM ROLE EX NB GW VIA` (bulk import "neo", version 4.40a)                |
| 2026-10-04 | `bcf8f083`             | `SN1.TZ`                                                                               |
| 2026-10-11 | `e31c31e1`             | `SN.CHGLED`                                                                            |
| 2026-10-18 | `55ad3b42`             | `SN1.LEDNF`                                                                            |
| 2026-10-25 | `41a49fac`             | `SN1.MHOP MTU VOLT NCON KISS`                                                          |
| 2026-11-02 | `259590b2`             | register `IS2` (`CHG`, `CHGMA`)                                                        |
| 2026-11-02 | `a2344886`             | `S1.UV UVF WIND WINDP`                                                                 |
| 2026-11-24 | `e77683da`             | `SN1.MWAKE`                                                                            |
| 2026-11-29 | `85dbbe9e`             | `SN1.BEEP` (T114)                                                                      |
| 2026-12-02 | `2bb60493`             | `SN1.BLEDS`, `S1.WINDC`, `W.UVI WSPD WGST`                                             |
| 2026-12-05 | `53e4e853`             | register `SN2`; `SN2.BEEP` (more boards); `S1.226TX`                                   |
| 2026-12-05 | `8b2ef2b6`             | register `AL`; `SW.AL`, `SW.ALPW`                                                      |

Registers older than that: `I SE SW SA` 2024-02-04 (`ae20661d`), `G` 2023-12-13, `CONFFIN` 2024-03-04, `IO` 2025-04-07,
`AN` 2025-05-13, `S1` 2025-07-22, `S2` 2025-11-15, `SN` 2024-02-04, `MH` 2024-02-04 (13 members), `TM` and `W` 2024 (unverified exact date).

### 20. Doc/code disagreements and open items

Corrected 2026-12-11 after an independent code check (11 items).

1. `docs/plan-ble-sn2-01-20261205.md:3` says "planned, not started", but SN2 is implemented in `53e4e853`
   (`command_functions.cpp:9757-9786`). The code also adds `BEEP` to `SN2` (decision P6), which the plan's P2 key
   list does not name. Follow the code.
2. `docs/settings-registers.md` documents the `config.json` NVS/export registers (a different meaning of
   "register"); its names (`node_*`) are not wire keys. It is useful only for value ranges (e.g. `node_utcof -12..14`,
   `node_ethmtu 1280..1500`, `node_ptime 0..1440`). Its register counts are stale versus later commits (it was not
   re-read for completeness beyond the cited ranges).
3. `docs/issue-ble-i-register-mtu-20260828.md` describes a `FWDATE` key in `I`; it does not exist in this tree. The
   build date is `IS1.BDATE` (`38441f08`). The 244-char finding itself is confirmed (`configuration_global.h:654-664`).
4. MCProxy's `CLAUDE.md` ("MHeard Register") says the live MH has exactly 13 keys and that `SRC/GW/PP` were reverted.
   In this tree MH has 20 members (13 + 7: `AGE HM ROLE EX NB GW VIA`) and `GW` is present again with different
   semantics (neighbour-matrix flag, not "originator is a gateway on a HEY frame"). `SRC` and `PP` are not emitted.
5. The hand-off note says `W` is also sent with a periodic weather update; in code the only unsolicited `W` is the
   phone-position `wx_shot` path (unverified whether other timers exist for sensor-less boards).
6. `TM` uses the key `VALES` (typo) for the values string, not `VALUES`; kept for wire compatibility.
7. `SN2` duplicates keys of `SN`/`SN1` (phase A). When both are present they were produced in the same call; prefer
   `SN2` (plan P3). `SN1.BEEP` exists on T114 only while `SN2.BEEP` also exists on ESP32 boards.
8. Open: exact units of `GAS`, `VSHUNT`, `ADCE1`, `ADCE2`, `SNR` (MH), float formatting by ArduinoJson; command names of
   the setters were located but their argument syntax is Part C.

## Part C - Console commands accepted from the phone (`--command` text frames)

Source of truth: firmware repo `MeshCom-Firmware-DEV-Main`, branch `fork-dev`, HEAD `3af7f2f0` (firmware `v4.41a.12.11`).
Citations are `L<n>` = `src/command_functions.cpp:<n>` unless a file name is given. Where a doc and the code disagree
the code is followed and the disagreement is listed in section 14. "Unverified" = read from code only, not confirmed by
any test or bench evidence in the repo.

The BLE GATT path and the App Link WebSocket path deliver the same frames into the same function
(`readPhoneCommand()`, `src/phone_commands.cpp:309`), so everything below is identical for both transports except where
a row says otherwise.

---

### 0. How a command reaches the node and how it answers

#### 0.1 Inbound path

| Step               | Fact                                                                                                                                                                                                                                                                                                                                                                                                                                                      | Cite                                                                                                                     |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| Frame              | Phone frame type `0xA0` = "text message": `[len][0xA0][text...]`. Text length = `msg_len - 2`, at most 253 bytes (decoder bound), NUL-terminated by the node.                                                                                                                                                                                                                                                                                             | `src/phone_frame.h:198-208`, `src/phone_commands.cpp:648`                                                                |
| Command or chat?   | `dash = (len >= 4 && text[0]=='-' && text[1]=='-')`. A text that does not start with two ASCII hyphens is a chat message: the node prefixes `:` and queues it for LoRa TX. A text that starts with `--` is stored unprefixed and handed to the command ladder.                                                                                                                                                                                            | `phone_frame.h:205`, `phone_commands.cpp:660-670`, `src/esp32/esp32_main.cpp:5244-5254`, `src/nrf52/nrf52_main.cpp:2143` |
| Dispatch           | Main loop: `commandAction(textbuff_phone, isPhoneReady, true)`; so `ble = (isPhoneReady == 1)` and `rxFromPhone = true`. `ble` is what makes the node build phone replies; `rxFromPhone` only suppresses the long serial printout of `--info/--pos/--tel`.                                                                                                                                                                                                | `esp32_main.cpp:5254`, `L1002-1016`                                                                                      |
| Single slot        | One text waits in `textbuff_phone` until the loop consumed it; further phone frames stay queued (not dropped) until then.                                                                                                                                                                                                                                                                                                                                 | `esp32_main.cpp:5226`, `src/nrf52/applink_nrf52.cpp:438-441`, `src/esp32/applink_esp32.cpp:505,524`                      |
| Who may send       | BLE: every frame except `hello` is dropped until a hello authenticated the BLE session (PIN hash when `bt_code` set). App Link: authenticated by its own HMAC login, no PIN. Commands are NOT filtered by transport after that.                                                                                                                                                                                                                           | `phone_commands.cpp:357-370`                                                                                             |
| Look-alike dashes  | Before parsing, `commandFoldDashes()` rewrites one or two U+2010..2015, U+2212, U+FE63, U+FF0D at line start or after a blank, followed by a lowercase letter, to `--`.                                                                                                                                                                                                                                                                                   | `src/command_dash.h`, `L1011`, `L1239`                                                                                   |
| Multi-command line | A line containing further `--` after position 2 is split at each `--` and run in order (`--setcall X --save`). Each fragment must be < 100 bytes (`msg_detail[100]`); an over-long middle fragment is replaced by an empty string and answered `--wrong command`; the last fragment is truncated to 99 bytes. A single command (no inner `--`) can use the whole line. Consequence: an argument containing `--` (for example a name or comment) is split. | `L223`, `L1018-1066`                                                                                                     |
| Matching rule      | Command names are case-insensitive, arguments keep their case. A name ending in a space (`setname `) is a prefix match and everything after it is the argument; any other name is an exact token that must end at end of line, a blank, CR or LF. So `--posx` is NOT `--pos`, `--msgid` is NOT `--msg`.                                                                                                                                                   | `src/command_match.h:62-110`                                                                                             |
| Numeric arguments  | Parsed with `strtol/strtod`; leading blanks skipped. A non-number is rejected and nothing is stored (`<label>: <arg> is not a number` on serial only). Decimal commas are NOT converted except where stated.                                                                                                                                                                                                                                              | `src/command_setters.h`, `L1082`                                                                                         |
| Production lock    | Every transport passes `prodLockRefuses()`. In builds without `INSTRUMENT_ENABLED` (normal firmware) these are refused with the text `[ERR];locked;<name>\n` (serial AND text frame to the phone): `nbrrelay`, `nbrsym`, `shortpath`, `pingtime`, `pingmax`, `specstart`, `specend`, `specstep`, `specsamples`, `stor on`. In ALL builds `autoupdate auto` is refused the same way.                                                                       | `src/prod_lock.h:110-135`, `L1325-1336`                                                                                  |

#### 0.2 Reply channels (what the phone can see)

The node has exactly four ways to answer a command to the phone. Most console output (`printfdeb`, `printdeb`, `Serial.printf`)
goes to serial / net console ONLY and never reaches BLE or App Link.

| Code    | Channel             | Detail                                                                                                                                                                                                                                                             | Cite                                                      |
| ------- | ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------- |
| T       | Text echo           | `addBLECommandBack(text)`: a normal text frame (`payload_type ':'`), source path `response`, destination `*`, `msg_id = millis()`, `msg_app_offline = true`. Usually the command line itself echoed back (`--postime 600`), sometimes a short text. Max 245 bytes. | `src/loop_functions.cpp:1091-1114`                        |
| J:<TYP> | JSON register frame | Type byte `0x44` + JSON (`D{...}`), at most `BLE_JSON_PAYLOAD_MAX` = 244 JSON bytes; over-long documents lose trailing optional keys. `TYP` names below. During an EXTUDP register query the frame is redirected to that query instead (not the phone).            | `L245-259`, `configuration_global.h:664`, `src/ext_reg.h` |
| ERR     | Locked/unknown      | `--wrong command <line>\n` as T when no rung matches (or a fragment is empty/over-long); `[ERR];locked;<name>\n` as T for locked settings.                                                                                                                         | `L1273`, `L9605`, `L1325-1336`                            |
| none    | Nothing             | The command executes but only serial / net console shows the result. A client must read the state back with a query command.                                                                                                                                       | per row                                                   |

Register groups pushed by the helper functions (TYP values, in send order):

| Helper                      | Frames                                                      | Cite                               |
| --------------------------- | ----------------------------------------------------------- | ---------------------------------- |
| `sendNodeSetting()` = "SN*" | `SN`, `SN1`, `SN2` (always all three)                       | L9645-9786                         |
| sensor register = "SE*"     | `SE`, `S1`                                                  | L9467-9530 (`bSensSetting` branch) |
| wifi register = "SW*"       | `SW`, `S2`                                                  | L9536-9582 (`bWifiSetting` branch) |
| `sendAnalogSetting()`       | `AN` (RAK4631: not sent)                                    | L9788-9812                         |
| info register = "I*"        | `I`, `IS1`, `IS2` (IS2 only when the charge state is known) | L8958-9016                         |
| `sendGpsJson()`             | `G`                                                         | L9615-9636                         |
| `sendAPRSset()`             | `SA`                                                        | L9815-9830                         |
| `sendApplinkJson()`         | `AL` (`ON, IP, PORT, PW, SES`)                              | L295-308                           |
| `sendConfigFinish()`        | `CONFFIN`                                                   | L9837-9845                         |
| weather / telemetry / IO    | `W`, `TM`, `IO`                                             | L8762-8870, L8737-8760, L8871-8955 |

#### 0.3 Flag-dispatch quirk (matters for client design)

At the end of the ladder the node sends registers for the flags set by the rung: `bTelemetry`, `bWeather`, `bIO`, `bInfo`, `bPos`,
`bSensSetting`, `bWifiSetting`, `bNodeSetting`, `bAnalogSetting` (`L8731-9612`; branches at L8736, 8762, 8871, 8958, 9444, 9467, 9536, 9583, 9590). A rung that ends in `return;` skips this dispatch even
if it set a flag first. Rungs where that happens (flag set but the register is NOT sent, read from code, unverified on hardware):
`--setssid`, `--setpwd`, `--setownip`, `--setowndns`, `--setowngw`, `--setownms`, `--setownntp` (SW*/S2 expected, nothing sent),
`--setctry`, `--setnet auto/inet/hamnet`, `--sethamnet`, `--setinet` (I* expected, only the text echo of the `--setnet` family),
`--ina226 tx on/off` (SE*/S1 expected, nothing sent). A client should re-read with `--wifiset`, `--info`, `--seset` after these.

#### 0.4 Column legend used in all tables

- Persist: **NVS** = `save_settings()` (settings struct, survives reboot); **own** = separate store (stated); **RAM** = lost at reboot; **-** = nothing to persist.
- Reboot: **auto Ns** = `armAutoReboot(N s)`: the node reboots itself N seconds later (not armed on T-Deck / T-Deck Plus, `L1159`); the phone link drops with it (App Link closes with 1001 `reboot`, `back` 15 s per the contract). **now** = immediate. **-** = none.
- Air: **air** = transmits on LoRa; **net** = uses Internet/LAN only; **-** = no transmission.
- Since: commit short hash + date when the command first appears in this tree AFTER 2026-09-01 (baseline: `09cb5f87`, 2026-09-01). Empty = existed before. Caution: `6966c527` (2026-10-01, "neo: firmware-only delta") and `2e874921` (2026-09-01, "Firmware-only-Schnitt") are squashed imports, the real authoring date of what they contain is earlier (unverified). Dates come from `git log -p` on `command_functions.cpp`; a command whose name never appeared in the 09-01 baseline file is listed as new.
- Build guards in the "Cmd" cell: ESP32, NRF52, TDECK (T-Deck / T-Deck Plus), INSTR (`INSTRUMENT_ENABLED`, bench builds only), and feature macros. A command whose guard is false on a board is answered `--wrong command` (ERR) or a serial-only "not supported".
- Refused over BLE/App Link: stated per row; in general **no command is refused because it came from the phone** (section 0.1). Exceptions: production lock (0.1), the `autoupdate auto` rule, and board/feature guards.

---

### 1. Identity, owner, passwords, groups

| Cmd                            | Args / syntax                                                                                                                          | Effect                                                                                                                                                                         | Persist | Reboot                | Phone reply                                                                                             | Air                                                                         | Since | Cite               |
| ------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------- | --------------------- | ------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- | ----- | ------------------ |
| `--setcall`                    | `<CALL[-SSID]>`, upper-cased, must pass the callsign regex, SSID length checked                                                        | Sets `node_call` and the 5-char `node_short`. Same call as stored: no save, no reboot.                                                                                         | NVS     | auto 15 s (not TDECK) | none (errors are serial-only)                                                                           | - (but every later frame carries the new call; server registration changes) |       | L4900              |
| `--setudpcall`                 | `<CALL>` upper-cased, regex-checked                                                                                                    | Sets the UDP callsign                                                                                                                                                          | NVS     | -                     | none                                                                                                    | -                                                                           |       | L4947              |
| `--setname` / `--operatorname` | `<name>` or `none` (clears). Max 19 bytes (`RM_NAME_MAX`), `#` is removed, trimmed                                                     | Operator first name (goes into the position comment)                                                                                                                           | NVS     | -                     | J:SA (`NAME`)                                                                                           | -                                                                           |       | L4032              |
| `--setgrc`                     | `g1;g2;...;g6` up to six group numbers 0..99999 separated by `;` (value outside range becomes 0); all six slots are cleared first      | Group call list (`GCB0..5`)                                                                                                                                                    | NVS     | -                     | J:I* (`GCB0..GCB5`)                                                                                     | -                                                                           |       | L8531              |
| `--passwd`                     | `<pwd>` or `none`; max 14 printable ASCII, no leading blank, trailing blanks stripped. Bare `--passwd` prints SET/EMPTY on serial only | Node password: net console (2323), KISS, App Link login, RM1. `none` clears it, also switches `remotemgmt` off and stops App Link (App Link session closes with 4403 `passwd`) | NVS     | -                     | none (refusals are serial-only)                                                                         | -                                                                           |       | L4622, L4649, L869 |
| `--btcode`                     | `100000..999999`; `0`..`000000` (1-6 zeros only) = BLE security off                                                                    | App-level BLE PIN (hash sent in the BLE hello). Does not apply to App Link.                                                                                                    | NVS     | -                     | J:I* (`BPIN`)                                                                                           | -                                                                           |       | L4657              |
| `--webpwd`                     | `<pwd>` or `none`, max 19 bytes                                                                                                        | Web GUI password; every web session is dropped. NRF52_NO_ETH: refused                                                                                                          | NVS     | -                     | T (the command line is echoed back IN CLEAR, password included) then J:SN* (`SN1.WSPWD` carries it too) | -                                                                           |       | L3985              |
| `--regex`                      | `<callsign>`                                                                                                                           | Tests the callsign regex, prints match / no match                                                                                                                              | -       | -                     | none (serial)                                                                                           | -                                                                           |       | L8620              |

Dangerous: `--setcall` (identity + reboot), `--passwd none` (drops App Link and RM1), `--btcode` (a wrong or forgotten PIN locks every BLE client out; App Link still works).

---

### 2. Position, GPS, APRS beacon

| Cmd                                    | Args / syntax                                                                             | Effect                                                                                                                                                                               | Persist                   | Reboot | Phone reply                                            | Air                                                   | Since               | Cite                                                      |
| -------------------------------------- | ----------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------- | ------ | ------------------------------------------------------ | ----------------------------------------------------- | ------------------- | --------------------------------------------------------- |
| `--setlat`                             | `<deg>` -90..90 (negative = S)                                                            | Manual position; restarts the GPS filter if changed. Out of range: ignored                                                                                                           | NVS                       | -      | accepted: J:G. Rejected: T (command echoed)            | -                                                     |                     | L5695, L1090                                              |
| `--setlon`                             | `<deg>` -180..180                                                                         | as above                                                                                                                                                                             | NVS                       | -      | accepted: J:G. Rejected: T echo                        | -                                                     |                     | L5708, L1105                                              |
| `--setalt`                             | `<m>` integer 0..40000                                                                    | Altitude; with GPS it seeds the altitude filter, without it the baro reference                                                                                                       | NVS                       | -      | accepted: J:G. Rejected: T echo                        | -                                                     |                     | L5721, L1120                                              |
| `--pos`                                | none                                                                                      | Query                                                                                                                                                                                | -                         | -      | J:G                                                    | -                                                     |                     | L4704, L9444                                              |
| `--posshot`                            | none                                                                                      | Triggers the next scheduled position send at once (flag `posinfo_shot`)                                                                                                              | -                         | -      | none                                                   | air (via the normal position path; rate limits apply) |                     | L1591                                                     |
| `--postime`                            | `<s>`; 0 = default interval, 1..299 become 300, > 86400 become 86400                      | Position beacon interval in seconds                                                                                                                                                  | NVS                       | -      | T (echo)                                               | -                                                     |                     | L1598, `prod_lock.h:55`                                   |
| `--sendpos`                            | none                                                                                      | Sends the own position beacon now. Nothing is sent when lat and lon are both 0, or when the previous manual shot was < 30 s ago (`BEACON_SHOT_MIN_MS`), but the reply is sent anyway | -                         | -      | T `--posted`                                           | air                                                   |                     | L4771, `loop_functions.cpp:6005-6025`, `beacon_rate.h:41` |
| `--sendtrack`                          | none                                                                                      | Sends the position as LoRa-APRS only (no mesh)                                                                                                                                       | -                         | -      | T `--posted`                                           | air                                                   |                     | L4795, `loop_functions.cpp:6059`                          |
| `--sendtele`                           | none                                                                                      | Sends telemetry/position via mesh only                                                                                                                                               | -                         | -      | T `--posted`                                           | air                                                   |                     | L4783, `loop_functions.cpp:6051`                          |
| `--sendhey`                            | none                                                                                      | Sends a HEY beacon now (30 s floor on the command path)                                                                                                                              | -                         | -      | T `--posted`                                           | air                                                   |                     | L4759                                                     |
| `--track on` / `--track off`           | none                                                                                      | SmartBeaconing tracking; `on` re-arms the 5-minute mesh beacon (suppresses `--ping`); off also clears the display track flag                                                         | NVS (`node_sset` 0x0020)  | -      | J:SN*                                                  | air (periodic beacons while on)                       |                     | L2710, L2736                                              |
| `--gps on`                             | none (boards with a GPS: ENABLE_GPS, RAK4630, T114, T-Echo)                               | GPS chip on, re-init in the loop                                                                                                                                                     | NVS (`node_sset` 0x0040)  | -      | J:SN*                                                  | -                                                     |                     | table L809                                                |
| `--gps off`                            | none                                                                                      | GPS off, also switches track off, resets the beacon interval                                                                                                                         | NVS                       | -      | J:SN*                                                  | -                                                     |                     | L2757                                                     |
| `--gps autosymbol` / `--gps fixsymbol` | none                                                                                      | Symbol follows speed/state (auto) or stays fixed                                                                                                                                     | NVS (`node_sset3` 0x1000) | -      | J:SN* (`SN1.ASYM`)                                     | -                                                     |                     | L2786, L2802                                              |
| `--gps reset`                          | none (not T-DECK-PRO)                                                                     | GPS chip factory reset + re-init. RAK4630/T114/T-Echo: re-init only                                                                                                                  | -                         | -      | none (comment L2828-2837: no phone feedback by design) | -                                                     |                     | L2819                                                     |
| `--gpsfilter on/off`                   | none                                                                                      | GPS-11 position filter, ENABLE_GPS only                                                                                                                                              | RAM ("not saved")         | -      | T (echo)                                               | -                                                     | a2381b97 2026-10-17 | L4359                                                     |
| `--gpsdebug`                           | `on` / `off` / `0` / `2` / `<n>` (int)                                                    | GPS debug level (`on` = 2)                                                                                                                                                           | NVS (`node_gpsdebug`)     | -      | T `--gpsdebug on/off`                                  | -                                                     |                     | L4380, L4395, L4410                                       |
| `--setublox`                           | `on` (exactly lowercase `on` at offset 11) sets the flag, ANY other text clears it        | u-blox GPS type flag. Help text calls it a "passthrough" (see section 14)                                                                                                            | NVS (`node_sset3` 0x2000) | -      | none                                                   | -                                                     |                     | L4433                                                     |
| `--setl76k`                            | `on` (lowercase) / anything else = off                                                    | L76K GPS type flag                                                                                                                                                                   | NVS (`node_sset3` 0x4000) | -      | none                                                   | -                                                     |                     | L4452                                                     |
| `--symid`                              | one char: `/`, `\`, `0-9` or `A-Z` (APRS symbol table)                                    | Symbol table                                                                                                                                                                         | NVS                       | -      | J:SA                                                   | -                                                     |                     | L4807                                                     |
| `--symcd`                              | one char `!`..`}`                                                                         | Symbol code                                                                                                                                                                          | NVS                       | -      | J:SA                                                   | -                                                     |                     | L4837                                                     |
| `--atxt` / `--aprscomment`             | `<text>` or `none`; stored up to 39 bytes (UTF-8 safe), only the first 25 bytes go on air | APRS position comment                                                                                                                                                                | NVS                       | -      | J:SA (`ATXT`)                                          | -                                                     |                     | L4861, `help` L1926                                       |
| `--aprsmc`                             | `<call>` upper-cased (default `APRSMC`)                                                   | APRS destination call                                                                                                                                                                | NVS                       | -      | none                                                   | -                                                     |                     | L8593                                                     |
| `--aprsset`                            | none                                                                                      | Query                                                                                                                                                                                | -                         | -      | J:SA                                                   | -                                                     |                     | L8608                                                     |
| `--setrtc`                             | `<date time>` (ENABLE_RTC boards only)                                                    | Sets the RTC chip string                                                                                                                                                             | RTC chip                  | -      | J:G                                                    | -                                                     |                     | L5752                                                     |

---

### 3. LoRa radio and country preset (can cut the node off the mesh)

All five radio setters apply immediately (`lora_setchip_meshcom()`, no reboot) and persist. Changing frequency, bandwidth, SF or CR away
from what the neighbours use makes the node deaf and mute on the mesh until it is set back; the phone link itself is not affected.
Settings refreshed in `SN` (`MQRG`, `MSF`, `MCR`, `MBW`) are NOT pushed after these four; read them back with `--nodeset`.

| Cmd                                              | Args / syntax                                                                                                                                                                                                                                                                                                     | Effect                                                      | Persist                   | Reboot                | Phone reply                                                          | Air                                | Since               | Cite                                                                   |
| ------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------- | ------------------------- | --------------------- | -------------------------------------------------------------------- | ---------------------------------- | ------------------- | ---------------------------------------------------------------------- |
| `--txpower`                                      | `<dBm>` integer, range per board `TX_POWER_MIN..TX_POWER_MAX` (default -9..22; overrides per variant header: `ttgo_tbeam` and `ttgo-lora32-v21` -4..20, `heltec_wifi_lora_32_V2` -4..15, min 2 on `wiscore_rak4631`, `vision-master-e213`, `faketec_v4`, `wireless-paper`; other T-Beam variants use the default) | TX power                                                    | NVS                       | -                     | accepted: J:SN* (`TXP`). Rejected: none                              | -                                  |                     | L6816, `configuration_default.h:110-114`, `variants/*/configuration.h` |
| `--txfreq`                                       | `<MHz>` float; must lie in 430+bw/2 .. 439-bw/2 or 869.4+bw/2 .. 869.65-bw/2                                                                                                                                                                                                                                      | LoRa frequency                                              | NVS                       | -                     | accepted: T (echo). Rejected: none                                   | -                                  |                     | L6847                                                                  |
| `--txbw`                                         | exactly `125` or `250` (kHz)                                                                                                                                                                                                                                                                                      | Bandwidth                                                   | NVS                       | -                     | accepted: T echo. Rejected: none                                     | -                                  |                     | L6888                                                                  |
| `--txsf`                                         | `6..12`                                                                                                                                                                                                                                                                                                           | Spreading factor                                            | NVS                       | -                     | accepted: T echo                                                     | -                                  |                     | L6923                                                                  |
| `--txcr`                                         | `5..8` (coding rate 4/x)                                                                                                                                                                                                                                                                                          | Coding rate                                                 | NVS                       | -                     | accepted: T echo                                                     | -                                  |                     | L6952                                                                  |
| `--setctry`                                      | numeric id or country code (upper-cased, `getCountryID`); `none`/unknown refused                                                                                                                                                                                                                                  | Country -> LoRa preset (`lora_setcountry`)                  | NVS                       | auto 15 s (not TDECK) | none (the `bInfo` flag is dropped by an early `return`, section 0.3) | -                                  |                     | L5938                                                                  |
| `--setboostedgain on/off`                        | none; SX126x boards and RAK4630 only                                                                                                                                                                                                                                                                              | Boosted RX gain                                             | NVS (`node_sset2` 0x0800) | auto 5 s              | J:I* (`BOOST`)                                                       | -                                  |                     | L4280, L4301                                                           |
| `--lora`                                         | none                                                                                                                                                                                                                                                                                                              | Query: frequency, power, BW, SF, CR (+T-Beam 1W power text) | -                         | -                     | T (multi-line text)                                                  | -                                  |                     | L8225                                                                  |
| `--spectrum`                                     | none                                                                                                                                                                                                                                                                                                              | Spectral scan to serial (guarded run, re-arms RX)           | -                         | -                     | none                                                                 | - (RX is disarmed during the scan) |                     | L1790                                                                  |
| `--specstart/--specend/--specstep/--specsamples` | MHz / MHz / MHz / samples; locked in production builds                                                                                                                                                                                                                                                            | Scan range (MC_DIAG)                                        | NVS                       | -                     | `[ERR];locked;<name>` in production                                  | -                                  |                     | L7005-7077                                                             |
| `--relaynoise on/off`                            | none                                                                                                                                                                                                                                                                                                              | Relay hold grows with own receiver noise                    | NVS                       | -                     | none                                                                 | -                                  | 53e4e853 2026-12-05 | L5040                                                                  |
| `--maxhop`                                       | `<n>` 1..6 (text hop limit); no argument prints on serial                                                                                                                                                                                                                                                         | Text hop limit (`max_hop_text`)                             | NVS                       | -                     | J:SN* (`SN1.MHOP`)                                                   | -                                  |                     | L6014, L6046, `maxhop.h:19`                                            |

---

### 4. WiFi, network, EXT UDP, App Link, KISS, console, web

Replies from this area are mostly `none`; the SW/S2 registers are the read-back (`--wifiset`).

| Cmd                                                                             | Args / syntax                                                                                                                                                                                                                                                                                | Effect                                                                                                                         | Persist                                | Reboot                                                                               | Phone reply                                                        | Air                                           | Since                                                                                | Cite                |
| ------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------- | ------------------------------------------------------------------------------------ | ------------------------------------------------------------------ | --------------------------------------------- | ------------------------------------------------------------------------------------ | ------------------- |
| `--setssid`                                                                     | `<ssid>` max 32 or `none`                                                                                                                                                                                                                                                                    | WLAN SSID                                                                                                                      | NVS                                    | auto 15 s once SSID and password are both set or both empty (not TDECK; not RAK4630) | none (`bWifiSetting` dropped, section 0.3)                         | -                                             |                                                                                      | L5372, `L1182`      |
| `--setpwd`                                                                      | `<pwd>` max 63 or `none`                                                                                                                                                                                                                                                                     | WLAN password                                                                                                                  | NVS                                    | as above                                                                             | none                                                               | -                                             |                                                                                      | L5391               |
| `--wifiap on`                                                                   | none                                                                                                                                                                                                                                                                                         | WLAN access-point mode; also turns the web server on and the gateway off                                                       | NVS (`node_sset2` 0x0080/0x0040)       | auto 5 s                                                                             | J:SW*                                                              | -                                             |                                                                                      | L5476               |
| `--wifiap off`                                                                  | none                                                                                                                                                                                                                                                                                         | AP off                                                                                                                         | NVS                                    | auto 5 s                                                                             | J:SW*                                                              | -                                             |                                                                                      | L5502               |
| `--netmode wifi` / `--netmode eth`                                              | none; boards with `HAS_ETHERNET`, not RAK4630                                                                                                                                                                                                                                                | Active network interface                                                                                                       | NVS                                    | auto 5 s                                                                             | none                                                               | -                                             |                                                                                      | L5413, L5426        |
| `--setownip` / `--setowngw` / `--setownms` / `--setowndns` / `--setownntp`      | `a.b.c.d` (stored as typed, max ~40 chars, no validation here); empty = DHCP                                                                                                                                                                                                                 | Static IP configuration                                                                                                        | NVS                                    | auto 15 s once ip, gw and ms are all set or all empty                                | none (section 0.3)                                                 | -                                             |                                                                                      | L5533-5617, `L1170` |
| `--mtu` / `--ethmtu`                                                            | `1280..1500`                                                                                                                                                                                                                                                                                 | Network MTU                                                                                                                    | NVS                                    | -                                                                                    | accepted: J:SN* (`SN1.MTU`). Rejected: T (the command line echoed) | -                                             | e6d28658 2026-10-04 (`mtu`); `ethmtu` 6966c527 2026-10-01                            | L5332               |
| `--wifitxpower`                                                                 | `2..20` dBm                                                                                                                                                                                                                                                                                  | WiFi TX power                                                                                                                  | NVS                                    | auto 15 s                                                                            | none                                                               | -                                             |                                                                                      | L5985               |
| `--extudp on`                                                                   | none; refused (serial text) when no EXT IP of >= 7 chars is set; RAK: refused while App Link is on                                                                                                                                                                                           | Extern-UDP forwarding on                                                                                                       | NVS (`node_sset` 0x2000)               | -                                                                                    | J:SW*                                                              | -                                             |                                                                                      | L4068               |
| `--extudp off`                                                                  | none                                                                                                                                                                                                                                                                                         | Extern-UDP off, socket closed                                                                                                  | NVS                                    | -                                                                                    | J:SW*                                                              | -                                             |                                                                                      | table L751          |
| `--extudpip`                                                                    | `<host or ip>` (cap 39 chars) or `none`; refused (serial text) if the target check fails (e.g. own address)                                                                                                                                                                                  | Extern-UDP target                                                                                                              | NVS                                    | -                                                                                    | J:SW* (+S2 `EUDPIP`)                                               | -                                             |                                                                                      | L4101               |
| `--applink`                                                                     | none                                                                                                                                                                                                                                                                                         | Status                                                                                                                         | -                                      | -                                                                                    | J:AL (`ON,IP,PORT,PW,SES`); serial: status text                    | -                                             | ce05f38c 2026-11-21                                                                  | L3938               |
| `--applink on`                                                                  | none. Refused (serial text only) when no `--passwd` is set, on boards without App Link, on RAK4631 while ext-UDP is on                                                                                                                                                                       | Starts the App Link server on port 8002                                                                                        | NVS                                    | -                                                                                    | J:SN* (only on success) then J:AL (also after a refusal, `ON:0`)   | -                                             | ce05f38c 2026-11-21                                                                  | L3892, L278         |
| `--applink off`                                                                 | none                                                                                                                                                                                                                                                                                         | Stops the server, closes a session with 1001 `off`. Sent over App Link itself nothing is returned; sent over BLE: J:SN* + J:AL | NVS                                    | -                                                                                    | see left                                                           | -                                             | ce05f38c 2026-11-21                                                                  | L3918, L3924        |
| `--applinkdebug on/off`                                                         | none                                                                                                                                                                                                                                                                                         | Serial log of login, lockout, takeover                                                                                         | RAM                                    | -                                                                                    | T (command name echoed)                                            | -                                             | 648675a6 2026-12-06                                                                  | table L746          |
| `--netconsole on/off`                                                           | none; not DISABLE_NET_CONSOLE                                                                                                                                                                                                                                                                | TCP console on port 2323 (needs `--passwd`)                                                                                    | NVS (`node_sset2` 0x1000)              | -                                                                                    | J:SN* (`SN1.NCON`)                                                 | -                                             |                                                                                      | L3746, L3760        |
| `--netconsole`                                                                  | none                                                                                                                                                                                                                                                                                         | Status on serial                                                                                                               | -                                      | -                                                                                    | none                                                               | -                                             |                                                                                      | L3773               |
| `--kiss on/off`, `--kiss tx on/off`, `--kiss meta on/off`, `--kiss auth on/off` | none; ESP32 && !DISABLE_KISS_TCP                                                                                                                                                                                                                                                             | KISS/TCP port 8001: server, may transmit, metadata frames, authentication                                                      | NVS (`node_sset4` 0x10/0x20/0x40/0x80) | -                                                                                    | J:SN* (`SN1.KISS` bitmask 1/2/4/8)                                 | air if `tx on` is set and a KISS client sends | `kiss on/off/tx/meta` 603bfcea 2026-09-20 (re-land); `kiss auth` f0ecb890 2026-09-03 | L3783-3871          |
| `--kiss`                                                                        | none                                                                                                                                                                                                                                                                                         | Status incl. TX gate counters on serial                                                                                        | -                                      | -                                                                                    | none                                                               | -                                             | 603bfcea 2026-09-20                                                                  | L3872               |
| `--webserver on`                                                                | none; refused (serial text) while no SSID is set (non-ETH boards)                                                                                                                                                                                                                            | Web GUI server on; also turns AP off                                                                                           | NVS (`node_sset2` 0x0040)              | -                                                                                    | J:SN*                                                              | -                                             |                                                                                      | L3952               |
| `--webserver off`                                                               | none                                                                                                                                                                                                                                                                                         | Web server off                                                                                                                 | NVS                                    | -                                                                                    | J:SN*                                                              | -                                             |                                                                                      | table L748          |
| `--webtimer 0`                                                                  | literally `0`                                                                                                                                                                                                                                                                                | Resets the web-server idle timer                                                                                               | RAM                                    | -                                                                                    | none                                                               | -                                             |                                                                                      | L4021               |
| `--setnet auto/inet/hamnet`; `--setinet on/off/auto`; `--sethamnet on/off`      | none. Mode 1 = hamnet only (`--setnet hamnet`, `--sethamnet on`, `--setinet off`), 2 = auto (`--setnet auto`, `--setinet auto`), 3 = internet only (`--setnet inet`, `--setinet on`, `--sethamnet off`). Bare `--setnet` prints on serial. `sethamnet/setinet on/off` are deprecated aliases | Gateway network selection                                                                                                      | NVS                                    | auto 5 s                                                                             | T (command line echoed); the I* register is NOT sent (section 0.3) | -                                             | `setnet` cf66ad18 2026-10-15; `setinet on` 4d6c562a 2026-10-12                       | L5636-5693, L1203   |
| `--wifi on/off`                                                                 | none; effective on T-Deck only (elsewhere prints a serial note)                                                                                                                                                                                                                              | WLAN enable                                                                                                                    | own (T-Deck)                           | -                                                                                    | none                                                               | -                                             |                                                                                      | L7154               |
| `--ble on/off`                                                                  | none; effective on T-Deck / T-Deck Plus / T-Deck Pro (elsewhere serial note). `--ble off` makes the node stop advertising                                                                                                                                                                    | BLE advertising                                                                                                                | NVS                                    | -                                                                                    | none. Over BLE this drops the link                                 | -                                             | b4c41385 2026-11-02                                                                  | L7166               |
| `--bleshort` / `--blelong`                                                      | none                                                                                                                                                                                                                                                                                         | BLE name length / advertising mode                                                                                             | NVS (`node_sset` 0x0800)               | auto 5 s (not TDECK)                                                                 | T (command echoed) then the link drops                             | -                                             |                                                                                      | L2843, L2863        |
| `--wifistat`, `--udpstat`, `--ethstat`, `--udplog on/off`                       | none                                                                                                                                                                                                                                                                                         | Serial diagnostics (`ethstat` nRF52; others ESP32/nRF52)                                                                       | RAM                                    | -                                                                                    | none                                                               | -                                             |                                                                                      | L7107-7153          |

Dangerous in this area: everything that changes the LAN address or credentials (`--setssid`, `--setpwd`, `--wifiap`, `--netmode`, `--setown*`,
`--wifitxpower`) reboots the node and ends an App Link session (it cannot recover if the new settings are wrong); `--applink off` over App Link
kills the session that issued it; `--passwd none` stops App Link; `--ble off` on T-Deck kills a BLE session.

---

### 5. Time and time zone

(The phone's own clock sync frame `0x20` is a separate frame type, see Part A. `--setrtc` is in section 2.)

| Cmd                                                     | Args / syntax                                                                                                                                                                                   | Effect                                                                             | Persist                      | Reboot | Phone reply              | Air | Since               | Cite       |
| ------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- | ---------------------------- | ------ | ------------------------ | --- | ------------------- | ---------- |
| `--settime`                                             | `yyyy.mm.dd hh:mm:ss` (fixed column positions, local time of the node's `utcoff`); rejected (serial text) if the year is below the build year or above 2099 or a field is out of calendar range | Sets the node clock, source tag `HAND`; also the RTC chip when present and enabled | RTC chip only (clock is RAM) | -      | none                     | -   |                     | L1506      |
| `--utcoff`                                              | `<hours>` float -12.0..14.0 (out of range: setting unchanged, serial text)                                                                                                                      | Fixed UTC offset; **clears a stored TZ rule**                                      | NVS                          | -      | J:SN* + J:G (`SN.UTCOF`) | -   |                     | L1390      |
| `--settz`                                               | POSIX TZ rule, e.g. `CET-1CEST,M3.5.0,M10.5.0/3`, or `none` / empty (back to the fixed `--utcoff`); a rule that fails `tzParse` is refused and nothing changes                                  | DST-aware offset; derived `utcoff` is updated within a minute                      | NVS (`node_tz`)              | -      | J:SN* + J:G (`SN1.TZ`)   | -   | bcf8f083 2026-10-04 | L1424      |
| `--ntpsync`                                             | none, INSTR only                                                                                                                                                                                | Immediate NTP refresh                                                              | -                            | -      | none                     | net |                     | L8139      |
| `--timesrc` / `--clockstat` / `--oledshot` / `--tdshot` | INSTR only                                                                                                                                                                                      | Clock-source instrumentation                                                       | -                            | -      | none                     | -   | 244cd0c6 2026-11-08 | L7741-7758 |

---

### 6. Display, LED, buzzer, buttons, UI (board dependent)

| Cmd                                                                                                                           | Args / syntax                                                                                                      | Effect                                                                                                        | Persist                                        | Reboot    | Phone reply                                       | Air | Since                                                  | Cite                  |
| ----------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------- | ---------------------------------------------- | --------- | ------------------------------------------------- | --- | ------------------------------------------------------ | --------------------- |
| `--display on` / `--display off`                                                                                              | none                                                                                                               | Display on / off (T-Deck also backlight)                                                                      | NVS (`node_sset` 0x0002)                       | -         | J:SN* (`SN.DISP`)                                 | -   |                                                        | L2174, L2201          |
| `--contrast`                                                                                                                  | `1..255` (<= 0 becomes 1, > 255 becomes 255); OLED boards only (not E-ink, not T-Deck)                             | OLED contrast                                                                                                 | NVS                                            | -         | T `Contrast set to <n>` (boards with a display)   | -   |                                                        | L2311                 |
| `--rotate`                                                                                                                    | `0`, `90`, `180`, `270`; Wireless Paper and Vision Master E213/E290 only                                           | Persistent display rotation, applied at once with a full refresh                                              | NVS                                            | -         | none                                              | -   |                                                        | L1471                 |
| `--volt on/off`, `--proz on/off`                                                                                              | `volt on` = `proz off` (show voltage), `proz on` = `volt off` (show percent)                                       | Battery display unit                                                                                          | NVS (`node_sset` 0x0001)                       | -         | T (echo) + J:SN* (`SN1.VOLT`)                     | -   |                                                        | L1624, L1642          |
| `--all` / `--msg`                                                                                                             | none                                                                                                               | Display shows all frames / messages only (`--msg` is also a prefix trap, see section 0.1)                     | NVS (`node_sset` 0x0004)                       | -         | T `--all on` / `--msg on`                         | -   |                                                        | L2109, L2154          |
| `--nomsgall on/off`                                                                                                           | none                                                                                                               | `*` (to-all) messages are not shown on the display and not forwarded to the phone (`lora_functions.cpp:2314`) | NVS (`node_sset3` 0x0002)                      | -         | J:SN* (`SN.NOALL`)                                | -   |                                                        | table L735            |
| `--nopmother on/off`                                                                                                          | none                                                                                                               | Do not forward direct messages between third parties on Extern-UDP (`extudp_functions.cpp:1113`)              | NVS (`node_sset3` 0x8000)                      | -         | J:SN* (`SN.NOPMOTHER`)                            | -   |                                                        | table L740            |
| `--msgwake on/off`                                                                                                            | none                                                                                                               | Whether a message lights a switched-off display                                                               | NVS (`node_sset` 0x8000, inverted)             | -         | J:SN* (`SN1.MWAKE`)                               | -   | 57acc7c3 2026-11-22                                    | table L771            |
| `--button on/off`                                                                                                             | none                                                                                                               | User button handling (re-inits the button)                                                                    | NVS (`node_sset` 0x0010)                       | -         | J:SN* (`SN.BTN`)                                  | -   |                                                        | table L733            |
| `--button gpio`                                                                                                               | `<0..99>` (99 = none); pin policy applies                                                                          | Button pin; applies after a restart                                                                           | NVS                                            | next boot | J:SE* (`SE.USERPIN`)                              | -   |                                                        | L2374                 |
| `--board led on/off/steady`                                                                                                   | none; boards with a board LED or NeoPixel; `on`/`steady` refused (serial text) when the pad is used by OneWire/DHT | Heartbeat LED: off, flash (`on`), steady                                                                      | NVS (`node_sset3` 0x0080, `node_sset4` 0x4000) | -         | J:SN* (`SN.BLED`, `SN1.BLEDS`, `SN2`)             | -   | `steady` 42bbe18f 2026-11-02                           | table L804-806, L1291 |
| `--charge led on/off`                                                                                                         | none; AXP192/AXP2101 boards                                                                                        | Charge indicator LED follows charging                                                                         | NVS (`node_sset3` 0x0001)                      | -         | J:SN* (`SN.CHGLED`)                               | -   | `f407c5a5` 2026-10-08                                  | table L800            |
| `--beep on/off`                                                                                                               | none; T114 and ESP32 (not T-Deck)                                                                                  | Piezo beeper (T114/ESP32: needs `--beep pin`)                                                                 | NVS                                            | -         | J:SN* (`SN1.BEEP` T114 only; `SN2.BEEP` on ESP32) | -   | 85dbbe9e 2026-11-29                                    | L5059, L5074          |
| `--beep pin <gpio>`, `--beep led <gpio>` (ESP32 only; on T114 falls through to bare `--beep`, L5085-5161, L5247)              | `0..48` (0 = none)                                                                                                 | Beeper / beep LED pin                                                                                         | NVS                                            | -         | none                                              | -   | 53e4e853 2026-12-05                                    | L5086, L5113          |
| `--beep pol high/low` (ESP32 only; on T114 falls through to bare `--beep`, L5247)                                             | `high` or `low`                                                                                                    | Output polarity                                                                                               | NVS                                            | -         | none                                              | -   | 53e4e853 2026-12-05                                    | L5140                 |
| `--beep alarm on/off`                                                                                                         | none                                                                                                               | Repeat alarm for a DM or the emergency group                                                                  | NVS                                            | -         | none                                              | -   | 53e4e853 2026-12-05                                    | L5164, L5172          |
| `--beep time <s>`                                                                                                             | `10..3600`                                                                                                         | Alarm timeout                                                                                                 | NVS                                            | -         | none                                              | -   | 53e4e853 2026-12-05                                    | L5181                 |
| `--beep emgrp <n>`                                                                                                            | `0..99999`                                                                                                         | Emergency group number                                                                                        | NVS                                            | -         | none                                              | -   | 53e4e853 2026-12-05                                    | L5200                 |
| `--beep test`, `--beep clear`, `--beeptest <100..8000 Hz> [1..2000 ms]`                                                       |                                                                                                                    | Sound test / stop a running alarm                                                                             | -                                              | -         | none                                              | -   | 53e4e853 2026-12-05; `beeptest` 85dbbe9e               | L5221-5245            |
| `--theme auto/dark/light`                                                                                                     | HAS_TFT_114 (T114) and T-Deck variants                                                                             | Display theme                                                                                                 | NVS                                            | -         | none                                              | -   | T-Deck `f30c6f3c` 2026-11-07                           | L7256, L7421          |
| `--bl`, `--bl auto on/off`, `--bl mode auto/day/night`, `--bl day <1..16>`, `--bl night <1..16>`                              | T-Deck / T-Deck Plus only                                                                                          | Backlight state / day-night switch / saved level                                                              | NVS                                            | -         | none (serial `[TFT];bl;...`)                      | -   | `ef95563f` 2026-10-25; `bl mode` `0daf7cd6` 2026-11-08 | L7360-7420            |
| `--chatfont s/m/l`                                                                                                            | T-Deck only                                                                                                        | Chat font size                                                                                                | NVS                                            | -         | none                                              | -   | 9ca52108 2026-11-08                                    | L7452                 |
| `--mute on/off`, `--keylock on/off`, `--persistflash on/off`, `--persistsd on/off`, `--immediatesave on/off`, `--persiststat` | T-Deck only (persiststat: ESP32)                                                                                   | Sound, keyboard lock, storage behaviour of positions; `--persiststat` prints NVS-only values                  | NVS                                            | -         | none                                              | -   | `keylock` 6966c527 2026-10-01                          | L7302-7360, L3610     |
| `--t5 on/off`                                                                                                                 | BOARD_T5_EPAPER only                                                                                               | E-paper power                                                                                                 | -                                              | -         | none                                              | -   |                                                        | table L786            |

---

### 7. Sensors, weather, telemetry, I/O

Sensor on/off rungs set the `SE`/`S1` registers dirty (`bSensSetting`): the phone gets `SE` and `S1` (`SE.BME/BMP/BMP3/AHT/680/811/SS/LPS33/OW/OWPIN/USERPIN`, `S1.INA226/SHUNT/IMAX/SAMP/SHT/226/226TX/UV/UVF/WIND/WINDP/WINDC`) unless a row says otherwise.

| Cmd                                                                                                                          | Args / syntax                                                                                                               | Effect                                                                    | Persist                           | Reboot | Phone reply                                                                                         | Air | Since               | Cite                         |
| ---------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- | --------------------------------- | ------ | --------------------------------------------------------------------------------------------------- | --- | ------------------- | ---------------------------- |
| `--bmp on` / `--bme on`                                                                                                      | none; ENABLE_BMX280. Mutually exclusive (turning one on clears the other)                                                   | BMP280 / BME280                                                           | NVS (`node_sset` 0x0080 / 0x0100) | -      | J:SE*                                                                                               | -   |                     | L2892, L2923                 |
| `--680 on`, `--811 on`, `--390 on`                                                                                           | none; ENABLE_BMX680 / ENABLE_MC811 / ENABLE_BMP390                                                                          | BME680 / CCS811 / BMP390                                                  | NVS                               | -      | J:SE*                                                                                               | -   |                     | L2954, L2983, L3007          |
| `--bmx off` / `--bme off` / `--bmp off`                                                                                      | none                                                                                                                        | BMx280 and BMP390 off (`--bmx off` also BME680 off)                       | NVS                               | -      | J:SE*                                                                                               | -   |                     | L3032                        |
| `--680 off`, `--811 off`, `--390 off`                                                                                        | none                                                                                                                        | Individual sensors off                                                    | NVS                               | -      | J:SE*                                                                                               | -   |                     | tables L736-738              |
| `--aht20 on/off`, `--sht21 on/off`, `--lps33 on/off`                                                                         | none; guarded by the sensor build flags                                                                                     | Sensor on / off                                                           | NVS                               | -      | J:SE*                                                                                               | -   |                     | table L825, L829, L833       |
| `--uv on/off`, `--wind on/off`                                                                                               | none; ENABLE_LTR390 / ENABLE_WIND (ESP32); other boards print a serial "not supported" note and answer nothing to the phone | UV (LTR390) / anemometer                                                  | NVS (`node_wx_flags`)             | -      | J:SE* (UV/WIND keys in `S1`)                                                                        | -   | a2344886 2026-11-02 | table L817, L821, L3418      |
| `--windpin`                                                                                                                  | `0..48`, pin policy applies (0 = off)                                                                                       | Anemometer GPIO                                                           | NVS                               | -      | J:SE*                                                                                               | -   | a2344886 2026-11-02 | L3181                        |
| `--windcal`                                                                                                                  | `0.1..100` km/h per Hz                                                                                                      | Anemometer calibration                                                    | NVS                               | -      | J:SE* (`S1.WINDC`)                                                                                  | -   | a2344886 2026-11-02 | L3226                        |
| `--onewire on` / `--onewire off`                                                                                             | none; OneWire_GPIO builds                                                                                                   | 1-Wire DSxxxx                                                             | NVS (`node_sset2` 0x0001)         | -      | J:SE*                                                                                               | -   |                     | L3454, L3480                 |
| `--onewire gpio`                                                                                                             | `0..99`; RAK4630 refuses pins <= 2                                                                                          | 1-Wire pin                                                                | NVS                               | -      | J:SE* (`SE.OWPIN`)                                                                                  | -   |                     | L3499                        |
| `--dht`                                                                                                                      | `11` or `22`                                                                                                                | DHT type (1-Wire builds)                                                  | NVS                               | -      | J:SE*                                                                                               | -   | 2ade9625 2026-11-08 | L3548                        |
| `--tempswap on/off`                                                                                                          | none                                                                                                                        | Main sensor sent as outdoor `/O=`                                         | NVS                               | -      | J:SE*                                                                                               | -   | 6e4ea8d9 2026-12-11 | L3436                        |
| `--tempoff in <C>` / `--tempoff out <C>`                                                                                     | float -50..50                                                                                                               | Temperature offset                                                        | NVS                               | -      | `W` (when ble; L4710-4750)                                                                          | -   |                     | L4710, L4732                 |
| `--setpress`                                                                                                                 | none; ENABLE_BMX280                                                                                                         | Latch the sea-level pressure reference at the current altitude            | RAM                               | -      | T (echo)                                                                                            | -   |                     | L3583                        |
| `--ina226 on/off`                                                                                                            | none; ENABLE_INA226                                                                                                         | INA226 power monitor                                                      | NVS (`node_sset3` 0x0800)         | -      | J:SE*                                                                                               | -   |                     | table L796                   |
| `--ina226 tx on/off`                                                                                                         | none                                                                                                                        | INA226 values in the position frame                                       | NVS                               | -      | none (the `bSensSetting` flag is dropped by `return`, section 0.3)                                  | -   | 53e4e853 2026-12-05 | L5018                        |
| `--shunt <ohm>`, `--imax <A>`, `--isamp <0..7>`                                                                              | shunt limited by `ina226cal`, imax limited by 81.9 mV / shunt; ENABLE_INA226                                                | INA226 calibration                                                        | NVS                               | -      | J:SE* (`S1.SHUNT/IMAX/SAMP`)                                                                        | -   |                     | L2592, L2629, L2660          |
| `--softser on/off`                                                                                                           | none; ENABLE_SOFTSER                                                                                                        | Soft-serial port                                                          | NVS (`node_sset2` 0x0400)         | -      | J:SE* (`SE.SS`)                                                                                     | -   |                     | table L839                   |
| `--softser baud <0..1000000>`, `--softser rxpin <0..99>`, `--softser txpin <0..99>`                                          |                                                                                                                             | Soft-serial parameters                                                    | NVS                               | -      | none                                                                                                | -   |                     | L4539-4585                   |
| `--softser send <text>`                                                                                                      |                                                                                                                             | Sends text out of the soft serial                                         | -                                 | -      | none                                                                                                | -   |                     | L4504                        |
| `--softser app` / `--softser app0`                                                                                           |                                                                                                                             | Soft-serial telemetry app mode (`app0` also resets the telemetry counter) | RAM                               | -      | none                                                                                                | -   |                     | L4519, L4530                 |
| `--softser fixpegel <v>`, `--softser fixpegel2 <v>`, `--softser fixtemp <v>`                                                 | short strings                                                                                                               | Fixed values for the soft-serial app                                      | RAM                               | -      | none                                                                                                | -   |                     | L4590-4617                   |
| `--softserdebug on/off`, `--softserread on/off`                                                                              |                                                                                                                             | Soft-serial debug / read                                                  | NVS                               | -      | T (echo, note: `-softserdebug off` / `-softserread off` have ONE dash in the off echo, L4480/L4496) | -   |                     | table L837-838, L4472, L4488 |
| `--analog gpio`                                                                                                              | `1..98`                                                                                                                     | Analog input pin; ANALOG_PIN builds                                       | NVS                               | -      | J:AN                                                                                                | -   |                     | L2426                        |
| `--analog factor/alpha <float>`                                                                                              | any float                                                                                                                   | ADC factor / filter alpha                                                 | NVS                               | -      | J:AN                                                                                                | -   |                     | L2474, L2495                 |
| `--analog slope <0..9.999>`, `--analog offset <0..999 mV>`, `--analog atten <0..3>`                                          |                                                                                                                             | ADC calibration                                                           | NVS                               | -      | J:AN                                                                                                | -   |                     | L2516-2564                   |
| `--analog filter on/off`, `--analog check on/off`                                                                            |                                                                                                                             | ADC filter / periodic check                                               | NVS                               | -      | J:AN                                                                                                | -   |                     | tables L790-793              |
| `--batt factor`                                                                                                              | float                                                                                                                       | Battery ADC factor                                                        | NVS                               | -      | J:SN*                                                                                               | -   |                     | L2687                        |
| `--maxv`                                                                                                                     | `0..20` V                                                                                                                   | 100 % battery voltage                                                     | NVS                               | -      | J:I* (`MAXV`)                                                                                       | -   |                     | L1565                        |
| `--lowbattsleep on/off`                                                                                                      | `on` / `off`; ESP32 with BAT_UVLO_SUPPORT (T-Beam 1W)                                                                       | Deep sleep on low battery                                                 | NVS                               | -      | none                                                                                                | -   | 20f945bd 2026-12-02 | L3070                        |
| `--gpiocontrol on/off`                                                                                                       | ESP32                                                                                                                       | Master switch for free-GPIO control                                       | NVS                               | -      | none                                                                                                | -   | d516b02b 2026-11-07 | L3096                        |
| `--gpio list` / `--gpio <n> on/off/in/release`                                                                               | ESP32; refused when the master is off or the pin class is not allowed                                                       | Free-GPIO read / drive / release                                          | RAM                               | -      | none (serial)                                                                                       | -   | d516b02b 2026-11-07 | L3129                        |
| `--setio <a0..a7/b0..b7> in/out [label]`, `--setio clear`                                                                    | MCP23017 expander pin direction, label up to 15 chars                                                                       | I/O expander configuration                                                | NVS                               | -      | T (echo)                                                                                            | -   |                     | L5854, L5772                 |
| `--setout <a0..b7> on/off/high/low`                                                                                          | pin must be an output                                                                                                       | MCP output level                                                          | NVS                               | -      | T (echo)                                                                                            | -   |                     | L5786                        |
| `--io`                                                                                                                       | none                                                                                                                        | Query                                                                     | -                                 | -      | J:IO                                                                                                | -   |                     | L5767, L8871                 |
| `--parm` / `--unit` / `--format` / `--eqns` / `--values`                                                                     | comma list of 5 (`tm1,..,tm5`); `--parm` with more than 4 commas is replaced by `none`; strings capped at ~50-52 bytes      | APRS telemetry parameter names / units / decimals / equations / values    | NVS                               | -      | none (read back with `--tel`)                                                                       | -   |                     | L8643-8713                   |
| `--ptime`                                                                                                                    | minutes `5..120` (clamped)                                                                                                  | Telemetry interval                                                        | NVS                               | -      | none                                                                                                | -   |                     | L8714                        |
| `--tel`                                                                                                                      | none                                                                                                                        | Query                                                                     | -                                 | -      | J:TM                                                                                                | -   |                     | L8729, L8736                 |
| `--weather` / `--wx`                                                                                                         | none                                                                                                                        | Query                                                                     | -                                 | -      | J:W                                                                                                 | -   |                     | L4754, L8762                 |
| `--aprswx on/off`                                                                                                            | none; ESP32. Refused (serial text) unless a WX call different from the node call is set                                     | APRS-IS weather reports over WiFi                                         | NVS (`node_aprswx`)               | -      | J:SN*                                                                                               | net | f133e09a 2026-10-19 | table L813, L1314, L3258     |
| `--aprswx`                                                                                                                   | none                                                                                                                        | Status (serial)                                                           | -                                 | -      | none                                                                                                | -   |                     | L3258                        |
| `--aprswxint <min>`, `--aprswxcall <CALL-SSID>`, `--aprsis server <host>`, `--aprsis port <1..65535>`, `--aprsis pass <int>` | interval 5..1440; call 1-6 chars + optional SSID; passcode digits (optional leading `-`)                                    | APRS-IS weather settings                                                  | NVS                               | -      | none                                                                                                | net | 063fb2d4 2026-11-09 | L3268-3392                   |
| `--sendaprswx`                                                                                                               | none                                                                                                                        | Send a WX report now                                                      | -                                 | -      | none                                                                                                | net | 063fb2d4 2026-11-09 | L3395                        |

---

### 8. Gateway, mesh, routing, ping

| Cmd                                                  | Args / syntax                                                                                           | Effect                                                                                                 | Persist                   | Reboot                          | Phone reply                                        | Air              | Since               | Cite                                     |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ | ------------------------- | ------------------------------- | -------------------------------------------------- | ---------------- | ------------------- | ---------------------------------------- |
| `--gateway on` / `--gateway off`                     | none                                                                                                    | Gateway flag (HEY destination `HG` vs `H` so neighbours learn it); `on` refused on NRF52_NO_ETH builds | NVS (`node_sset` 0x1000)  | -                               | J:SN* (`SN.GW`)                                    | air (HEY change) |                     | table L742-743                           |
| `--gateway pos` / `--gateway nopos`                  | none                                                                                                    | Gateway forwards / does not forward positions                                                          | NVS (`node_sset2` 0x0100) | -                               | J:SN* (`SN.GWNPOS`)                                | -                |                     | L3629, L3645                             |
| `--gateway srv`                                      | `<code>` one of the codes of the enabled gateway server rows (e.g. `OE/DL/IT/HC/HB`, shown by `--help`) | Gateway server                                                                                         | NVS                       | auto 5 s when the gateway is on | J:SN* (`SN.GWS`)                                   | -                |                     | L3702                                    |
| `--gateway lab`                                      | `<host[:port]>`, INSTR only                                                                             | Lab server (code `LB`), `--gateway srv OE` restores                                                    | NVS                       | auto 5 s                        | J:SN*                                              | -                | 2fe7ebd4 2026-11-01 | L3663                                    |
| `--mesh on` / `--mesh off`                           | none                                                                                                    | Relay foreign frames (stored inverted)                                                                 | NVS (`node_sset2` 0x0020) | -                               | J:SN* (`SN.MSH`)                                   | -                |                     | table L749-750                           |
| `--shortpath on/off`                                 | none; locked in production builds                                                                       | Short path                                                                                             | NVS                       | -                               | `[ERR];locked;shortpath` in production             | -                |                     | table L731                               |
| `--via on/off`                                       | none                                                                                                    | Via-call insertion                                                                                     | NVS (`node_sset2` 0x4000) | -                               | J:SN*                                              | -                |                     | table L781-782                           |
| `--via <CALL[,CALL...]>`                             | up to 39 chars, list validated; empty or `none` clears                                                  | Via call list                                                                                          | NVS                       | -                               | J:SN* (`SN1.VIACALL`)                              | -                |                     | L4246                                    |
| `--nbrrelay off/count/on`, `--nbrsym on/off`         | locked in production builds (fixed `on` and symmetric)                                                  | Neighbour-matrix relay decision                                                                        | NVS (`node_sset4`)        | -                               | `[ERR];locked;<name>` in production, else T (echo) | -                | 6966c527 2026-10-01 | table L758-766                           |
| `--nbrdebug on/off`                                  | none                                                                                                    | Neighbour debug logging                                                                                | NVS                       | -                               | T (echo)                                           | -                | 6966c527 2026-10-01 | table L756                               |
| `--nbrcheck`, `--nbrreset`, `--neighbours` / `--nbr` | none                                                                                                    | Matrix consistency check / clear / dump                                                                | RAM                       | -                               | none                                               | -                | 6966c527 2026-10-01 | L8489, L8500, L8404                      |
| `--mheard` / `--mh`, `--path` / `--hey`              | none                                                                                                    | Heard list / HEY path dump                                                                             | -                         | -                               | none (serial)                                      | -                |                     | L8252, L8351                             |
| `--pingcall`                                         | `<CALL>` or none-like; target validated; tracking mode suppresses it                                    | Ping target (sets `pingtime` default 60 s)                                                             | NVS                       | -                               | none                                               | -                |                     | L4971                                    |
| `--ping start` / `--ping stop`                       | none                                                                                                    | Start / stop periodic pings (`node_pingmax` attempts)                                                  | NVS (`start`)             | -                               | none                                               | air              |                     | L5278, L5298                             |
| `--pingtime <s>` / `--pingmax <n>` / `--pingmax max` | 30..300 s (else 60); 1..5                                                                               | Ping interval / count; locked in production                                                            | NVS                       | -                               | `[ERR];locked;<name>` in production                | -                |                     | L5264, L5306, L5315                      |
| `--ackinfo on/off`                                   | none; **volatile, reset on every phone session end**                                                    | Node sends sender attribution with ACK frames (see Part on ACK frames)                                 | RAM                       | -                               | T (echo)                                           | -                | d46e2904 2026-09-10 | table L744; `phone_commands.cpp:297-301` |
| `--viadebug on/off`                                  | none                                                                                                    | Via debug on serial                                                                                    | RAM                       | -                               | T (echo)                                           | -                |                     | table L773                               |

---

### 9. Store-and-forward (mailbox) and DM retry

Only on boards built with `ENABLE_MSGSTORE` (ESP32-S3, RAK4630). **All replies of this group go to serial / net console only**; over BLE or App Link
a client gets no answer for any of them (confirmed by `docs/commands-store-node.md` and L6097-6370). On other boards only bare `--store` exists
(prints `[STORE];unavailable` on serial); the other rungs are compiled out and answer `--wrong command`. Every command in this group is new
since the baseline: `6966c527` 2026-10-01 (squashed import) unless noted. Not in production lock except `stor on`.

| Cmd                          | Args / syntax                                                                                            | Effect                                                                                                | Persist                                              | Reboot | Phone reply                        | Air                                      | Cite                                                   |
| ---------------------------- | -------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- | ---------------------------------------------------- | ------ | ---------------------------------- | ---------------------------------------- | ------------------------------------------------------ |
| `--store`                    | none                                                                                                     | Mailbox status line on serial                                                                         | -                                                    | -      | none                               | -                                        | L6352                                                  |
| `--store off/own/list/heard` | none                                                                                                     | Store mode. First switch from `off` also prints the RAM / 24-7 warning and free heap                  | own (NVS keys `store_*`, nRF52 file `/msgstore.cfg`) | -      | none                               | -                                        | L6218-6243, L523                                       |
| `--storecall`                | `CALL1,CALL2,...` up to 16 entries, `A-Z0-9` + optional `-1..99`, < 10 chars; `none` clears; bare prints | Set for `list` mode                                                                                   | own                                                  | -      | none (`[STORE];list;<csv>` serial) | -                                        | L6097, L6153                                           |
| `--storetime`                | `1..168` hours (bare prints)                                                                             | Hold time                                                                                             | own                                                  | -      | none                               | -                                        | L6160, L6181                                           |
| `--storeslots`               | `1..50` (bare prints)                                                                                    | Slot count                                                                                            | own                                                  | -      | none                               | -                                        | L6188, L6211                                           |
| `--storenotice on/off`       |                                                                                                          | Sender-visible custody notice (`:sto` text back to the sender)                                        | own                                                  | -      | none                               | air (the notice, when a message is held) | L6246, L6271                                           |
| `--mbox`                     | none                                                                                                     | Mailbox summary and one `[MBOX]` line per held entry                                                  | -                                                    | -      | none                               | -                                        | L6317                                                  |
| `--stor on/off`              | `on` refused in production builds (`[ERR];locked;stor`)                                                  | Announce the mailbox calls to the server (STOR datagram); persisted, forced `0` at boot in production | NVS (`node_stor`)                                    | -      | none (`[STOR];on/off`)             | net                                      | `44016bb5` 2026-10-04; L6285, L6310, `prod_lock.h:131` |

**DM retry has no command.** Every DM is sent once and retried by the TX ring up to 3 times, 40 s apart, with msg_id bits 10-11 XOR the retry
number; an earlier `--dmretry off|3` switch was removed 2026-09-27 (`docs/commands-dm-retry.md`). The phone learns the outcome from ACK frames
(`0x03 failed`, `0x04 held`), not from a command. `grep` of the command ladder finds no `dmretry` rung.

---

### 10. Blocklist

| Cmd           | Args / syntax                                                                                                                                                                                   | Effect                  | Persist                                                                          | Reboot | Phone reply                                                                                                                | Air | Since               | Cite                        |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------- | -------------------------------------------------------------------------------- | ------ | -------------------------------------------------------------------------------------------------------------------------- | --- | ------------------- | --------------------------- |
| `--blockcall` | `<CALL1,CALL2,...>` (a bare CALL blocks all SSIDs), or `none` to clear; up to 16 entries (`BLOCKLIST_MAX`); an invalid entry refuses the whole write. Without argument: read (prints on serial) | Dropped and not relayed | own (`blockListSave()`; on a save failure the list is active but lost at reboot) | -      | none (serial `[BLOCK];list;<csv>`, `[ERR];blockcall;<bad>`); no register carries the list (none found in code, unverified) | -   | 1635ba56 2026-10-24 | L6057, `blocked_calls.h:16` |

---

### 11. Debug, logging, diagnostics

All reply codes are T echo or none. None transmit.

| Cmd                                    | Args / syntax           | Effect                                                         | Persist                   | Phone reply                  | Cite                       |
| -------------------------------------- | ----------------------- | -------------------------------------------------------------- | ------------------------- | ---------------------------- | -------------------------- |
| `--debug on/off`                       | none                    | Debug output (`node_sset` 0x0008)                              | NVS                       | T echo                       | table L752                 |
| `--debug csv` / `--debug man`          | none                    | Output format CSV / manual                                     | NVS (`node_sset4` 0x0001) | T echo                       | L4145, L4161               |
| `--debug en` / `--debug de`            | none                    | Output language                                                | NVS (`node_sset4` 0x0002) | T echo                       | L4177, L4193               |
| `--bledebug on/off`                    | none                    | BLE debug                                                      | NVS (`node_sset3` 0x0004) | T echo                       | table L783                 |
| `--loradebug on/off`                   | none                    | LoRa debug (`node_sset` 0x0200)                                | NVS                       | T echo                       | L4209, L4227               |
| `--wxdebug on/off`                     | none                    | Weather debug                                                  | NVS (`node_sset3` 0x0200) | T echo                       | L4322, L4340               |
| `--txcapture on/off`                   | none                    | Raw TX capture                                                 | NVS (`node_sset4` 0x0008) | T echo                       | table L754                 |
| `--setinfo on/off`, `--setretx on/off` | none                    | Extra serial info lines                                        | RAM                       | none                         | table L723-730             |
| `--setcont on/off`                     | none                    | Verbose serial output                                          | NVS (`node_sset` 0x4000)  | none                         | table L725                 |
| `--setlog on` / `--setlog off`         | none                    | Serial log of received frames; `on` clears any callsign filter | NVS                       | none                         | table L727                 |
| `--setlog <CALL>`                      | callsign, regex checked | Log only that callsign                                         | flag NVS, callsign RAM    | none                         | L1660                      |
| `--help`                               | none                    | Command list, serial only (the BLE branch is commented out)    | -                         | none                         | L1833                      |
| `--id`                                 | none                    | Board identity line (env, hwid, build tag)                     | -                         | none                         | L2100; f33ca458 2026-10-19 |
| `--msgid`                              | none                    | Prints the stored `node_msgid` counter                         | -                         | T `--msgid <n>`              | L2141; 6966c527 2026-10-01 |
| `--dumpsettings`                       | none; nRF52 only        | Dumps the settings store file to serial (secrets masked)       | -                         | T `--dumpsettings ok/failed` | L1746; 6966c527 2026-10-01 |
| `--persiststat`                        | none                    | NVS-only values                                                | -                         | none                         | L7203                      |
| `--showi2c`                            | none                    | I2C scan                                                       | -                         | T (text)                     | L8511                      |
| `--regex`                              | see section 1           |                                                                |                           |                              | L8620                      |

---

### 12. Maintenance: reboot, reset, flash, update

| Cmd                                                                            | Args / syntax                  | Effect                                                                                                                                                               | Persist               | Reboot    | Phone reply              | Air | Since               | Cite                                                    |
| ------------------------------------------------------------------------------ | ------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------- | --------- | ------------------------ | --- | ------------------- | ------------------------------------------------------- |
| `--save`                                                                       | none                           | Forces `save_settings()`                                                                                                                                             | NVS                   | -         | none                     | -   |                     | L2883                                                   |
| `--reboot`                                                                     | none                           | Reboot after 3 s; App Link gets `bye reason=reboot` (close 1001, back 15 s)                                                                                          | -                     | now (3 s) | T `--reboot now`         | -   |                     | L1760                                                   |
| `--cleanflash`                                                                 | none                           | **Factory reset**: sets `node_cleanflash=1`, saves, reboots after 2 s; at boot `clear_flash()` wipes all settings (callsign, WiFi, passwords, TZ resets to CET rule) | clears NVS            | now (2 s) | T `--reboot now`         | -   |                     | L1685, `esp32_main.cpp:1830-1870`, `nrf52_main.cpp:728` |
| `--dfu`                                                                        | none; nRF52 only               | Reboots into the UF2 bootloader after 2 s (board then appears as a USB drive and is offline)                                                                         | -                     | auto 2 s  | T `--dfu now`            | -   |                     | L1723                                                   |
| `--ota-update`                                                                 | none; ESP32 only               | Reboots into the safeboot OTA updater (App Link `bye reason=ota`)                                                                                                    | -                     | now       | none                     | -   |                     | L1810                                                   |
| `--deepsleep`                                                                  | none                           | Deep sleep / System OFF until a button press, radio and WiFi down. App Link `bye reason=deepsleep`                                                                   | -                     | -         | none (link just ends)    | -   |                     | L2232                                                   |
| `--update check`                                                               | none; ESP32                    | Starts a release check                                                                                                                                               | -                     | -         | none (serial `[AU];...`) | net | e4886037 2026-10-05 | L6579, L6670                                            |
| `--update install`                                                             | none                           | Downloads and stages the newest release (checks first if needed); `AU_BLE_PAUSE` builds drop the phone                                                               | staged image          | -         | none                     | net | e4886037 2026-10-05 | L6677                                                   |
| `--update status`                                                              | none                           | Update state line                                                                                                                                                    | -                     | -         | none                     | -   | e4886037 2026-10-05 | L6786                                                   |
| `--update apply`                                                               | none                           | Reboots into the safeboot updater to install the staged image (refused on low battery / no QIO bootloader)                                                           | -                     | now       | none (serial)            | -   | e4886037 2026-10-05 | L6724                                                   |
| `--update stagelan`, `heapgate`, `bleguardcycle`, `forget`, `unstage`          | bench / MC_AU_TEST builds only | Bench variants                                                                                                                                                       | -                     | -         | none                     | -   |                     | L6589-6660                                              |
| `--autoupdate notify`                                                          | ESP32                          | Mode: notify only. `off` removed; `auto` always refused (`[ERR];locked;autoupdate`)                                                                                  | NVS (`node_autoupd`)  | -         | none                     | -   | 7fa84e2c 2026-10-05 | L6463                                                   |
| `--autoupdate delay <0..7>` / `day <off,mon..sun>` / `time <HH:MM>` / `status` |                                | Install schedule                                                                                                                                                     | NVS                   | -         | none                     | -   | 7fa84e2c 2026-10-05 | L905-989, L6463                                         |
| `--updchan prod/dev`                                                           | `dev` only in fork builds      | Update channel                                                                                                                                                       | NVS                   | -         | none                     | -   | 7fa84e2c 2026-10-05 | L6527                                                   |
| `--remotemgmt on/off`                                                          | needs `--passwd`; bare prints  | Receive HMAC-tagged RM1 DMs                                                                                                                                          | NVS (`node_rm`)       | -         | none                     | -   | 839e952b 2026-10-05 | L6376, L6404                                            |
| `--rmstrictsecurity on/off`                                                    | bare prints                    | RM1 rate limits / lockout                                                                                                                                            | NVS (`node_rmstrict`) | -         | none                     | -   | 02d84935 2026-10-10 | L6419, L6444                                            |
| `--spiffs reset`                                                               | HEAP_TEST builds, T-Deck only  | Format SPIFFS                                                                                                                                                        | -                     | -         | none                     | -   |                     | L2359                                                   |

---

### 13. Query commands and the register each triggers

Authoritative map: `src/ext_reg.h:49-53` (`EXT_REG_TABLE`), flag dispatch `L8731-9612`. A query sends its register(s) only when the command
arrived with `ble` true (phone session ready). No query transmits on air.

| Command                                                                                                                               | Register frames returned (TYP)                              | Content                                                                                                                     | Cite                              |
| ------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- | --------------------------------- |
| `--info`                                                                                                                              | `I`, `IS1`, `IS2` (IS2 only when the charge state is known) | `I`: `FWVER`, `CALL`, `ID`, `HWID`, `MAXV`, `BLE`, `BATP`, `BATV`, `CTRY`, `BOOST`, `BPIN`, ...; `IS1`/`IS2` per Part B 1-3 | L2093, L8958-9016                 |
| `--pos`                                                                                                                               | `G`                                                         | `LAT`, `LON`, `ALT`, `SAT`, `SFIX`, `HDOP`, `RATE`, `NEXT`, `DIST`, `DATE` (Part B 11)                                      | L4704, L9444, `sendGpsJson` L9615 |
| `--weather` / `--wx`                                                                                                                  | `W`                                                         | Weather sensor values                                                                                                       | L4754, L8762                      |
| `--tel`                                                                                                                               | `TM`                                                        | APRS telemetry channel values/names                                                                                         | L8729, L8736                      |
| `--io`                                                                                                                                | `IO`                                                        | `MCP23017` state (Part B 13)                                                                                                | L5767, L8871                      |
| `--seset`                                                                                                                             | `SE`, `S1`                                                  | Sensor switches and pins                                                                                                    | L8573, L9467                      |
| `--wifiset`                                                                                                                           | `SW`, `S2`                                                  | WLAN, EXTUDP, own-IP settings                                                                                               | L8578, L9536                      |
| `--nodeset`                                                                                                                           | `SN`, `SN1`, `SN2`                                          | Node flags, TX settings, TZ, gateway, MTU, KISS, ...                                                                        | L8583, L9645                      |
| `--analogset`                                                                                                                         | `AN` (not RAK4631)                                          | ADC settings                                                                                                                | L8588, L9788                      |
| `--aprsset`                                                                                                                           | `SA`                                                        | `ATXT`, `SYMID`, `SYMCD`, `NAME` (Part B 15.2)                                                                              | L8608, L9815                      |
| `--conffin`                                                                                                                           | `CONFFIN`                                                   | End-of-configuration marker (the app sends the six queries above then this)                                                 | L8614, L9837                      |
| `--applink`                                                                                                                           | `AL`                                                        | App Link server state                                                                                                       | L3938, L295                       |
| `--lora`                                                                                                                              | text frame (T)                                              | Frequency, power, BW, SF, CR                                                                                                | L8225                             |
| `--showi2c`                                                                                                                           | text frame (T) when `ble`                                   | I2C scan result                                                                                                             | L8511-8533                        |
| `--msgid`                                                                                                                             | text frame (T)                                              | `--msgid <n>`                                                                                                               | L2141                             |
| `--mheard` / `--mh`, `--neighbours`, `--path`, `--store`, `--mbox`, `--help`, `--wifistat`, `--udpstat`, `--ethstat`, `--persiststat` | none                                                        | serial only                                                                                                                 | section 11                        |

Commands that also refresh a register as a side effect are listed in their rows (`J:SN*`, `J:SE*`, ...). Three of the six configuration registers
can be missing from a node (`AN` on RAK4631, `IS2` without charge info); a client must not wait for them.

---

### 14. Doc/code disagreements (code followed)

Corrected 2026-12-11 after an independent code check (11 items).

| Item                                    | Doc / help says                                                                 | Code does                                                                    | Cite                       |
| --------------------------------------- | ------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | -------------------------- |
| `--setublox`, `--setl76k`               | Help text calls them a command passthrough (`<cmd>`)                            | Only a lowercase `on` sets the flag; any other text clears it                | L1925 (help), L4433, L4452 |
| `--txbw`                                | Help: any bandwidth ("999 kHz")                                                 | Only `125` or `250` accepted; its error text says "MHz"                      | L1880 (help), L6888-6923   |
| `--applink off`                         | `docs/applink-api-contract.md`: the app gets one `AL` frame back                | Over App Link itself nothing is sent (session closes); over BLE `SN*` + `AL` | L3918-3935                 |
| `--help`                                | Prints the full list                                                            | Serial only; the BLE branch is not there, the phone receives nothing         | L1833                      |
| `--webpwd`                              | Settings are echoed back                                                        | The echo is the full command line INCLUDING the password in clear            | L4002-4015                 |
| Store group over phone                  | `docs/commands-store-node.md`: never BLE                                        | Matches: Serial-only                                                         | L6097-6363                 |
| Flags dropped                           | `bWifiSetting`/`bInfo`/`bSensSetting` set by many rungs implies a register push | `return` before the dispatch, so no register (section 0.3)                   | per row                    |
| `--setname` / `--atxt` with `--` inside | none                                                                            | Split by the multi-command parser (section 0.1)                              | L1018-1066                 |

---

### 15. Dangerous commands (recommend a confirmation dialog in any client)

| Class            | Commands                                                                                                                                                                                                                                                                                                                                                                                                                          | Why                                                                                                            |
| ---------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Erase / reflash  | `--cleanflash` (factory reset, 2 s), `--dfu` (nRF52, node becomes a USB drive), `--ota-update` (ESP32, safeboot), `--update apply`, `--update install`, `--spiffs reset` (HEAP_TEST)                                                                                                                                                                                                                                              | Settings lost or node offline until reflashed                                                                  |
| Cuts the link    | `--reboot`, `--deepsleep` (node off until a button press), `--wifiap on/off`, `--netmode`, `--setssid`/`--setpwd`/`--setown*`, `--wifitxpower`, `--setctry`, `--setcall`, `--setnet`/`--sethamnet`/`--setinet`, `--bleshort`/`--blelong`, `--setboostedgain`, `--ble off` (T-Deck), `--applink off`, `--passwd none`, `--btcode`, `--extudp on` (RAK: refused while App Link on), `--gateway srv` (reboot when the gateway is on) | Auto reboot (5-15 s) or the transport closes                                                                   |
| Radio parameters | `--txfreq`, `--txbw`, `--txsf`, `--txcr`, `--txpower`, `--setctry`, `--maxhop`                                                                                                                                                                                                                                                                                                                                                    | Applied at once and saved; a wrong value takes the node off the mesh, only reachable again over the phone link |
| Transmit on air  | `--sendpos`, `--sendtele`, `--sendtrack`, `--sendhey`, `--track on`, `--ping start`, `--storenotice on`, `--kiss tx on`                                                                                                                                                                                                                                                                                                           | Immediate or continuous TX; subject to duty cycle and local rules                                              |
| Secrets / access | `--passwd`, `--webpwd` (echoed in clear), `--remotemgmt on`, `--rmstrictsecurity`, `--kiss on`, `--netconsole on`                                                                                                                                                                                                                                                                                                                 | Opens remote control surfaces                                                                                  |
| Network exposure | `--stor on` (locked in production), `--autoupdate`                                                                                                                                                                                                                                                                                                                                                                                | Server announce, automatic installs (`auto` is always refused)                                                 |

---

### 16. RM1 (remote admin) reachability versus the phone console

RM1 (`docs/rm1-commands.md`) is a separate, closed allowlist of 26 commands carried in HMAC-tagged DMs. It is NOT a subset filter on the phone console:
the phone path accepts every command above. RM1 never reaches: `cleanflash`, `ota-update`, `dfu`, `deepsleep`, `setcall`, `passwd`, `webpwd`,
`btcode`, `setssid`, `setpwd`, `wifiset`, `updrepo`, `updchan`, `autoupdate`, `rm`, `stor`; RM1 arguments containing `;`, `{`, `%` or `--` are refused.
For gps/track/display/gateway/mesh RM1 calls the same ladder (`src/rm_runtime.cpp:115-136`), and `--setname` / `--atxt` via `src/rm_exec_write.cpp:67`.
Anything that needs only the phone path (a client over BLE or App Link) can therefore do more than a remote node can.

---

### 17. Appendix: bench-only commands (`INSTRUMENT_ENABLED`, L7484-8223)

Compiled only in instrument builds and absent in release firmware (answer `--wrong command` there). A production client must not offer them.
Names: `heap*` (`heaplog`, `heapeat`, `heapwatch`, `heapgap`, `heaptrace`, `heapstep`, `heapsites`, `heapowners`, `heapmap`, `heapprobe`, `heapmarks`),
`wifips`, `autest`, `battprobe`, `cetsrc`, `airgap`, `injectpos`, `injectmsg`, `injectraw`, `rxlatch`, `loratx`, `btn`, `oledstat`, `oledshot`, `oledtext`, `oledlog`,
`tdshot`, `tdpattern`, `udphold`, `clockstat`, `timesrc`, `ethdrop`, `wifidrop`, `touch`, `uistat`, `tab`, `key`, `ball*`, `scroll`, `framedump`, `blink`, `disptest`,
`mapzoom`, `reflush`, `invalidate`, `sdtest`, `audiodbg`, `tft state`, `screencrc`, `playtone`, `instreset`, `srvip`, `ntpsync`, `flashpoke`, `instr`, plus T-Deck bench toggle
rows (`spitrace`, `redrawlog`, `drawer`, `balledge`, `flushfix`, `tft`). `--gateway lab` and `--update stagelan` are in the same class. Instrument builds also lift the
production lock on `nbrrelay`, `nbrsym`, `shortpath`, `pingtime`, `pingmax`, `spec*`, `stor on`.

---

### 18. Commands added since 2026-09-01 (baseline `09cb5f87`)

| Command                                                                                                                                                                                            | Commit              | Date                                                                  |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------- | --------------------------------------------------------------------- |
| `kiss auth`                                                                                                                                                                                        | f0ecb890            | 2026-09-03                                                            |
| `ackinfo`                                                                                                                                                                                          | d46e2904            | 2026-09-10                                                            |
| `kiss` (re-land: on/off/tx/meta)                                                                                                                                                                   | 603bfcea            | 2026-09-20                                                            |
| `airgap`, `battprobe`, `dumpsettings`, `ethmtu`, `keylock`, `mbox`, `msgid`, `nbrcheck`, `nbrreset`, `neighbours`/`nbr`, `nbrdebug`, `nbrrelay`, `nbrsym`, `store*`, `storecall/time/slots/notice` | 6966c527            | 2026-10-01 (squashed import; real authoring date earlier, unverified) |
| `mtu`                                                                                                                                                                                              | e6d28658            | 2026-10-04                                                            |
| `settz`                                                                                                                                                                                            | bcf8f083            | 2026-10-04                                                            |
| `stor`                                                                                                                                                                                             | 44016bb5            | 2026-10-04                                                            |
| `autoupdate`, `updchan`                                                                                                                                                                            | 7fa84e2c            | 2026-10-05                                                            |
| `update`                                                                                                                                                                                           | e4886037            | 2026-10-05                                                            |
| `remotemgmt`                                                                                                                                                                                       | 839e952b            | 2026-10-05                                                            |
| `charge led`                                                                                                                                                                                       | f407c5a5            | 2026-10-08                                                            |
| `rmstrictsecurity`                                                                                                                                                                                 | 02d84935            | 2026-10-10                                                            |
| `setinet on`                                                                                                                                                                                       | 4d6c562a            | 2026-10-12                                                            |
| `setnet` family                                                                                                                                                                                    | cf66ad18            | 2026-10-15                                                            |
| `gpsfilter`                                                                                                                                                                                        | a2381b97            | 2026-10-17                                                            |
| `aprswx on/off`                                                                                                                                                                                    | f133e09a            | 2026-10-19                                                            |
| `id`                                                                                                                                                                                               | f33ca458            | 2026-10-19                                                            |
| `rxlatch` (INSTR)                                                                                                                                                                                  | 7d9b6d74            | 2026-10-23                                                            |
| `blockcall`                                                                                                                                                                                        | 1635ba56            | 2026-10-24                                                            |
| `bl`                                                                                                                                                                                               | ef95563f            | 2026-10-25                                                            |
| `heaplog`, `heapeat`, `wifips` (INSTR)                                                                                                                                                             | b55a5a6a / 5b1e1da8 | 2026-10-25                                                            |
| `gateway lab` (INSTR)                                                                                                                                                                              | 2fe7ebd4            | 2026-11-01                                                            |
| `board led steady`                                                                                                                                                                                 | 42bbe18f            | 2026-11-02                                                            |
| `ble on/off`                                                                                                                                                                                       | b4c41385            | 2026-11-02                                                            |
| `uv`, `wind`, `windpin`, `windcal`                                                                                                                                                                 | a2344886            | 2026-11-02                                                            |
| `autest`, `udphold` (INSTR)                                                                                                                                                                        | 493637e6            | 2026-11-06                                                            |
| `theme` (T-Deck)                                                                                                                                                                                   | f30c6f3c            | 2026-11-07                                                            |
| `gpio`, `gpiocontrol`                                                                                                                                                                              | d516b02b            | 2026-11-07                                                            |
| `bl mode`                                                                                                                                                                                          | 0daf7cd6            | 2026-11-08                                                            |
| `chatfont`, `tdpattern`                                                                                                                                                                            | 9ca52108            | 2026-11-08                                                            |
| `dht`                                                                                                                                                                                              | 2ade9625            | 2026-11-08                                                            |
| `clockstat`, `timesrc`, `oledshot`, `tdshot` (INSTR)                                                                                                                                               | 244cd0c6            | 2026-11-08                                                            |
| `aprswxint`, `aprswxcall`, `aprsis server/port/pass`, `sendaprswx`                                                                                                                                 | 063fb2d4            | 2026-11-09                                                            |
| `ethdrop hw` (INSTR)                                                                                                                                                                               | 8b4d509b            | 2026-11-21                                                            |
| `applink`                                                                                                                                                                                          | ce05f38c            | 2026-11-21                                                            |
| `heapwatch`, `heapgap` (INSTR)                                                                                                                                                                     | 307591a6            | 2026-11-22                                                            |
| `msgwake`                                                                                                                                                                                          | 57acc7c3            | 2026-11-22                                                            |
| `heaptrace` (INSTR)                                                                                                                                                                                | 799aa238            | 2026-11-23                                                            |
| `heapstep`, `heapsites`, `heapowners`, `heapmap`, `heapprobe` (INSTR)                                                                                                                              | 878ebef4            | 2026-11-23                                                            |
| `beep on/off`, `beeptest`                                                                                                                                                                          | 85dbbe9e            | 2026-11-29                                                            |
| `cetsrc` (INSTR)                                                                                                                                                                                   | 933878eb            | 2026-12-01                                                            |
| `lowbattsleep`                                                                                                                                                                                     | 20f945bd            | 2026-12-02                                                            |
| `ina226 tx`, `relaynoise`, `beep pin/led/pol/alarm/time/emgrp/test/clear`                                                                                                                          | 53e4e853            | 2026-12-05                                                            |
| `applinkdebug`                                                                                                                                                                                     | 648675a6            | 2026-12-06                                                            |
| `heapmarks` (INSTR)                                                                                                                                                                                | 1e58d128            | 2026-12-11                                                            |
| `tempswap`                                                                                                                                                                                         | 6e4ea8d9            | 2026-12-11                                                            |

Removed since the baseline: `compress`, `softser test/test0/xml`, bare `setinet`.

---

### 19. Open questions / unverified

- Dates for everything inside the squashed commits `6966c527` (2026-10-01) and `2e874921` (2026-09-01) are import dates, not authoring dates.
- No phone-readable blocklist register exists in the code I found; a client can only write `--blockcall` and cannot read the list back over the phone link (unverified: absence not exhaustively proven).
- Behaviour of an open App Link session after `--passwd <new>` (as opposed to `none`) is unverified.
- Whether `--btcode` takes effect without a reboot is unverified.
- Exact scope of `clear_flash()` at boot after `--cleanflash` is unverified (settings certainly; whether the message store or other own stores are wiped was not read).
- "Flag dropped" rungs (section 0.3) are code reading only, not observed on hardware.
- The 99-byte fragment limit of the multi-command splitter is derived from code (`msg_detail[100]`), not tested.
- Per-board availability of each command is summarised by the guards named in the rows; boards not listed there were not enumerated one by one.

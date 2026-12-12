# Phone interface campaign: end review verdict (2026-12-12)

**18 of 64 candidates survived adversarial verification; none high. Fix wave R1 below, one writer per repo.**
Diffs: MCProxy `143a70b..254cc68`, webapp `51a9c76~1..6d3f364`. Seven finders (real input, secrets, ingest,
webapp spec, webapp state, tests, reuse), six Opus verifiers. Raw candidates and verifier evidence:
`/tmp/p6review/*.md` and `/tmp/p6review/v-*.md` (session scratch).

## Backend (MCProxy)

| #   | Finding                                                                                                                                                                                                                                                                          | Severity |
| --- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------- |
| B1  | `SW.PW` (WLAN password on firmware before 5531e0e3) is not masked: `secret_redact.py:55` treats `PW` as a flag.                                                                                                                                                                  | medium   |
| B2  | DBG console leaks the BLE PIN: `--info` reply line `...BTCODE %06i` (`command_functions.cpp:9170`), `Server PassKeyRequest <%06i>` (`esp32_main.cpp:488`), and with `--bledebug on` whole `D{...}` register JSON with BPIN/WSPWD; `node_console._emit_line` passes them through. | medium   |
| B3  | DEBUG log lines in `ble_client_remote.py:971-974` and `:1019-1031` print registers and the `--webpwd` echo before the masking gate (dev journal only).                                                                                                                           | low      |
| B4  | MH frames without `AGE` (all firmware before 4.41a) are stamped with node local DATE/TIME (was arrival before the campaign); with the new `signal_ts >=` guard and `_is_mh_replay` a node clock ahead blocks signal writes, behind drops every reading. Use arrival without AGE. | medium   |
| B5  | `_is_mh_replay`'s `ts < stored` branch is untested: removing it keeps `mh_ingest_tests` green (mutation run).                                                                                                                                                                    | medium   |
| B6  | `register_types.COMMAND_REGISTERS` is unused; the real sweep is a hard-coded list in `main.py:1196-1208` (three hand-kept copies incl. the webapp's `REFRESH_REGISTERS_SEQUENCE`).                                                                                               | low      |

## Webapp

| #   | Finding                                                                                                                                                                                          | Severity |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------- |
| W1  | Net mode control shows on every WiFi-only ESP32 (no `--netmode` there); Ethernet set is `{53}`, should be `{53, 56}`; HWID 56 in Ethernet mode with empty SSID has its web server tile disabled. | medium   |
| W2  | Store node card hidden on ESP32-S3 boards 40, 51, 53, 57, 58, 61 although the firmware enables the store on every S3.                                                                            | medium   |
| W3  | Weather card: a temp offset outside -50..50 throws after the confirm tracker registered its key; the field spins forever.                                                                        | medium   |
| W4  | App Link state reads `SW.ALPW ?? AL.PW` / `SW.AL ?? AL.ON`; the node never re-sends SW after `--passwd`/`--applink`, so the stale SW value hides the fresh AL one. Prefer AL.                    | medium   |
| W5  | Six danger rules are pinned by no test (`--spiffs reset`, `--wifitxpower`, `--setnet`, `--sethamnet`, `--setinet`, `--ble off`); NodeWifiCard sends `--wifitxpower` without the guard.           | medium   |
| W6  | Builders accept values the firmware refuses silently: `--shunt`, `--imax`, `--aprsis server`.                                                                                                    | low      |
| W7  | Register slots are not cleared on user disconnect, stop or switch to another node/transport; key-presence cards then show node A's battery/App Link on node B (rule pre-existing, amplified).    | low      |
| W8  | NodeNetworkCredentialsCard spec: the invalid-password case asserts only "a toast appeared".                                                                                                      | low      |

## Firmware (report only, no fix here)

- `--txfreq` compares a float argument against double band edges, so `--txfreq 869.525` at 250 kHz (the MeshCom
  standard channel) and `869.5875` at 125 kHz are refused while the band allows them. Reproduction:
  `/tmp/p6review/scratch/txf.mjs`.

## Deferred (backlog B30)

- No way to clear the APRS-WX call (`--aprswxcall -` is accepted by the firmware).
- Rows written before 77baf73 still hold secrets in old wire-log files (never pruned) and stall rows (roll off at 5000).

## Refuted (do not re-investigate)

- Storing the App Link password right after `--passwd` is sent is D5 itself, not a bug.
- The confirm dialog's masking split at `--` matches the firmware splitter.
- The App Link card always appears after a connect: mcapp's sweep sends `--applink`.
- `/api/send` normalises the text before `RecentOutbound` stores it, so the nack match sees the same text.
- N failure events mark N bubbles: `markSendFailed` flips one `sending` bubble per event.
- A raw `D{` hex excerpt never reaches mcapp: ble_service drops the frame before queueing.
- The firmware's 11-character dst cut never applies: mcapp caps dst at 9 (`udp_handler.py:78`).

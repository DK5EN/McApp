# Phone interface gaps: implementation plan (for approval)

**McApp misses three node registers, six MH keys, back-pressure notices and about 44 node commands that firmware
4.41a offers; the Node Admin page shows about 35 register keys not at all and 8 wrongly.** This plan closes them in
six waves, building blocks first. Sources: spec `doc/reference/2026-12-11_2330-meshcom-phone-interface-spec.md`,
audits `doc/plans/2026-12-11_2345-phone-interface-audit-{backend,webapp}.md`. Revised after a plan critic
(23 points, 2026-12-12).

## Decisions (operator, 2026-12-12: D1-D5 as recommended; D2 without a PIN reveal)

| #   | Question                                                                                                                                             | Recommendation                                                                                                                                                                                              |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| D1  | MH `GW` now means "this heard station is a gateway" on every frame; McApp keeps only HEY-frame values.                                               | `GW=1` marks the station a gateway on any frame; `GW=0` never clears a stored 1.                                                                                                                            |
| D2  | The node sends its BLE PIN and web password in clear; McApp replays them to every browser (also internet clients on public-TLS boxes) and logs them. | Strip both from every SSE replay, the RF monitor, stall records and logs (also the `--webpwd`/`--passwd`/`--btcode` command echoes). The PIN card shows "set"; no reveal (operator). |
| D3  | MH `HM` (hops) and `ROLE` could be stored per station (schema migration).                                                                            | Not now: live monitor only, backlog entry.                                                                                                                                                                  |
| D4  | Scope and layout: ten new cards on top of thirteen.                                                                                                  | All ten, in six collapsible sections (Identity & Radio open by default; Position & APRS; Sensors & Weather; Network; Power & Hardware; Maintenance). Cards hide when the node lacks the feature.            |
| D5  | Changing the node's App Link password from the new App Link card ends McApp's own App Link session, and the stored password then fails (no retry).   | The card updates McApp's stored password in the same step; `--passwd none` and `--applink off` over App Link are marked "cuts this connection" and need confirmation.                                       |

## Waves

Writers create test suites only; the orchestrator registers them (`scripts/run_startup_tests.py`) and updates both
size baselines at each gate. Gate (`./scripts/gate.sh`, both repos) after every wave; writers run only their own
tests.

| Wave | What                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | Writers |
| ---- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------- |
| P1   | **Backend registry.** One register-type table (`register_types.py`, byte-identical in ble_service and mcapp, parity test) replaces all four TYP lists (`ble_service/src/main.py:178`, `src/mcapp/ble_protocol.py:1159`, `src/mcapp/main.py:123`, `ble_client_remote.py:1017`); adds `IS2`, `SN2`, `AL`; fixes `ble_hydration_tests` (count, `--info -> IS2`).                                                                                                                                                                      | 1       |
| P2a  | **Webapp data blocks.** Register slots out of pinned `bleStore.ts` into a module (`IS2`/`SN2`/`AL`, SN2 merge rule, clear on disconnect); `boardCaps.ts` (feature by key presence, HWID only for TX power ranges and ESP32/nRF52-only commands); every command builder P4-P5 need (then `firmwareCommands.ts` is frozen); `dangerousCommands.ts` (classes: erase, cuts the link, radio, transmits, secrets, exposure) on the existing `useConfirm`. Runs in parallel with P1.                                                      | 1       |
| P2b  | **Webapp UI blocks.** Masked field with reveal, range input, "absent means unknown" display, six collapsible sections in `BtNodeSettings.vue`, `bleToggleActions.ts` split per group, "Refresh registers" button, `e2e/nodeadmin-layout.spec.ts` with fixtures ESP32, RAK, T114 and a trimmed SN1. Parallel with P1 and P2a (disjoint files).                                                                                                                                                                                      | 1       |
| P3   | **Backend MH + back-pressure + secrets.** Writer 1: `transform_mh` moves to `mh_register.py`; keys `AGE HM ROLE EX NB VIA`; observation time from `AGE` (fixes the Pi-timezone parse); `GW` per D1; HEY frames no longer "invalid"; no subscripts. Owns `storage/ingest.py`. Writer 2: back-pressure notices become `send_failed` (existing webapp path), secrets per D2 (no reveal route); new modules, call sites added by the orchestrator.                                                                       | 2       |
| P4   | **Webapp existing cards** (explicit item lists from the webapp audit §3/§4 1-13): writer 1 radio + GPS (Preamble/BLE fix, MCR `4/x`, MSF, country list, TX power per board, SAT/HDOP/`--postime`, `--nodeset` after radio edits, `--info` after `--setctry`); writer 2 weather + sensors + IO/AN (TOFFO, `--tempoff out`, W keys, `*F` found flags, USERPIN 99, IO and AN display); writer 3 WiFi + PIN + toggles (AP/AL/ALPW, OWN*, masked PIN, LPS33, UV, wind, beep, board LED, msgwake, refusal reasons for EXTUDP/webserver). | 3       |
| P5   | **Webapp new cards**: (1) App Link + network credentials (D5); (2) battery/power + beeper; (3) radio advanced + wind/UV/INA226; (4) remote management + firmware update (owns `BtAdvancedActions.vue`; drops `--autoupdate off/auto`); (5) APRS-IS weather + store node. Section placement is an orchestrator edit.                                                                                                                                                                                                                | 5       |
| P6   | **Docs and close.** CLAUDE.md (MHeard section rewrite incl. `GW`, 244-character trim note), backlog (mc-chat mock lacks the new registers and MH keys; HM/ROLE persistence; 0x7E end-marker check), campaign-end review fan-out over both diffs, dev release, deploy, bench.                                                                                                                                                                                                                                                       | orch.   |

Order: P1 + P2a + P2b in parallel; then P3 (2) + P4 (3); then P5 (5); then P6. At most 5 writers at once; each
runs only its own tests.

## Acceptance per wave

- **P1:** captured-shape `IS2`/`SN2`/`AL` frames reach the cache and the SSE replay; no WARNING per frame; parity
  test pins the two copies.
- **P2a/P2b:** slots fill and clear; the guard fires for every spec C.15 command, also from the custom-command box;
  e2e renders the page for the four fixtures at 390 and 1280 px.
- **P3:** MH vectors (synthetic from the spec's builder table, plus a read-only capture from DK5EN-98 via the RF
  monitor ring) give the same `last_seen` in any Pi time zone; `GW` rule pinned; `QRT ... NOT SENT` yields
  `send_failed` and no chat row; PIN and web password absent from SSE, monitor and stall rows.
- **P4/P5:** vitest per card plus the e2e layout run; the orchestrator checks each changed card in the browser.

## Limits, costs, bench

- Pinned files may not grow (`ble_service/src/main.py`, `src/mcapp/main.py`, `src/mcapp/ble_protocol.py`,
  `src/mcapp/storage/ingest.py`, webapp `src/stores/bleStore.ts`); new code goes into new modules.
- Estimate: 13 writer dispatches of about 25 min, 6 advisor passes, 4 full gates. Wall-clock about 7-8 h.
- Permission prompts: `git commit`, `git push`, `scripts/release.sh 1`, the ssh deploy.
- Nothing transmits during tests. On the bench only query commands run (`--info`, `--nodeset` and the like); any
  command in the guard list (`--sendpos`, `--track on`, `--kiss tx`, `--update`, `--remotemgmt`, `--passwd`, radio
  and WiFi changes) runs only with the operator's go for that command.

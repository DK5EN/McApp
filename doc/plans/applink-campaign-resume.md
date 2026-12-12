# App Link campaign: resume point

Plan: `doc/plans/2026-12-11_1500-applink-transport-plan.md` (sections 3, 6, 7 are binding).

## State

- W0 done: shared types in `ble_types.py`, reasoned disconnect callback, wire limits moved out of `ble_session.py`, HMAC vectors, `websockets` dependency (both locks).
- W1 done: 45b45dd (MCProxy), 9a6d671 (webapp); pure moves, gate PASS, no advisor (mechanical).
- W2 done: applink_proto, fake node, discovery + suites; advisor REWORK (fake node err-before-close, ASCII password, bounds) fixed with fail-before tests; oracle check (firmware applink_client.py vs fake node) passed.
- W3 + W4b done: c5c0037 (ApplinkAdapter 61/61, routes 28/28, register_json move; two advisor passes, last APPROVED; open note: disconnect() after a failed connect overwrites a stop reason in last_disconnect with user/stop, and a disconnect during TCP open waits up to 5 s).
- W4a + W5a + W5b done: 1e66505. Advisor REWORK (stub client AttributeError on password PUT, push-before-connect started its own login, retry loop ignored a foreign stop, getter via protocol registry, route table blind to /api/applink) fixed with fail-before tests; full gate PASS. mcapp-side Wave B tests now in `scripts/ble_mcapp_wave_b_tests.py`.
- W6 done: webapp ead049b, McApp c1688c8. Two advisor passes (REWORK both; second list fixed by the orchestrator) plus a Chrome check against a local stack (`/tmp/applink-stack`, see git history of this doc for the recipe): wrong password (one attempt), takeover + Reconnect, disconnect, tab follows transport; 390 px not reachable in Chrome (500 px floor, no overflow there). Full gate both repos PASS.
- W7 step 2 done: ADR-0023, configuration.md (`BLE_MODE`), CLAUDE.md App Link section, backlog B27 (resume) + B28 (review follow-ups, W6 follow-ups).
- W7 step 3a done: v2.1.30-dev.2 released and live on mcapp.local (slot-1, 2026-12-11 21:41); BLE auto-connect to DK5EN-98 unchanged, no mcapp warnings. mDNS on mcapp.local sees only DK5EN-14 (TDECK+, fw 4.41a, `al: off`); DK5EN-98 is not advertised; no App Link password stored yet.
- W7 step 3b partly done (2026-12-11, DK5EN-98 on fw 4.41a build 20261211-222054, mDNS ok): App Link connect from the GUI ok (login 22:29:50); node settings over App Link ok (I register with the new build arrived while BLE was down); chat IN ok (OE5HWN-12 group message stored as ble_remote); mcapp-ble PSS 40.4 MB with App Link (BLE baseline ~43 MB). Fixed: the dialog did not close after an App Link connect (webapp 67f0e40, not yet released). Found: no clock sync after any connect, pre-existing (backlog B29).
- Operator checks done 2026-12-11: chat OUT ok (operator); node reboot via `--reboot` -> close 1001, reconnect ladder logged in on attempt 1 (15 s), connected 22:41:25. Takeover by phone not run.
- NEXT: dev release with the dialog fix (webapp 67f0e40), deploy, then production when the operator decides.

- W7 step 1 done (2026-12-11): end review, verdict + fix wave R1 in `doc/plans/applink-review-verdict.md` (F1 high: ble_service now enforces private IPv4 on every dial; F2-F7 medium fixed). Committed in both repos.

## Standing instructions

- Orchestrator commits per wave on `development` (both repos separately); no push, release or deploy until W7.
- W7: `/dev-release`, then switch mcapp.local to App Link against DK5EN-98.

## Open

- W6 follow-ups (advisor, deferred): hide the App Link tab until a status frame with the transport keys arrived (old McApp); the BLE connect race still shows the raw "BLE connect request exceeded 45000ms" (predates the wave); the dev-server setup needs the proxy setting `localhost:<port>` because an empty `wsProxyIP` is filled with the hostname without its port (`userSettings.ts:203`).
- Document in W7 (ADR-0023): a user disconnect or cancel after a takeover drops the persisted `stopped_reason` with the device (nothing auto-connects; the "taken over" note is simply gone after a restart).
- W3 notes still open: `disconnect()` after a failed connect overwrites a stop reason in `last_disconnect` with user/stop; a disconnect during TCP open waits up to 5 s.
- Not checked by the W4/W5 advisor: `internet_feed_identity` reads runtime.json on every identity build; `/health` (localhost, unauthenticated) now carries `peer`.

## After the v2.1.30 production release (2026-12-11)

- **W8 (running): node clock sync after every connect** (backlog B29). ble_service runs `set_time()` once per
  successful connect as a background task, in a new `ble_service/src/post_connect.py` called from both connect
  endings in `main.py` (net zero lines, `main.py` is pinned). New suite `scripts/clock_sync_tests.py`, registered by
  the orchestrator. Docs to update at the gate: CLAUDE.md Node Time Zone ("runs ~4.4 s after hello on the HTTP
  connect route"), backlog B29.
- **W9 (running): App Link / BLE interface spec** from firmware v4.41a.12.11 (`3af7f2f0`): three drafts in
  `/tmp/applink-spec/part{A,B,C}.md`, merged by the orchestrator into `doc/reference/`. Then W10: read-only audit
  of McApp (backend + Node Admin page) against the spec; implementation waves get planned from the audit and
  need operator approval. Known already: registers `IS2`, `SN2`, `AL` and many new keys are unhandled; CLAUDE.md's
  MH section is stale (firmware sends up to 20 keys again, `GW` with a new meaning).

## Phone interface campaign (plan doc/plans/2026-12-12_0000-phone-interface-gap-plan.md)

- W8 clock sync committed 7e4f158. Spec + audits aabf99d. Decisions D1-D5 approved 2026-12-12 (D2 without PIN reveal).
- Wave 1 done 2026-12-12: MCProxy c763b72 (register table, sweep adds `--applink`), webapp 51a9c76 (register slots,
  board caps, builders, danger guard, sections). Two advisor rework rounds; full gate PASS, e2e layout 10/10. Not pushed.
- Wave 2 done 2026-12-12: MCProxy 77baf73 (MH via mh_register.py, AGE time, GW per D1, replay guards; back-pressure
  notices -> send_failed with original text, 60 s window; secrets "***" + command masking everywhere incl. wire log,
  stall PIN keys), webapp 78addbc (P4 cards). Two review rounds each; gate PASS, e2e layout 13/13. Not pushed.
- Deferred to P6 docs: CLAUDE.md MHeard section (20 members, GW = neighbour matrix flag on CALL, AGE time),
  back-pressure + secret masking notes; tempswap tile skipped (no register key to read back).
- Wave 3 (P5) done 2026-12-12: webapp 6d3f364, ten new cards in all six sections plus NodePasswordControl (D5 store
  before re-read, "none" refused), secrets masked in confirms, no reveal on node secret inputs, empty-section note.
  One advisor rework round (6 MUST, 6 SHOULD) plus a re-pass APPROVED; gate PASS, e2e layout 13/13. Not pushed.
- Follow-ups (P6 backlog): NodePasswordControl wording says "App Link password" also on boards without App Link
  (advisor SHOULD, cosmetic); tempswap tile; screenshot check covered ESP32 + RAK4631 fixtures via Playwright only.
- P6 docs done 254cc68 (CLAUDE.md MHeard/back-pressure/secrets, backlog B30). Campaign-end review: 64 candidates,
  18 confirmed (verdict doc/plans/phone-interface-review-verdict.md), fixed in MCProxy 70fcbd9 + webapp fbf7eeb
  (advisor rework 1 item fixed by the orchestrator); gate PASS, e2e 13/13. Firmware report on the Desktop:
  firmware-issue-txfreq-float.md.
- Released and deployed 2026-12-12: v2.1.31-dev.1 (slot-1), then v2.1.31-dev.2 (slot-0, 09:07) with a bench fix:
  ble_service's post-connect burst now also sends `--applink` (864b52d); before, the AL register never arrived after an
  auto-connect, reconnect or App Link connect. Read-only bench on DK5EN-98 (App Link, fw 4.41a, Heltec V3): no
  warnings, NRestarts 0, live MH rows seconds old, none in the future, replay on connect wrote no rows; SSE burst
  carries AL (ON 1, PW 1, SES 1), BPIN 0 / WSPWD "" (unset); Node Admin page in Chrome shows all six sections with
  real values, no secret in clear. IS2 absent: correct, the Heltec V3 has no charge controller. No setter was sent.
- Campaign complete. Open: soak, then production when the operator decides; backlog B30; firmware reports on the
  Desktop (WiFi TX power, `--txfreq` float).
- WiFi TX power firmware findings: issue report on the operator's Desktop (firmware-issue-wifi-txpower.md), no fix here.

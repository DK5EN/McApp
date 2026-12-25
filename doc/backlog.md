# Backlog

Deferred tasks with a due date or a data-collection dependency. One section per item; move
resolved items to `doc/archive/` with their outcome.

Spot-checked 2026-11-22 (B15, B20, B21 still open in the code; full verification pass 2026-11-10: `review-log.md`). Closed
items live in `archive/2026-09-28-backlog-closed.md` and `archive/2026-11-10-backlog-closed.md`; B1-B3, B18,
B22 and B24 are closed.

## B4 — does mcapp grow? (memory footprint on mcapp.local)

Open question from plan wave W6, no read of a long-lived process yet. mcapp-ble Pss is flat at ~43 MB.
Baseline: v2.0.16 mcapp Pss 113.4 MB at 46 min and at ~3 h (flat, argues against a leak); v2.0.17-dev.1
85.9 MB at 3 min, 97.3 MB at 47 min (warm-up as large as the 5 MB/day threshold). Measured 2026-09-28
from `/proc/<pid>/smaps_rollup`; the 2026-09-15 note (67 MB at import, 85-95 MB live with 40 MB swapped)
is not comparable.

Read Pss at ~1 h, ~24 h and ~72 h uptime of ONE process (record `systemctl show mcapp -p
ExecMainStartTimestamp` with each figure; any deploy restarts the series). Growth under ~5 MB/day that
flattens closes this as baseline; steady linear growth opens a `tracemalloc` investigation behind a dev
flag. The cheaper source is `stall_events`, whose server context carries `rss_kb`, `version` and `slot`
(RSS, not Pss: a trend source, not a substitute).

## B5 — Winlink over MeshCom

**Goal:** find out what of Winlink's APRSLink command set works over MeshCom from `DK5EN-98`, and
what our stack does with the traffic. Runbook and campaign:
`plans/2026-09-19_1300-winlink-account-and-test-campaign.md`; command reference and firmware
findings: `plans/2026-09-19_1100-winlink-wlnk1-command-test-plan.md`.

### B5a — first real traffic for shipped code (not blocked; operator on air, plan wave W7)

Phases 0 and 1 need no account: ~7 DMs to `WLNK-1` from `DK5EN-98`, about 15 minutes on air,
then an agent checks the live DB, SSE and push. Two things shipped in v2.0.11-dev.3 have no
real-frame evidence yet:

- the bare-APRS-ack filter (`_APRS_ACK_GLOBS`, `storage/query.py`), written from firmware source —
  zero such rows exist in the live DB;
- push payload truncation (`MAX_TEXT_LEN = 120`), since APRSLink's help reply is longer and would
  be the first inbound text to hit the cap in a delivered push.

The digit-less pair key (`isValidPairMember`) needs no Winlink traffic: the same code path is
already live-proven by `APRS2SOTA<>DL8FMA`.

### B5b — account and phases 2-4 (operator decision)

`DK5EN` has no Winlink account and there is no web signup — the account is created by connecting
to the CMS without a password, which then mails you one. Outward-facing; needs the operator's
explicit go-ahead. Declined → close B5b with the reason. Recommended client is Pat's
`darwin_amd64` build under Rosetta.

**Do not** re-open the security posture question casually: APRSLink's challenge/response discloses
three password characters by position, in clear, across the mesh and APRS-IS on every login. The
decision taken is to use a password that protects nothing else.

## B6 — keep an older message's ACK records when its msg_id is reused

Left open on 2026-09-28 by choice: only the read side was fixed then (`?since=` on
`GET /api/messages/{msg_id}/acks`, commits 856348b / webapp 4362bbb).

When a msg_id is reused, the older message's own ACK records are still deleted when the newer
message's first ACK arrives (`_prune_stale_message_acks`, `storage/ingest.py`, called from
`_handle_ack`). The older message's popover therefore shows nothing instead of its real ACKs. The
prune exists because the `message_acks` key `(msg_id, kind, from_call)` carries no message
identity, so without it `INSERT OR IGNORE` swallows the newer message's ACKs (CLAUDE.md, ACK
Attribution). Keeping both needs a schema migration that adds message identity to the key (for
example the bound message row id), and the `?since=` read path then filtering on it.

## B7 — convert MH `DATE`/`TIME` through the node's `SN.UTCOF`

`timestamp_from_date_time()` still assumes the host offset (contract §4, plan D6). With the node
now following its own TZ rule the two can differ. Different code path, deliberately deferred from
the node-TZ campaign.

## B8 — group labels and callsign name overrides in mc-chat

Operator decision 2026-10-25: parity deferred. mc-chat needs the same `proxy:group_labels` event,
`/api/group_labels` and `/api/callsign_info/{call}/override` routes (wire contract in
`plans/2026-10-25_0900-conversation-nav-group-labels-plan.md` §3) and the shipped ICSSW snapshot.
Until then the webapp on an mc-chat backend shows bare group numbers and the editor's writes fail.

## B9 — serialise label writes before their broadcast

`sse_routes/labels.py` `broadcast_labels()` reads the payload and then broadcasts it. Two
overlapping PUTs can broadcast the older payload last, leaving live clients on a stale label map
until the next edit or reconnect. Needs concurrent operator writes, so low risk; an `asyncio.Lock`
around write + read + broadcast closes it.

## B10 — an override on a country-fallback group should inherit the country entry

Editing one field of a number that only resolves through the country fallback (e.g. `2628` →
`262`'s `DL · Deutschland`) creates an `own` label for `2628`; the exact key then beats the
fallback, so the other fields go blank although the editor showed the country values as
placeholders. Fix in `build_label_payload` (`group_labels.py`): treat the 3-digit country entry as
the upstream of an override key that has no exact or range entry, and include it in the GET
`upstream` map so the editor's `mixed` rules apply.

## B11 — allow desktop images on boards with enough RAM

The bootstrap refuses every desktop image (`check_desktop_image`, `bootstrap/lib/detect.sh`),
which is right for a 512 MB Pi Zero 2W and wrong for a Pi 4/5 with 2-8 GB. Decided 2026-10-31:
decide by `MemTotal` (< 1 GB refuse, 1-2 GB warn + confirm, >= 2 GB proceed), and skip the
headless-only tuning (`gpu_mem=16`, `cma-64`, `audio=off`, service disables) on a desktop box.
Concept: `plans/2026-10-31_0830-desktop-image-gate-concept.md`.

## B12 — McApp as a container image (Alpine, GHCR, Traefik)

A single Alpine-based container for NAS owners and advanced admins on any Linux box in the LAN:
uvicorn serves the SPA and the API, Traefik does TLS through labels, UDP 1799 is published
directly, the database lives in a volume, and updates are new image tags from
`ghcr.io/dk5en/mcapp`. Kubernetes is not a supported target (k3s recipe as an appendix).
Concept: `plans/2026-10-31_0830-container-deployment-concept.md`.

Follow-ups from the container test campaign (`plans/2026-10-31_1200-container-test-campaign.md`):

- **Gateway check is wrong as written.** Detect a rewritten source by "source equals the container's
  default gateway (`/proc/net/route`)", not `x.x.x.1` in `172.16/12`: CT4c learned and persisted the
  traefik-net gateway `192.168.97.1` and every UDP frame to the node was lost.
- `/api/timezone` 501 shipped 2026-11-05. The other code changes listed in the concept (learning switch, secret-box binding,
  Node Admin host allow-list, version metadata) are all still open.
- U4 (amd64 image) is unverified: in the OrbStack amd64 VM (QEMU/Rosetta) runc hung on every
  container start, so this is a host limit, not an image finding. Retest on a real x86 host or a NAS.
- iPhone PWA behind Authelia (campaign CT3a-W5, the only open campaign wave) is untested: the phone
  needs `mcapp-test.air-maxx.net` and `auth-test.air-maxx.net` resolved to the test host
  (`192.168.68.58`, the Mac). No router DNS is available; a public A record pointing at the private
  LAN IP would work unless the router filters private answers. Everything else is ready: the Caddy
  `@mcappct` block and the two `/etc/hosts` lines were kept on purpose; start the stack with
  `cd scripts/container-tests/proxy && docker compose --profile authelia up -d` and run the
  checklist in the concept's "Behind your own reverse proxy" section.
- Unexplained: one datagram from `172.17.0.1` during U3 (rootful Docker in a VM); the anti-flap guard
  ignored it.

## B13 — standalone BLE service and LAN auto-discovery

`ble_service` as a native service for any Linux box with a BLE adapter, plus mDNS/DNS-SD so a
McApp server finds BLE services and other McApp instances in the LAN and pairs with them from
the web GUI. Prerequisite for BLE with the container (B12), useful on bare metal too.
Decided 2026-10-31: `mcapp-ble` ships as the first Debian package (signed APT repo); McApp itself
stays on `mcapp.sh` until B12 has shipped. `avahi-daemon` and `libnss-mdns` become bootstrap
dependencies.
Concept: `plans/2026-10-31_0830-ble-service-and-lan-discovery-concept.md`.

Follow-ups from the container test campaign:

- **Bind guard gap.** `run-macos.sh` refuses a non-loopback bind without an API key; the systemd unit
  starts the uvicorn CLI directly, so nothing guards it there. Needs the wave-1 `main()` entry point.
- Shared adapter-contract suite for the bluez and bleak backends (macOS design §7.2), deferred.
- The dev-group `bleak` has no platform marker, so Linux CI installs bleak + dbus-fast. Harmless; fix
  the comment wording.

## B25 — McApp as a desktop app (Windows `.exe`, macOS `.dmg`)

Idea, not scheduled (2026-11-27). Self-contained installer: the webapp as the display, the
backend bundled, using the desktop's internet, UDP and Bluetooth to reach a MeshCom node; a server
mode connects to `mcapp.local` instead. Verdict: Tauri shell + Python sidecar, no GPUI and no Rust
rewrite. Builds on B13's bleak backend. First step is a one-week BLE spike on Windows and macOS.
Concept: `plans/2026-11-27_1944-desktop-app-concept.md`.

## B14 — RM1 update channel switch DEV/MAIN in the Remote view

The firmware gained `upd chan prod|dev` (fork-dev `636e681b`, benched over LoRa on 2026-10-31). McApp
needs the backend shape check, the vectors, the reply handling, and a MAIN/DEV switch on the update
card of the webapp. Work order with contract, file pointers and acceptance criteria:
`plans/2026-10-31_1000-rm1-updchan-requirements.md`.

## B15 — drop lighttpd

Caddy serves the SPA since `SYSTEM_EPOCH` 7 (2026-11-05, LAN template v4). lighttpd is now idle on
a LAN box and only still proxied by public-TLS Caddyfiles on existing boxes and an older slot's
`mcapp.sh`. Removing it saves about 1.5 MB PSS, so this is simplification, not a RAM win. It needs
those Caddyfiles re-rendered first, plus the health checks in `update-runner.py` and `health.sh`. Decided 2026-10-31 alongside it: no Ansible rewrite of the bootstrap, no nginx.
Evaluation: `archive/2026-10-31_1100-ansible-and-web-server-evaluation.md`.

Also fixes B19: with the shipped config lighttpd binds `0.0.0.0:8082` or `[::]:8082` despite `server.bind = "127.0.0.1"`
(seen in a Trixie VM and on a field box; `use-ipv6.pl` is the likely cause). The firewall blocks it, but with the
firewall off the backend is reachable. `health.sh` exempts the port from its warning.

## B16 — webapp follow-ups from the container test campaign

Webapp repo. Found while running McApp behind Traefik/Authelia in a container
(`plans/2026-10-31_1200-container-test-campaign.md`).

- **Load the Browser AI WASM on demand.** 107 MB of the 112 MB bundle are the `litertlm_*.wasm`
  variants, which put the image at 228 MB instead of the 60-80 MB target. Operator decision 2026-10-31.
- **GPS card stops retrying `/api/timezone` after a failure** (501 in the image) and the stall
  reporter skips that path.
- **Answer a 401 with a full-page navigation.** Behind Authelia an expired session turns every XHR
  into a 401; only a top-level navigation reaches the login portal.

## B17 — small follow-ups from the container test campaign

- **`scripts/container-tests/node/node.py info`** reports the node IP as `null` unless the node was
  reset: the IP appears only in the WiFi boot line, not in `--info`.
- **Test flake:** `node_admin_service_tests.case_e_dropped` failed once in the full runner with
  `OSError: Directory not empty` in `TemporaryDirectory` cleanup (a DB write outliving `svc.stop()` /
  `storage.close()`); 0/10 failures alone.

## B20 — `ssl-tunnel-setup.sh` does not fit the current layout

- **Templates not found:** `TEMPLATE_DIR` is `${SCRIPT_DIR}/bootstrap/templates`, but the script lives in `bootstrap/` since `7613e4a`, so a first-time TLS setup likely stops with "Template not found". Read from the code, not run.
- **Stale docs:** fixed 2026-11-10 (`sop/SOP-003-tls-maintenance.md` and `runbook/RB-011-tls-remote-access-setup.md` name `bootstrap/ssl-tunnel-setup.sh` now). RB-011's architecture pictures still show lighttpd on :80 and are flagged as stale.
- **No staged validate:** it installs the Caddyfile before validating, so a broken `/etc/caddy/conf.d` file leaves the new config in place and the script exits.
- **nftables edits:** `sed` on the file and `nft add rule` on `inet filter` ignore the rule that a file with no McApp marker belongs to the operator.

## B21 — small follow-ups from the coexistence campaign

- **Failed reload not retried:** a managed box whose reload failed reads "already configured" on the next run, with the new rules on disk but not live.
- **Port warning noise:** `th dport`, `ip saddr ... drop` before an accept, and a `!` in an iptables comment can warn wrongly. Nothing common is read as allowed by mistake.
- **`bootstrap/templates/nftables.conf` is unused:** the rules are generated in `bootstrap/lib/system.sh`. Remove the file.
- **Stray backup copies in tests:** three bootstrap suites do not set `MCAPP_CONFIG_BACKUP_DIR`, so as root on a dev box they leave temp-path copies in the real folder.

## B23 — P6: confirm auto mode respects the `release.sh 2` allow rule

`fc58264` allows `./scripts/release.sh 2` in the project settings. Whether auto mode honours it is untested: it shows only on the next real production release. Check it then; if it still prompts, the rule's pattern is wrong. The gitignored `.claude/settings.local.json` also allows `./scripts/release.sh:*`, which would mask the test: the check only means something where that local entry is absent.

## B26 — two short blips right after an update restart (v2.1.29 deploy)

Seen in the post-release sweep of v2.1.29 (health log §66, 2026-12-06), both cleared without action:

- **`/health` 502 for about 40 s** while `mcapp` started (Caddy got no answer from the app; 200 from 11:01:47, the runner's health phase).
- **`udp_target_kind` read `config` for about 6 min** after the restart, until the node's first UDP datagram arrived (`identified` from 11:07:30).

Check at a later release whether both are just startup timing: how long the 502 window lasts and whether anything (the webapp, the runner's health check, a client reconnect) treats it as an outage; and whether `config` until first traffic is the intended state or the identification should come back faster (for example from the BLE link or a persisted target).

## B27 — App Link phase 2: session resume

App Link v1.1 can resume a session and replay missed frames; McApp does not use it (ADR-0023). McApp is always on, so a replay can reach past the 60 min dedup window (`storage/constants.py`) and store or push old frames again, and a replayed `{CET}` would count as a fresh beacon in the gateway uptime ledger. Precondition: an age filter on the frame's RX timestamp before ingest, then resume.

## B28 — App Link end-review follow-ups

Deferred from `doc/plans/applink-review-verdict.md`:

- **Re-resolve a stored IP by callsign:** the plan promised one mDNS re-resolve after a failed connect to a stored address (ESP32 IPs change on a new DHCP lease); `applink_discovery.resolve_call` has no caller.
- **Close-code parity:** the App Link error codes exist in ble_service (`APPLINK_ERROR_CODES`) and the webapp (`btConnectErrors.ts`) without a shared vector file; both sides match today.
- **mcapp-side guard on the legacy `connect BLE` command:** ble_service now refuses non-private hosts, so the remaining risk is a request from outside the LAN making the box dial a private LAN host on :8002.
- **Update runner restart order:** it restarts `mcapp` before `mcapp-ble`; mcapp copes since the review, the order is still backwards.
- **Live transport vs state file:** after a failed BLE attempt (no stop) on an App Link box the live transport is BLE while the file still says applink until restart; `/api/ble/status` may show the old address next to the new transport.
- **Scan refusal delay:** a scan refused with `applink_active` still runs `_request`'s default 409 retries (about 3 s).
- **App Link tab on an old McApp:** hide it until a status frame with the transport keys arrived.
- **Raw BLE connect timeout text:** a BLE connect race still shows "BLE connect request exceeded 45000ms" (predates App Link).
- **Dev server proxy setting:** an empty `wsProxyIP` is filled with the hostname without its port (webapp `userSettings.ts:203`), so a local dev stack needs `localhost:<port>` set by hand.

## B29 — node clock sync after a connect: residuals

The main gap is fixed (2026-12-11, W8): ble_service runs `set_time()` once after every successful connect, single-flight per adapter (`ble_service/src/post_connect.py`, suite `scripts/clock_sync_tests.py`). Open, all low impact:

- An explicit Disconnect (`/api/ble/disconnect`) does not cancel a running sync; it then writes the `0x20` frame to a dead link (`write` returns False). Fix: `cancel_clock_sync()` before `disconnect()` once `ble_service/src/main.py` has room (size-pinned).
- The hourly DST watcher (`ble_session.py` `_dst_check_loop`) calls `set_time()` outside the lock (only on a DST change; file size-pinned).
- mcapp's legacy `connect BLE` path still sends `--settime` about 1 s after hello, so that path syncs twice back to back (safe behind the lock; can repeat a `--nodeset` probe). Drop it once nothing uses that path.

## B30 — phone interface campaign follow-ups (2026-12-12)

The phone interface gap campaign (plan `doc/plans/2026-12-12_0000-phone-interface-gap-plan.md`) left these open, all low impact:

- MH `HM` (hops) and `ROLE` are live only (decision D3); storing them per station needs a migration.
- The mc-chat mock knows neither the `IS2`/`SN2`/`AL` registers nor the six new MH keys, so mc-chat parity tests do not cover them.
- No check that a BLE frame ends with the `0x7E` end marker the spec describes.
- Webapp: `NodePasswordControl` says "App Link password" also on boards without App Link (cosmetic); a tempswap tile is missing (no register key reads its state back).
- Own-network fields (`--setownip` etc.) cannot be cleared from the GUI: the node ignores the bare command; how a clear looks needs a hardware check.

## B31 — three-repo review campaign follow-ups (2026-12-14)

The review campaign (verdict `doc/archive/2026-12-13_2030-three-repo-review-verdict.md`, end review `doc/archive/2026-12-14_1200-campaign-end-review-verdict.md`) closed every high and medium finding. Open, all low unless marked:

- **Needs an operator decision:**
  - Push contract v15 (v14 is taken by the MECP alert): write the stricter endpoint rules (host charset, LAN names, `.internal`, 2048 chars, whitespace) and the empty-endpoint status (mc-chat 400, MCProxy pydantic 422, contract 422 `push_endpoint_refused`) into the contract text and vectors. The contract lives in mc-chat; reaching MCProxy needs a `git subtree pull`.
  - Push cap policy (low-medium): 20 unauthenticated subscribes evict every real subscription. v13 requires eviction; refusing new endpoints at the cap is a contract change.
  - DNS-rebinding defence for reads: `/events`, `/api/update/slots`, `/api/read_cursors` answer a foreign Host (Q2 kept reads open).
  - Body limit (P-03, Q9: none for LAN use). T-19 / agent 6F (Q13, not approved).
- **LAN-only routers behind a proxy:** Node Admin, App Link and the internet feed still check `Host` and `Origin`, so a public name is refused (writes also when the proxy rewrites `Host`; ADR-0024 removed only the general write guard).
- **Push:** rows stored before v13 are never re-checked (purge once or check `endpoint_accepted` at delivery, both backends).
- **Bootstrap:** `bootstrap/mcapp.sh` skips the tarball checksum when no `.sha256` is published (fail-open); `MCAPP_SKIP_CHECKSUM=1` is needed for a pinned old release without one (note it in a runbook). `ssh_root_only_box` counts any uid >= 1000 login-shell user, password and keys ignored. Bloat purge is all-or-nothing and no longer autoremoves. Meta and epoch writes rename without fsync (an empty epoch file re-runs every converge step). `deploy_app` does not mark a slot `incomplete` before deploying. Runner `get_slot_meta` keeps a numeric/list `version`; mixed `deployed_at` types can raise `TypeError` in the runner's sorts (`update-runner.py`, pre-existing). `scripts/slot_meta_atomic_tests.py` has 4 mypy errors (scripts/ is not in the gated mypy run).
- **Storage:** hourly rollup overwrite from the never-cleared in-memory partial bucket (`_flush_all_accumulators`, needs > 8 d uptime and a station silent > 8 d; fix: drop buckets older than the current window after the flush). `aggregate_hourly_buckets` INSERT OR REPLACE loses the one straddling hour once after the upgrade. A late `0x03` after `acked` still publishes the compat-floor `failed` event. `main.py` `_handle_messages_page_command` spreads `**page_data` (an allow-list would stop a key overwriting `type`/`dst`/`data`). Same-timestamp floods read whole (RANK page extension). P-21: a numeric-string `alt` is dropped, not coerced.
- **BLE client:** `keepalive_expiry` (5 s) equals uvicorn's keep-alive; consider 2 s.
- **Webapp:** host switch leaves pendingSends bubbles queued and the legacy queue sends via the new host; outbox rows parked for another host are never reclaimed; an unknown `delivery_status` is written as-is; a store-owned `resetBackendScopedState()` in `stores/messages.ts`; `currentBackendHost()` falls back to `location.host` before Pinia is active; `type: 'command'` sends still retry on 5xx; 4xx toast carries no HTTP status; `sendQueueStore.outbox.spec.ts` does not reset the flush timer in `beforeEach`.
- **mc-chat:** origin guard skips any path starting with `/health`; stores the ETag before `_merge` runs; `get_messages_to_classify` / `get_coverage_gaps` keep unclamped internal limits.
- **Tests:** unpinned branches the end-review mutants found: `inbound_clamp` bool/negative/non-finite, `_read_bounded` failure branch, mc-chat `BoundedSession` `stream=True` and `escape_like`, `.tmp` secret file permissions, webapp `applyNextBefore` default and finite guard, `snapshotStatus` held->failed, outbox `bulkPut` host stamping, status 499, `fillsFixGap` incoming half; `telemetry_cache_tests` case label for `hours=99999` is stale; fill-service warm-up has no test; T-09, T-10 (`node_console` no-loss timing flake under load), T-24.

## B32 — user feedback campaign follow-ups (2026-12-19)

The campaign (plan `doc/plans/2026-12-19_1630-user-feedback-improvements-plan.md`) left two of its seven items open:

- **"Radio" or "internet" on each message:** blocked by the firmware (`INET-FLAG-01`). "Via server" must not be used for it, because a gateway sets that mark on pure radio frames too. Later: one field with the states radio, internet and unknown through MCProxy, mc-chat and the webapp at once; a missing flag means unknown.
- **Load a map region in advance (EMCOMM):** needs a map source that permits bulk download. The OpenStreetMap tile server does not; the CARTO and Esri terms are unchecked. An own regional map file is the likely way. The offline half is done: stations, distance and direction work without map images.

## B33 — browser setup follow-ups (2026-12-19)

Plan: `doc/plans/2026-12-19_2000-browser-setup-plan.md`, ADR-0025.

- **Not proven on real hardware:** flashing a card and installing on a Pi, and a real node supplying the callsign during FIRST setup (BLE, App Link, UDP). Proven on mcapp.local 2026-12-19: on an installed box the node supplies callsign and GPS over BLE.
- The history of the "No Filter" view cannot be scrolled back: no backend serves a page for all conversations together. The webapp no longer asks for one.

## B34 — MeshCom 5 app follow-ups (2026-12-19)

Plan: `doc/plans/2026-12-19_1947-mc5-app-finish-plan.md`, ADR-0026.

- **Switch it on in production** once the radio test passed: `MC5_RADIO_TESTED = True` (`src/mcapp/mc5/wiring.py`), release notes, README.
- **Real devices:** recording on an iPhone and an Android phone, and a really refused microphone permission (a test browser cannot produce one).
- An EMCOM text that contains `:ack<digit>` or `:sto<digit>` is still hidden by the acknowledgement filters, which run before the EMCOM rule.
- Kept key revocations live in memory only: a restart before "Send key again" forgets them.

## B35 — MECP emergency codes follow-ups (2026-12-24)

Plan and decisions: webapp `docs/2026-12-24_1000-mecp-plan.md`. Rules: `src/mcapp/mecp.py`, push contract v14, suppression corpus v7.

- **On-air test between two own nodes** (operator decision 2026-12-24: later). Send `MECP/3/D01` as a direct message from one own node to the other, never a MAYDAY and never to a public group. Check on the receiving side: the card with the EXERCISE banner, the original text, and the acknowledgement. It transmits, so ask the operator first and let them name both nodes.
- **A real push on a phone:** the decoded notification is tested in Chromium with a simulated push, not yet on an iPhone or Android phone.
- The stricter endpoint rules planned as "push contract v14" in B31 now need version 15.

## B36 — frame builders and saved nodes follow-ups (2026-12-25)

- **Free GPIO list on the Pins card:** the node knows which pins its board has free (its web page shows them), but no register reports it. Needs a `--getset pins` topic in the firmware. Until then the node refuses a wrong pin and the row says the new value did not come back.
- **Decimals in telemetry:** `--format` is stored by the node and never read when it builds the frame. Offer the field once the firmware uses it.
- **Real node:** saving telemetry and APRS-IS weather settings is tested with the simulated node only. Verified on DK5EN-98 on 2026-12-25: reading all three builders, saving the position interval, App Link login with the node's own password.

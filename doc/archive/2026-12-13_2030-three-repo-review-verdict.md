# Three-Repo Review (MCProxy, mc-chat, webapp) — Fable Verdict

> **Status (2026-12-14): campaign closed.** Waves 0-6 and the end review (wave E1) are committed;
> every high and medium finding is fixed. Open items: McApp `doc/backlog.md` B31. End review:
> `2026-12-14_1200-campaign-end-review-verdict.md`.

**Date:** 2026-12-13. **Reviewed state:** MCProxy `b90d324`, mc-chat `ac87aa0`, webapp `a3b20b2`
(all on `development`). **Status:** review only, no source file was changed. Fix plan:
[`2026-12-13_2100-three-repo-review-impl-plan.md`](2026-12-13_2100-three-repo-review-impl-plan.md).

## 1. Verdict

Both installations are healthy and all gates are green, but the review found defects the green
gates do not see. **Not safe to expose further as is:** one high finding (a web page or LAN host can
make the proxy crash-loop through the push subscription route) and 14 medium findings, three of
them reachable from a browser tab without any login. Nothing found loses stored messages. Nothing
found is being exploited or is failing in production today, as far as the live check can tell.

| Severity   | Count | What is in it                                                                                                                                                                        |
| ---------- | ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| high       | 1     | Push subscribe accepts any URL (P-01)                                                                                                                                                |
| medium     | 14    | Open CORS, no body limit, duplicate transmission on a retry, chart history deleted at every restart, slow unread badge, two release/deploy traps, three webapp bugs, three test gaps |
| low-medium | 8     | Link check against a blocked station, operator software killed or purged by the installer, blocklist drift in mc-chat, two unpinned rules                                            |
| low        | 73    | Hardening, edge cases, cosmetic text, test honesty                                                                                                                                   |

96 findings survived verification. 7 finder claims were refuted outright and 9 more lost a part of
their claim (section 9). 4 are known or by design (section 8).

Method: 14 finders, one angle each (Sonnet, medium; Opus for concurrency), wrote candidates without
seeing each other. 13 verifiers (Opus, medium) then tried to refute every candidate against the real
code, most by running it. I re-checked the sharpest claims myself (section 10). Scratch files with
the full evidence are in `/tmp/fable-review-20261213/` (`verified-*.md`); that folder does not
survive a reboot, so every finding below carries its fix; the high, medium and some low-medium
findings also carry their regression test, the low ones do not (the plan's briefs define those).

## 2. Live installations (2026-12-13 20:07 CET, read-only)

**mcapp.local (MCProxy production): green, zero findings.** Detail: health log §75.

- Version 2.1.33 in slot 2, system epoch 10, schema 48 = `LATEST_SCHEMA_VERSION`. `mcapp`,
  `mcapp-ble`, `caddy`, `lighttpd` active, `NRestarts` 0 on both McApp units, up since 16:06 CET.
- `/health` healthy. UDP source identified, single source, no untrusted IPs, 0 suppressed target
  changes. Node firmware 4.41 a.
- DB 86 MB, WAL 4 MB, 18,752 messages, 152 stations. Last hour: 10 msg, 89 pos, 227 signal rows.
  Classifier version 10, 0 unclassified. Uplink 100 % over 24 h, last beacon 559 s, heartbeat 27 s.
- Journal at warning level, 24 h: no entries, both units. Disk 12 %, about 191 MB available RAM,
  40.8 °C. `vapid.json` and `secret.key` 0600.
- Stall table (leads for this review, all known watch points): `/api/read_cursor` p50 0.74 s with
  543 stalls of 550 calls (finding P-06), `/api/telemetry/yearly` p50 4.4 s (P-08), startup loop lag
  2.6 s in the contract regex compile (P-33).

**rpizero.local (mc-chat): green, one drift.**

- `mc-chat`, caddy, danted, lighttpd active, `NRestarts` 0. The 91 deployed Python and contract
  files are byte-identical to mc-chat `ac87aa0`. `/health` healthy, 0 OOM, ppp0 up, disk 23 %.
- **Drift:** the webapp served there is v2.1.27; the repo is at 2.1.33. Not a defect, but every
  webapp fix below reaches rpizero only with a webapp deploy there.

**Baseline gates:** MCProxy `./scripts/gate.sh` ended `GATE: PASS` (exit 0; includes the webapp
gate). mc-chat: ruff check and format clean, mypy clean on 216 files, pytest 3232 passed, 2 skipped,
7 deselected.

## 3. MCProxy application

### P-01: Push subscribe stores any URL as endpoint (high; mc-chat medium)

- **File:** `src/mcapp/sse_routes/push.py:52` (`endpoint: str = Field(min_length=1)`),
  `src/mcapp/push_send.py:170-178`, `src/mcapp/push_delivery.py` (`_deliver_one`); mc-chat
  `meshcom_mock/api.py:694`, `meshcom_mock/push.py`.
- **Failure scenario:** anyone who can reach `/api/push/subscribe` (LAN host, or a web page in the
  operator's browser through P-02) registers `http://<own host>/x`. On the next chat message the
  proxy POSTs there. The error body is read whole and copied into the exception text and the log: a
  30 MB reply gave 91 MB peak and a 31 MB log string in the verifier's run, on a 512 MB Pi. The row
  is persisted, so the crash repeats after every restart. The proxy can also be pointed at
  `http://127.0.0.1:9/` or any LAN address. Each message's sender, destination and text go to that
  URL (encrypted for the key the attacker supplied).
- **Fix:** (a) bounded read: stream the error response, keep at most 4 KB, log status and host
  only. (b) Validate the endpoint at subscribe time in both backends, as a rule in the shared push
  contract (v13): `https` only, no userinfo, no IP literal, no single-label or `.local` host;
  refusal is a loud 422 that the webapp shows. (c) Cap stored subscriptions (20). An allowlist of
  push services is the stricter alternative (plan, question Q1).
- **Regression test:** a 5 MB error body through `httpx.MockTransport` must give
  `len(str(exc)) < 1024`; a subscribe with `http://127.0.0.1:9/x` must answer 422 and store no row.

### P-02: CORS allows every origin with credentials (medium; also mc-chat)

- **File:** `src/mcapp/sse_handler.py:624-630`; mc-chat `meshcom_mock/api.py:78-81`.
- **Failure scenario:** any web page open in a browser on the LAN can call the API of
  `mcapp.local` and read the answers: send a message on air (`POST /api/send`), read chat history,
  register a push subscription (chain to P-01). Reproduced: a preflight with
  `Origin: https://evil.example` is answered with that origin and
  `access-control-allow-credentials: true`.
- **Fix:** one origin rule. A request may send or change something when it has no Origin, when its
  Origin is a LAN name (`localhost`, a single label, `*.local` and the other suffixes Caddy serves) or
  a loopback, private or link-local IP, when Origin and Host name the same host and that host is a
  LAN name or the box's public TLS name, or when it is a configured dev origin.
  `allow_credentials=False`. The rule refuses (403) state-changing methods from any other origin,
  because CORS headers alone do not stop a simple POST (`/api/stalls/client` accepts `text/plain`).
  "Origin equals Host" alone is not enough: a foreign domain pointed at the box's LAN address (DNS
  rebinding) satisfies it. Do **not** reuse `origin_allowed()` from Node Admin globally: it demands
  Origin == Host and would break the webapp's "McApp hostname" setting (webapp on one box, API on
  another).
- **Regression test:** preflight from `https://evil.example` gets no allow-origin header;
  `https://other-box.local` against Host `mcapp.local` is still allowed; Origin and Host both
  `evil.example` is refused; a `text/plain` POST to
  `/api/stalls/client` with a foreign Origin gets 403.

### P-03: No request body size limit (medium)

- **File:** `src/mcapp/weblite.py`, `src/mcapp/sse_handler.py` (`_create_app`), all four
  `bootstrap/templates/caddy/*`.
- **Failure scenario:** a 19 MB JSON POST to any `/api/*` route drove the process to about 126 MB
  peak in the verifier's run. A few of them in parallel take the proxy down (systemd restarts it).
  Caddy is the only way in (2981 binds 127.0.0.1) and no Caddy template sets a limit.
- **Fix:** a pure-ASGI limit in the app (413 on `Content-Length` over 1 MB, and count streamed
  chunks), which protects every box whatever Caddyfile it has; plus `request_body { max_size 1MB }`
  on the `/api/*` handle of the four Caddy templates. `/events*` and `/update-stream` are untouched.
- **Regression test:** a 2 MB POST to `/api/stalls/client` answers 413 and the handler never runs.

### P-04: A retry in the BLE client sends a message twice on air (medium)

- **File:** `src/mcapp/ble_client_remote.py:209-281` (`_request`, `_reset_client`).
- **Failure scenario:** every HTTP error of any request closes the one shared httpx client
  (`_reset_client`) and retries. A `POST /api/ble/send` that is in flight on that client fails with
  it and is retried too, although ble_service already wrote the frame: the message goes out twice.
  Realistic triggers: a keep-alive race (both sides close idle connections after 5 s), a non-JSON
  5xx, a ble_service restart. For an RM1 admin frame the second copy is a counted replay strike on
  the managed node. Reproduced with a real uvicorn.
- **Fix:** never retry a non-idempotent POST (`/api/ble/send`, `/api/ble/settime`,
  `/api/ble/config/save`) except on `ConnectError`/`ConnectTimeout` (provably not sent) and 409;
  `_reset_client` must not close a client other requests use.
- **Regression test:** two concurrent requests against a fake ble_service where the first gets a
  non-JSON 500; the send handler must run exactly once.

### P-05: Every restart deletes signal history that was never rolled up (medium)

- **File:** `src/mcapp/main.py:2744` (startup `prune_messages` without the rollup),
  `src/mcapp/storage/query.py:423-510` and `:576-612`.
- **Failure scenario:** the nightly job rolls 5-minute signal buckets into hourly ones and then
  prunes. The startup path only prunes. A restart at time T deletes every 5-minute bucket of the
  day eight days ago between 03:00 UTC and T, for every station, before any rollup saw them. The
  30-day and 1-year mHeard charts lose up to about 20 h of one day per deploy; with six restarts in
  a day (as on 2026-12-13) only the tail after the last one survives. Reproduced, and the pattern
  shows in the production DB. A second issue: the delete uses the configurable `prune_hours_pos`,
  the rollup the fixed 8 days, so `PRUNE_HOURS_POS < 192` loses buckets even at night.
- **Fix:** call `aggregate_hourly_buckets()` at the top of `prune_messages` itself and drop the
  separate nightly call; delete 5-minute buckets on the rollup's cutoff, not on `prune_hours_pos`.
- **Regression test:** seed 5-minute buckets nine days old, call `prune_messages` alone, assert the
  hourly rows exist. The existing "wrong order" case in `query_tests.py:429-440` must change.

### P-06: The unread count per conversation cannot use its index (medium)

- **File:** `src/mcapp/storage/query.py:866` and around `:892`
  (`COALESCE(m.conversation_key, m.dst) = ?`).
- **Failure scenario:** every time the operator reads a message the webapp POSTs
  `/api/read_cursor`, and the server recounts that conversation with a predicate SQLite cannot
  serve from `idx_messages_convkey_ts`. In production that is 543 stalls of 550 calls, p50 0.74 s.
  It runs off the event loop, so the effect is a late badge, not blocked traffic. This is the root
  cause behind watch point W17.
- **Fix:** not a plain replacement. Use `m.conversation_key = ?` only for key shapes that
  `compute_conversation_key` can produce, keep `COALESCE` otherwise, as one shared clause inside
  `_conv_dedup_subquery`; add migration 49 that backfills `conversation_key` where it is NULL but
  computable (and let `load_dump` write it), so routed results equal the old ones for every key. A
  plain replacement loses 5 legitimately NULL-keyed conversations and rows of `*` and `262`.
  `query.py` is at its size limit.
- **Regression test:** keyed unread equals full-scan unread for every key of a fixture that holds
  NULL-key rows of each shape; `EXPLAIN QUERY PLAN` of the keyed query names the index.

### P-07: Link check ignores the bare-call blocklist rule (low-medium)

- **File:** `src/mcapp/commands/linkcheck.py:211`.
- **Failure scenario:** the list holds the bare entry `NF0JN` (it does, on `main`).
  `start_link_check("NF0JN-7")` passes the exact-match test and transmits `{ping}` DMs to a blocked
  station from an endpoint without login; the pong is then dropped by the ingest blocklist, so the
  check always times out.
- **Fix:** `is_callsign_blocked(call, self.blocked_callsigns)` (`util.py:30`).
- **Regression test:** bare entry in the set, start a check for an SSID of it, assert refusal and
  no outbound frame. New suite file: `linkcheck_session_tests.py` is at its size pin.

### P-08: The yearly telemetry answer is recomputed for almost every caller (low-medium)

- **File:** `src/mcapp/sse_routes/weather.py`, `src/mcapp/telemetry_cache.py`,
  `src/mcapp/telemetry_fill_service.py`.
- **Failure scenario:** a cache entry older than 60 min is rebuilt while the caller waits. The
  yearly view is opened rarely, so 6 of 6 calls stalled (4 to 10 s).
- **Fix:** a longer `max_stale` for the yearly key (24 h), bounded entries; warm the fill service's
  cache once in `run()`.
- **Regression test:** a 2 h old yearly entry is served at once and refreshed in the background.

### MCProxy low findings

Each line: finding, file, what goes wrong, fix. All confirmed unless marked partial.

- **P-09 `!kb <CALL-SSID> del` answers wrongly.** `commands/admin_commands.py:78,88`. With a bare
  entry present it says "unblocked" while the station stays blocked. Fix: answer "still blocked by
  the bare entry".
- **P-10 Far-future `lastSeenUnix` pins an internet position (partial).**
  `internet_positions.py:57`. A timestamp ahead of the clock blocks updates until the next feed
  reset. Fix: reject or clamp more than 300 s ahead.
- **P-11 Back-pressure notice not matched over BLE.** `backpressure.py` (`RecentOutbound.match`).
  `ble_protocol.py:313` strips the trailing space, so a text ending in `"`, `\` or a space never
  matches and the bubble stays pending. Fix: `rstrip()` both sides in the matcher.
- **P-12 Link check accepts a pong from any station.** `commands/linkcheck.py`
  (`_match_by_ping_id`). A third station echoing the id counts as the target's answer. Fix: require
  the frame's origin to be the target.
- **P-13 A forged reply hides a row from the Node Admin gates.** `node_admin_service.py`. A bad-tag
  reply moves the row to `bad_tag`, which the in-flight, lockout and cool-down gates do not count.
  Fix: gates judge a `bad_tag` row by its timestamps.
- **P-14 Push prune on 403 can delete Apple subscriptions (partial).** `push_delivery.py`. A JWT
  claim problem answers 403 and prunes; the default `sub` is not a trigger. Needs a contract
  change. Deferred.
- **P-15 `timeUnix` from the internet feed has no upper bound.** `internet_feed.py:153`. Fix:
  refuse more than one day ahead.
- **P-16 `first_name` returns a degree as the first name (partial).** `qrz_client.py`. `Prof.Dr.`,
  `(FH)`, `MSc`. Cosmetic, manual override exists, needs a migration. Deferred.
- **P-17 An older replayed frame overwrites newer telemetry extras.**
  `storage/telemetry_reconcile.py:459`. Very small reach. Deferred.
- **P-18 Node Admin reply processing is not atomic (partial).** `storage/node_admin.py`,
  `node_admin_service.py`. A write failure between the verified UPDATE and the high-water mark
  drops a held command; the target is not stuck. Fix: one transaction.
- **P-19 Rollup cutoff is not hour-aligned.** `storage/query.py:583`. `INSERT OR REPLACE`
  overwrites one partial hour per station per night. Fix: floor the cutoff to the hour (with P-05).
- **P-20 `POST /api/read_cursor` has no bound on `ts` or `key` (partial).** `schemas.py:225`,
  `sse_routes/prefs.py`. A far-future cursor silences a badge for good. Fix: clamp to now, cap the
  key length.
- **P-21 A string `alt` in a UDP frame raises and drops the frame.** `udp_handler.py:89`. Crafted
  datagram only. Fix: coerce like the other numeric fields.
- **P-22 `_set_identifier_list` fails on a duplicate.** `storage/prefs.py:486`. A list with a
  repeated entry answers 500 and saves nothing. Fix: de-duplicate.
- **P-23 History paging skips rows with the same timestamp at a page edge.**
  `storage/query.py:1022-1097`. Fix: a page always ends on a whole timestamp value (with W-02).
- **P-24 Telemetry cache key takes unbounded `hours` (partial).** `sse_routes/weather.py`. Fix:
  validate the range, 400 otherwise.
- **P-25 Enrichment poll gives up after 200 ms.** `storage/ingest.py`. When the first copy's INSERT
  takes over 300 ms the second transport's half (RSSI or hardware fields) is lost, 4 to 22 rows a
  day. Fix is in the hottest pinned file. Deferred.
- **P-26 A QRZ login can run with the old password after a credential change.** `qrz_service.py`
  (`step`). It then writes `auth_failed=1` over the new credentials. Narrow window. Fix: carry the
  credential generation through the step; clear the wake event before `step()`.
- **P-27 `set_key` can leave the old HMAC key cached.** `node_admin_service.py` (`_get_key`). A
  concurrent cold load repopulates the cache after the pop; every command is then signed wrongly
  and counts as a strike. Fix: per-target generation counter.
- **P-28 `stop_link_check` pops a session started in between (partial).** `commands/linkcheck.py:276`.
  The new check answers "started" and never runs. Fix: pop only the own session.
- **P-29 BLE client requests run without any timeout.** `ble_client_remote.py:209`
  (`timeout=None` overrides the client's 30 s). A hung ble_service hangs the caller for good. Fix:
  `httpx.USE_CLIENT_DEFAULT`.
- **P-30 `replay_stall.py` replays POSTs ten times by default.** `scripts/replay_stall.py`. Rows
  can be planted through `/api/stalls/client`, so a replay can transmit. Fix: GET/HEAD only unless
  `--allow-mutating`, path check.
- **P-31 `secret_box` first-use race.** `secret_box.py` (`_cipher`, `_load_or_create_key`). Two
  threads at first use: 298 `FileExistsError` in 300 trials. Fix: a lock and a read fallback.
- **P-32 Connect burst sorts whole rows (partial).** `storage/query.py`
  (`get_smart_initial_with_summary`). About 2x cost per connect, no visible victim. Deferred.
- **P-33 Contract regex compile blocks the loop at startup.** `main.py`, `classifier_contract.py`,
  `axes_contract.py`. 2.6 s loop lag per start. Fix: load both in threads after
  `install_executor()`.
- **P-34 RM1 vector copy is behind the firmware's.** `src/mcapp/remote_cmd_vectors.json`. Firmware
  `fork-dev` `926ec1bb` added `pins` and `gpio`. A plain re-copy turns `remote_cmd_tests.py` red at
  `:90` and `:266-271`; needs an explicit "not offered" set (plan, question Q4).

## 4. Release, deploy and bootstrap

### D-01: A failed release deletes a remote tag it did not create (medium)

- **File:** `scripts/release.sh:62` (`on_failure`), `:277` (`get_next_dev_tag`).
- **Failure scenario:** the next tag is computed from local tags only. If the remote already has
  that tag (the daily `dev-release.yml` cut it, this clone did not fetch), the push fails and the
  cleanup deletes the remote tag of the other release.
- **Fix:** fetch tags (or take the maximum over `git ls-remote --tags` of both repos) before
  computing; delete a remote tag only for a repo this run pushed to.
- **Regression test:** bare origin that already has the tag, run compute, tag, push and
  `on_failure` from an unfetched clone, assert the origin still has the tag.

### D-02: The served webapp is replaced before the Python environment can fail (medium)

- **File:** `bootstrap/lib/deploy.sh:270-299` (`deploy_webapp` at `:271`, `setup_python_env` at
  `:283`).
- **Failure scenario:** `uv sync` fails (network, disk). The slot is not switched and `mcapp` is
  not restarted, but `/var/www/html/webapp` already holds the new bundle: old backend behind a new
  frontend until a retry succeeds.
- **Fix:** move `deploy_webapp` to just before `swap_current_symlink`.
- **Regression test:** stubbed `uv` exits 2; the served `version.html` must still show the old
  version.

### Deploy low-medium and low findings

- **D-03 A foreign process on UDP 1799 is killed at every deploy (low-medium).**
  `bootstrap/lib/deploy.sh:828-839`. Any listener is SIGTERMed, also an operator's own service.
  Fix: kill only a process running from the slot tree, otherwise warn.
- **D-04 The camera stack is purged with `-y` together with what depends on it (low-medium).**
  `bootstrap/lib/system.sh:135` (`remove_bloat_packages`). An operator's camera software is removed
  on every full run. Fix: simulate first, skip when the purge would take anything outside the
  five-name list or a manually installed package.
- **D-05 `apt-get upgrade` has no conffile policy (low-medium, partial).**
  `bootstrap/lib/packages.sh:249`. A changed conffile stops a full run with dpkg half-configured.
  It does not fail every converge (the step is gated at epoch 8). Fix: `--force-confdef
--force-confold`.
- **D-06 Caddy's sudoers rule is a wildcard `tee` (low, partial).** `bootstrap/lib/packages.sh`
  (`configure_caddy_sudo`). Code execution inside Caddy becomes root through `/home` or
  `/usr/local`; `/etc` and `/usr` stay read-only. Deferred (plan, question Q7).
- **D-07 SSH hardening can lock out a root-only box (low, partial).**
  `bootstrap/lib/system.sh:1764`. Only on a first install where root is the only login. Fix:
  `PermitRootLogin prohibit-password` when no other user can log in.
- **D-08 A failed deploy leaves a slot activatable without a venv.** `bootstrap/lib/deploy.sh:76,106`,
  `scripts/update-runner.py`, `src/mcapp/sse_handler.py:736`. Fix: mark the slot incomplete before
  deploying, refuse activation without `.venv/bin/mcapp`, never pick the active slot as target.
- **D-09 The tarball checksum is skipped when the `.sha256` download fails.**
  `bootstrap/lib/deploy.sh`. Fix: fail closed, retry the download, explicit
  `MCAPP_SKIP_CHECKSUM=1`.
- **D-10 Bloat removal runs a global `autoremove --purge` (partial).** `bootstrap/lib/system.sh:155`.
  Fix: no autoremove without explicit package names (with D-04).
- **D-11 Epoch marker and slot meta are written without an atomic rename (partial).**
  `bootstrap/mcapp.sh:169`, `bootstrap/lib/deploy.sh:76`, `scripts/update-runner.py:188`. A
  truncated meta file makes `read_slot_info` raise. Fix: temp file and rename; tolerate a broken
  file as an empty slot.
- **D-12 The root update unit runs code from the user-writable slot tree.**
  `bootstrap/templates/mcapp-update.service`. Code execution inside `mcapp` becomes root. Deferred
  (plan, question Q7).

## 5. mc-chat

### C-01: History paging loses rows that share a second with the page boundary (medium)

- **File:** `meshcom_mock/storage.py:2604` (`get_messages_page`, all four branches).
- **Failure scenario:** the page ends in the middle of a second; the next request asks for
  `timestamp < boundary` and the remaining rows of that second are never delivered, while
  `has_more` stays true. Silent, the client cannot tell.
- **Fix:** a page always ends on a whole second (extend with the rest of the boundary second),
  `id DESC` as second sort key. Do not switch to `<=` alone: more than one page of rows in one
  second would loop the webapp forever.
- **Regression test:** `limit + 3` rows in one second across the boundary; two pages must deliver
  all of them exactly once.

### mc-chat low-medium and low findings

- **C-02 The blocklist only ever grows (low-medium).** `meshcom_mock/sperrliste.py:103`. A station
  removed upstream stays blocked until restart, and the refresh is 24 h; MCProxy replaces every
  15 min. Fix: replace, notify on change in both directions, 15 min.
- **C-03 No PN-retry dedup in storage.** `meshcom_mock/storage.py:1943`. Retries with XORed
  `msg_id` bits are stored as separate messages (push already dedups). Fix: port
  `msg_id_retry_variants`, sender-scoped, personal destinations only.
- **C-04 One malformed sensor tag discards the whole position beacon.** `meshcom_mock/decoder.py`.
  `/T=-` (reachable through the 99-character cut) makes the packet "unknown". Fix: a tag parser
  that returns None.
- **C-05 Unbounded `limit` (partial).** `meshcom_mock/storage.py`, `schemas.py`. Fix: clamp in
  storage (ADR-0012: no logic in the MCP layer).
- **C-06 LIKE wildcards in MCP filters.** `meshcom_mock/storage.py` (`_add_prefix_filter`). `%`
  and `_` in a filter match too much. Fix: escape.
- **C-07 Absent fields decoded as measured zero (partial).** `decoder.py`, `bridge.py`. Battery 0
  matches firmware behaviour; `fw_sub` NUL is real. Needs a wire decision for both backends.
  Deferred.
- **C-08 Negative altitude is stored as 0.** `meshcom_mock/decoder.py` (`/A=-00500`). Fix: accept
  the sign.
- **C-09 `/api/read_cursor` stores a bare sidebar key verbatim.** `meshcom_mock/api.py:595`. Only a
  PWA from before 2026-09 sends one. Fix: port `conversation_key_for_sidebar_key`.
- **C-10 MCP auth hardening (partial).** `meshcom_mock/auth.py:89,113`, `mcp_server.py`.
  `verify_bearer("", s, "")` is true (not reachable over HTTP today, h11 strips the header); string
  compare is not constant-time; the first-run password is logged; `load_api_key` writes the key
  before it sets the mode. Fix: refuse empty token and key, `secrets.compare_digest`, log the path,
  atomic 0600 write.
- **C-11 Wrong comment "Caddy does not proxy this path".** `meshcom_mock/main.py:625-629`. rpizero's
  :2981 proxies everything; the bearer check holds. Fix: correct the comment.

## 6. Webapp

### W-01: After a reconnect a message keeps its old delivery state (medium)

- **File:** `src/stores/messages.ts` (duplicate branch for `source === 'initial'`).
- **Failure scenario:** the browser misses a `msg:status` during an SSE gap (phone asleep). The
  reconnect snapshot carries `delivery_status` and `holder`, but for a message already in the store
  the snapshot row is treated as a duplicate and these fields are dropped. A message that was
  delivered, held or failed meanwhile keeps showing the old state until a full reload.
- **Fix:** apply `delivery_status`/`holder` in that branch with the same rank rule as the live
  path (held < failed < acked, equal rank keeps the value).
- **Regression test:** resident message without status, snapshot row with `acked`; assert the
  bubble state changed.

### W-02: Scrolling back stops for good at a run of blocked messages (medium; server and client)

- **File:** webapp `src/stores/messages.ts` (`processMessagesPage`, call sites `:1931`, `:1986`);
  MCProxy `src/mcapp/storage/query.py:1101-1111`, `src/mcapp/main.py:956-988`.
- **Failure scenario:** 50 consecutive rows older than the cursor are blocklisted (a chatty node
  later added to the list). The server answers an empty page with `has_more: true` but no cursor;
  the client asks for the same window again, forever. Everything older is unreachable. Since
  blocking is retroactive, adding a spammer can wall off history.
- **Fix:** the page answer carries `next_before` (timestamp of the oldest raw row scanned); the
  client continues from it. mc-chat emits the same key.
- **Regression test:** a page that filters to empty moves the client's cursor; the following
  request has a smaller `before`.

### W-03: Stations west of Greenwich or south of the equator are plotted mirrored (medium)

- **File:** `src/utils/positionHelpers.ts:57-60` (`parseCoordinate`),
  `src/services/messageProcessor.ts:560-570`, `src/composables/useMarkerClustering.ts:163`.
- **Failure scenario:** the wire has three conventions: MCProxy UDP sends an unsigned value plus
  `W`/`S` flag, mc-chat LoRa sends a signed value plus flag, MCProxy BLE sends signed without
  flag. The map reads the raw value, the distance code negates on the flag without `abs()`.
  Reproduced for 40.7 N 74.0 W: over MCProxy UDP the station is drawn at 74 E; over mc-chat the
  map is right and the distance is 4887 km instead of 6490 km. Stations in UK, IE, PT, ES and
  western FR are affected.
- **Fix:** normalise once at ingest (`-Math.abs` on `S`/`W`), make `parseCoordinate` idempotent,
  send cached rows through the same normaliser.
- **Regression test:** both wire shapes through `processDataElement` give longitude `-74` on the
  map and about 6490 km.

### Webapp low findings

- **W-04 A host switch keeps the previous backend's state.** `src/composables/useConnectionManager.ts`.
  Messages, cursors, blocklist and offline cache of box A stay visible on box B. Fix: clear
  per-backend state on a real host change.
- **W-05 `ALL`/`TIME` conversations land in Direct (latent).** `src/utils/callsignUtils.ts`,
  `src/stores/messages/sidebar.ts:31`. Not seen in production. Fix: treat alias keys as groups
  (with T-24).
- **W-06 A `failed` status that arrives only with the snapshot shows no failure mark.**
  `src/services/messageProcessor.ts` (`processMessage`). Fix: set `send_failed` there (with W-01).
- **W-07 `send_failed` marks an old message with the same text.** `src/stores/messages.ts`. Step 2
  matches own messages by content without a time bound. Fix: 60 s window.
- **W-08 Node Admin judges Pi timestamps against the browser clock (partial).**
  `src/stores/nodeAdmin.ts:182`. Buttons are offered that the server refuses, or Send stays
  blocked; no lockout, the server re-checks everything. Fix: use Pi time.
- **W-09 Queued messages go out on the next host.** `src/services/offlineCache/outbox.ts`,
  `src/stores/sendQueueStore.ts`. After a host switch a parked DM is sent by another node under
  another callsign. Fix: bind outbox rows to their host.
- **W-10 A position frame within 30 s of a fix-less row is dropped whole.** `src/stores/positions.ts`.
  MHeard first, beacon 5 s later: the station stays at 0/0 in this tab. Fix: let coordinates
  through the throttle when the row has none.
- **W-11 The send queue retries after any non-2xx (partial).** `src/stores/sendQueueStore.ts`,
  `src/composables/useSSEClient.ts`. Against mc-chat a 5xx after transmit means up to three more
  transmissions; not reachable on MCProxy. Fix: 4xx fails at once, 5xx goes to the echo gate;
  mc-chat does not answer 500 after it transmitted.
- **W-12 The stall reporter re-posts a rejected batch every 10 s (partial).**
  `src/services/stallReporter.ts`. Permanent against mc-chat (no such route). Fix: drop on a
  permanent 4xx, switch off on 404.
- **W-13 Observed-sessions badges use the browser clock.** `src/stores/nodeAdminObserved.ts`.
  Display only. Fix: Pi time (with W-08).
- **W-14 One recount per newly visible bubble (partial).** `src/composables/useReadMarker.ts:50`.
  Fix: one `mark` per conversation per intersection batch.

## 7. Test-suite audit

A green suite was treated as a claim to check. Registration is complete: 129 MCProxy test modules,
none unregistered, all 132 suite results feed the exit code. 23 mutations were run on a copy of
the repo: 14 turned the suite red as they should, 9 stayed green. The documented rules:

| Rule (MCProxy)                                   | Mutation                                   | Result                    |
| ------------------------------------------------ | ------------------------------------------ | ------------------------- |
| Delivery rank: `failed` must not replace `acked` | only `failed` may overwrite `acked`        | all 5 suites green (T-01) |
| `{CET}` gate: hop count 0                        | hop test removed                           | all 6 suites green (T-02) |
| `{CET}` gate: reject `lora`                      | `lora` test removed                        | green (T-02)              |
| Backup before overwrite                          | backup moved after the write               | green (T-03)              |
| Inline `:ack` match, both halves                 | either half dropped                        | red, 3 vectors each       |
| Node Admin counter, three terms                  | each term dropped                          | red                       |
| Node Admin gate before allocation                | gate moved after, or removed               | red                       |
| Push gate before strip                           | strip first                                | red, 3 checks             |
| Rank guard in the UPDATE                         | guard neutralised, or anything beats acked | red                       |

### Medium and low-medium

- **T-11 mc-chat: the MCP bearer check has no refusal-path test (medium).** `tests/`. With the
  whole check disabled, 28 tests still pass. It is the only gate in front of MCP tools that can
  send on the mesh. Fix: new `tests/test_mcp_auth.py` (401 without, with wrong and with empty
  token).
- **T-12 mc-chat: the UDP receive-error budget is untested (medium).** `meshcom_mock/netutil.py:39`.
  Neutered, 94 tests pass. Fix: `tests/test_netutil.py` and a receive-loop OSError test.
- **T-19 webapp: the service worker's push, click and SKIP_WAITING handlers have no behavioural
  test (medium).** `src/sw.ts`. Fix: move the handlers into `src/pwa/swHandlers.ts` with injected
  dependencies and test them.
- **T-01 MCProxy: "failed must not overwrite acked" is pinned by nothing (low-medium).** A probe
  through the real `store_message` flipped `acked` to `failed` under the mutation. Fix: one case,
  no production change.
- **T-13 mc-chat: `directed_dst_vectors.json` is replayed by no mc-chat test (low-medium).** A
  regex mutant breaks 8 of 33 vectors while 124 classifier tests pass; MCProxy would notice only
  after the next subtree pull. Fix: `tests/test_directed_dst_vectors.py`.

### Low

- **T-02 MCProxy: each half of the `{CET}` uplink gate is unpinned.** `storage/uptime_tests.py`.
  The only rejecting frame is rejected by both halves. CLAUDE.md says the hop rule is pinned by
  three real frames; it is not. Fix: two frames.
- **T-03 MCProxy: the backup-before-overwrite check counts substrings.**
  `scripts/bootstrap_config_backup_tests.py`. A comment containing the name passes. Fix: strip
  comments, assert order.
- **T-04 MCProxy: a skipped suite prints PASS (partial).** `bootstrap_venv_tests.py`,
  `bootstrap_tmpdir_tests.py` and nine no-bash sites. Fix: a missing repo file fails; skips are
  labelled SKIPPED.
- **T-05 MCProxy: the real-app Host-guard test accepts 422.** `src/mcapp/route_table_tests.py`. An
  unguarded duplicate route answered 200 and the suite stayed green. Fix: valid body, exactly 403,
  no duplicate (method, path).
- **T-06 MCProxy: no suite asserts that it ran any case.** `scripts/run_startup_tests.py`. Fix:
  orphan-function check in the gate.
- **T-07 MCProxy: `ack_status` case 20c2 asserts `== []`.** It holds only because of backlog B6; a
  correct B6 fix would fail it. Fix: assert the property.
- **T-08 MCProxy: falsy `msg_id` inputs are not in the `msg_core` corpus (partial).**
- **T-09 MCProxy: blind spots (partial).** File-size checker, `build_config_router` error mapping,
  `last_hop_of` edge inputs. Deferred.
- **T-10 MCProxy: timing-dependent cases (partial).** Flake exposure, already known. Deferred.
- **T-14 mc-chat: three drift tests skip on CI and their fixtures have no hash pin.**
- **T-15 mc-chat: the push v12 base-call rule is tested only on the pure predicate.** With the gate
  reverted to exact matching 149 tests pass.
- **T-16 mc-chat: four tests that cannot fail.** `test_integration.py:253`, `test_api.py:194`
  (passes with a hard-coded "UTC" under `TZ=UTC`), one more in `test_integration.py`, one nit in
  `test_mcp_resources.py`.
- **T-17 mc-chat: a parametrize over an empty contract section skips.** Fix:
  `empty_parameter_set_mark = "fail_at_collect"`.
- **T-18 mc-chat: the admin-control route list is hand-written (nit).**
- **T-20 webapp: coverage floors, `build:strict`, `check:sw` and e2e run on no normal push
  (partial, partly a recorded decision).** `release.sh:787` runs `build:strict`. Fix: add
  `check:sw` to `gate.sh` (plan, question Q6).
- **T-21 webapp: coverage floors sit about 30 points under actual.** `vitest.config.ts`.
- **T-22 webapp: six corpora have no sha pin (partial).** `groupDst`, `hashtagDst`, `directedDst`,
  `optimisticSend`, blocklist and predicates specs. CLAUDE.md tells you to bump an
  `EXPECTED_SHA256` that does not exist for three of them.
- **T-23 webapp: the `ack_match` replay re-implements the production call site.**
- **T-24 webapp: the `conversation_key` corpus is not replayed through `sidebarKeyFor`.** A live
  divergence exists (W-05).
- **T-25 webapp: wall-clock waits in a few specs (partial).** Deferred.

## 8. Known or by design (no action)

- **`/api/send` waits for the BLE write.** The webapp relies on that wait to show "sending" and to
  decide about a re-send (`useSSEClient.ts`).
- **Caddyfile behaviour is pinned only by string tests.** CLAUDE.md says so; an optional
  `caddy validate` step is in the plan (wave 5).
- **`scripts/container-tests/node/test_node.py` is wired into nothing.** Campaign tooling with its
  own README; needs `pyserial`.
- **The e2e suite asserts layout against hand-written mocks.** Stated in the fixtures file.

## 9. Refuted claims (do not re-investigate)

- **SSE client leaks when the browser disconnects before the stream starts.** Refuted: anyio 4.16
  does not cancel a task that has not started, so the generator runs its first step and its
  `finally` removes the client; no code holds `clients_lock` across an await. Reproduced with 0
  leaked clients. The claim would be true under plain `task.cancel()`. (Found twice, by the
  concurrency and the storage/routes finder.)
- **mc-chat: one unparsable push subscription row blocks delivery to all.** Refuted:
  `filter_json` is `NOT NULL` and its only writer stores `json.dumps` of a validated body.
- **Webapp: a duplicate `send_failed` event makes a second failed bubble.** Refuted: each backend
  emits one event per failure; the fall-through for an older acked message with the same text is
  correct.
- **Webapp: ChatContainer timers fire after unmount.** Refuted: both callbacks act through a
  template ref that Vue sets to null; the component is not remounted per conversation.
- **Webapp: the second temperature and humidity channel drops real zeros.** Refuted: 0 is the
  system-wide "no sensor" value, removed by the backend first (`_TM_ZERO_NULL`, `NULLIF`); the
  firmware zero-initialises the field.
- **MCProxy: the telemetry gap fill skips data when a 200 answer is empty.** Refuted: an empty
  list is the normal "no samples" answer; a cut body fails JSON parsing and keeps the cursor; the
  newest 30 min are never requested.
- **mc-chat: the MCP resource parity tests prove nothing.** Refuted: they are parity tests by
  intent; the shared builder is pinned separately.

Parts of confirmed findings that did not hold:

- A direct path to port 2981 that bypasses Caddy (it binds 127.0.0.1).
- "The apt conffile failure breaks every converge" (the step is gated at epoch 8).
- "The epoch-10 converge newly disables root login" (documented since January).
- "A stopped link check leaves an orphan driver that keeps pinging" (it dies at once).
- "Browser clock skew in Node Admin causes a lockout or a second frame on air" (the server
  re-checks every gate).
- "The slow `/api/classifier/templates` is caused by the connect burst" (own connection, idle
  pool; more likely cold reads after six restarts).
- "`/api/telemetry/fill` is slow because of queue time" (cold inline refresh after a restart,
  watch point W29).
- "mc-chat drops the datagram on a receive error" (covered by `test_storage_lock_retry.py:429`).
- "A narrowed unread query costs the same as a full scan" (about one fifth).

## 10. What I checked myself

- P-02: reproduced the origin echo with the same middleware settings
  (`200 https://evil.example true`).
- P-01: read `push_send.py:170-178` (whole body into the exception text) and `push.py:52` (no
  endpoint check).
- P-04: read the retry loop: `_reset_client()` on every `httpx.HTTPError`, no method check,
  `timeout=None` when no request timeout is given (P-29).
- P-05: startup call at `main.py:2744` without the rollup; nightly path at `:3156` with it and a
  comment that explains why the order matters.
- P-07: exact-match test at `linkcheck.py:211`.
- D-02: call order at `deploy.sh:270-299`.
- W-03: `parseCoordinate` without `abs()`, map code reading raw `p.lon`.
- Contract parity: 21 of 22 shared artefacts are identical across the repos (six MCProxy-canonical
  corpora, the suppression, dedup, push v12, command, classifier and axes contracts, both subtrees,
  the `weblite` copies, the ruff sections). The only drift is P-34.

Everything else rests on the verifiers' runs, not on mine.

## 11. Not covered

- DRY, simplification and architecture angles (not run).
- mc-chat: `hey.py`, SSE fan-out, migrations, `classify.py`.
- MCProxy: `bootstrap/lib/config.sh`, `sd-card.sh`, `ssl-tunnel-setup.sh`; a field-by-field parity
  check of the `wire:frame` envelope; `ble_service` beyond its HTTP client side and the files the
  services finder read.
- No finding was tested on the Pis; every reproduction ran on the Mac.
- Timings from the Mac are ratios, not Pi milliseconds.

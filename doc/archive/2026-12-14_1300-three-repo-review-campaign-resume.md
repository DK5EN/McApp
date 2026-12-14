# Three-Repo Review Campaign — Resume Point

Read this first after a compaction or in a new session. Keep it to one screen.

- **Verdict:** `doc/archive/2026-12-13_2030-three-repo-review-verdict.md` (96 findings, ids P-, D-, C-, W-, T-).
- **Plan:** `doc/archive/2026-12-13_2100-three-repo-review-impl-plan.md` (waves, file ownership, gates).
- **Skills:** `/orchestrate-waves` for dispatch, `/fable-review` §4 for the advisor gate.

## State

- **Campaign status: CLOSED 2026-12-14.** Waves 0-6 and the end review are committed on
  `development` in all three repos, not pushed. End-review fix wave E1: MCProxy `22cbfca`, mc-chat
  `b1cafa4`, webapp `be96b5a`. Sweep gate: MCProxy `GATE: PASS` (incl. webapp gate), mc-chat 3436
  passed + mypy clean.
- **Open items:** McApp `doc/backlog.md` B31 (mc-chat REV-01, webapp B8 point at it). Four need
  an operator decision: push contract v14 (needs a `git subtree pull`), push cap policy, read
  protection against DNS rebinding, body limit.
- **Next steps (operator-started):** push the three repos; `/dev-release` and the deploy to
  `mcapp.local`; then `/ai-ops` checks `/api/read_cursor` stalls, the yearly telemetry call and
  the startup loop lag against health log §75; the operator checks sending from the webapp under
  each name the box is reached by (Q2) and the iPhone update banner.
- **Documents:** all in `doc/archive/`: verdict `2026-12-13_2030-three-repo-review-verdict.md`,
  plan `2026-12-13_2100-three-repo-review-impl-plan.md`, end review
  `2026-12-14_1200-campaign-end-review-verdict.md`, this file.

## Decisions taken (operator, 2026-12-13)

- Q1-Q8, Q10, Q11: defaults as in plan section 2.
- Q9: no body limit at all (LAN use). Wave 0 measures the largest legitimate body per route and
  reports it; 1H and the Caddy part of 5B are dropped. P-03 goes to the backlog.
- Q11 addendum: a later deploy pushes first (deploy itself is out of scope).
- Q12: moot (no Caddy limit).
- Q13: not approved (high risk); T-19 / agent 6F goes to the backlog.

## Wave-start snapshots

Filled per wave: `git rev-parse HEAD` and `git status --short` of all three repos.

- Wave 0 (2026-12-13): MCProxy `1b05a06`, mc-chat `ac87aa0`, webapp `a3b20b2`; all clean, equal
  to `origin/development`.
- Wave 2 start: MCProxy `254cb9f` (+ docs commit), mc-chat `12c73f2`, webapp `cd05cb1`; all clean.
- Wave 3 start: MCProxy `f8bb83b` (+ docs commit), mc-chat `fb8b7da`, webapp `7b64278`; all clean.
  MCProxy holds an unpushed subtree merge: never plain `git pull --rebase`.
- Wave 4 start: MCProxy `e1721bf` (+ docs commit), mc-chat `515464d`, webapp `44096da`; all clean.
- Wave 5 start: MCProxy `d2020b4` (+ docs commit), mc-chat `a5078b3`, webapp `9f0ca84`; all clean.
- Wave 6 start: MCProxy `75ee326` (+ docs commit), mc-chat `9cfcbfc`, webapp `dc717a7`; all clean.
- Campaign end start (2026-12-14): MCProxy `eb6b82e`, mc-chat `923937b`, webapp `684ac2b`; all
  clean. Lens review: 7 finders write to `/tmp/campaign/endreview/*.md` (correctness x4 per repo
  area, live security, test audit + reversal, parity + concurrency); Opus verification follows.
- End review done: verdict `doc/archive/2026-12-14_1200-campaign-end-review-verdict.md` (E-01..E-18
  fixed in wave E1, rest deferred). Wave E1 dispatched: E1A MCProxy push/cursor/paging, E1D MCProxy
  origin guard + suite-registration check, E1E MCProxy deploy/runner/ssl-tunnel, E1B mc-chat, E1C
  webapp positions + statusPatch, E1F webapp host switch + outbox. Gate: register new suites in
  `run_startup_tests.py`, advisor, sweep gate, then the rest of plan "Campaign end".

## Wave results

- **Wave 1** (2026-12-13): 7 writers, advisor APPROVED with 3 should-fix, all applied (positions panel
  "-74W", `*.localhost` + bare suffix as LAN names in both ports, a test pinning the BLE client's
  in-flight reset). Orchestrator fixes: mc-chat first-run password to a 0600 file
  `mcp_admin_password` (it would otherwise be unrecoverable), mc-chat size ratchet. Proof:
  lenient-origin mutant red on the rebinding rows. Gate: MCProxy `GATE: PASS`; mc-chat
  `pytest -m "not live"` 3275 passed (the `profile/` tests are live-only, CI excludes them).
  Real surface: curl against the launcher; Chrome: W2NYC-1 drawn at -74, Munich unchanged, a
  cross-origin write from the dev origin is accepted, no CORS errors.

- **Wave 2** (2026-12-13): 8 writers, advisor APPROVED with 4 should-fix; 3 applied by the
  orchestrator (push endpoint trailing root dot and IPv4 shorthands `127.1`/`0x7f.0.0.1` refused,
  vectors added to v13 before the copy; webapp live `failed` goes through the same rank rule,
  reason included; `deploy_webapp` before `write_slot_meta`), the 4th (mc-chat blocklist ETag) is
  wave 3 agent 3J. Orchestrator test edits: `node_admin_service_tests` c3/q10 follow P-13/P-18
  (advisor judged legitimate); `deploy_order_tests` ran bash in the repo CWD and left `false/`
  dirs, now `cwd=root`. Contract v13 sha `c789602e...` in all three repos. Proof: rollup suite red
  on old `query.py`, green, red with the rollup call mutated out. Real DB copy: old code lost
  1,264 (192 h) / 14,158 (100 h) signal samples, new code 1 (one-time straddling hour).
  Commits: mc-chat `fb8b7da`; MCProxy `1b10f24` + contract pull `f8bb83b`; webapp `7b64278`.
  Full gate: mc-chat 3313 passed; MCProxy runner exit 0 before the pull; gate.sh after the pull
  red only on `node_console` no-loss timing (see follow-ups). 2G Chrome check moved to the wave 3
  Chrome session (same setup).

- **Wave 3** (2026-12-13/14): 8 writers (3A-3G + 3J). Advisor: 1 must-fix (port_guard.sh aborted
  the bootstrap under `set -eo pipefail` when nothing listens on UDP 1799) + 4 test gaps; fresh
  high rework, advisor APPROVED. Orchestrator: initial-load window ROW_NUMBER -> RANK in both
  backends (seam between initial load and first page; 3C had pinned it as strict xfail), Settings
  'refused' text, suite registration, update-runner/slot_info fixtures now build a venv entry
  point (`update_runner_fixtures.py` split out at the size pin). Proofs: seam red/green in both
  backends; 3J ETag-before-validation mutant red; runner venv-refusal mutant red. Real surface:
  curl on the loopback app (4 refused with 422 `push_endpoint_refused`, FCM/Mozilla/Apple shapes
  accepted, only those stored); Chrome on group 20 seeded 30 old / 60 blocked / 20 new: scroll
  reaches all 30 old, no blocked shown, stops with hasMore false. Gate: mc-chat 3323 passed;
  gate.sh green except `node_console` no-loss (1 of 5 alone at load 13, untouched code).

- **Wave 4** (2026-12-14): 8 writers (4A-4H). Advisor: 1 must-fix (read cursor clamped to
  now+60 s instead of now; the test accepted it) + 4 should-fix, all applied by the orchestrator
  with fail-before tests: QRZ generation bumped after the credential write (G4), router wiring of
  the yearly 24 h limit, webapp Pi clock kept while a switched target waits for `/state`, mc-chat
  read-cursor key verbatim without own callsign. Gate fallout fixed: `telemetry_read_tests`
  requested `hours=99999` (now 400 by P-24) and `relayed_signal_tests` pinned schema `== 48`.
  Proofs: P-20 clamp mutant red, migration 49 backfill-off mutant red, G4 red on old order,
  wiring red without the yearly limit. Real surface: prod DB copy (13 Dec backup, schema 47, 9410
  msg rows, none NULL) migrates 47->49 in 1.4 s; with every key wiped, migration 49 alone refills
  all 9410 identical to ingest; yearly call 0.78 s cold, 2-12 ms from cache (curl and Chrome
  `/wx?range=1y`, chart renders), `hours=999999` -> 400. Gate: `GATE: PASS`; mc-chat 3338 passed.
  Deferred: `telemetry_cache_tests` case label "hours=99999 shares the clamped 744 key" is stale
  (cache-level, still passes); fill-service warm-up has no test; 4C's real-loader gap is ~15 ms
  on the Mac, the source check is the pin; mc-chat `get_messages_to_classify` /
  `get_coverage_gaps` keep unclamped internal limits.

- **Wave 5** (2026-12-14): 8 writers (5A-5C, 5E-5I). Advisor: 3 must-fix (bloat guard read only
  `Remv`, but `apt-get -s purge` prints `Purg`, so it never fired, also found by the real-input
  lens; outbox host lookup threw without an active Pinia, `offlineCache.spec` red; host switch
  kept the old box's paging/sidebar/live-count state) + should-fix (per-row host check in the
  flush, legacy-row test, passwd edge cases, RecursionError in slot meta, converge comment);
  fresh high rework, advisor APPROVED. mc-chat reply-503 item shown unreachable (a reply is only
  sent when the original was suppressed). Orchestrator: outbox rewired to `currentBackendHost()`,
  ALL/TIME page requests without own-call `src` (`isPersonDst`, net zero in `messages.ts`),
  runner `get_slot_meta` kept at its pin (stdlib-only; returns `{}` for `[]`, safety asserted
  as "never raises, never activatable"), `bloat_guard.sh` sourced relative to `system.sh`
  (`SCRIPT_DIR` unset under `set -u` broke `bootstrap_ssh_hardening`), that suite made hermetic
  (it read the host's `/etc/passwd`), suite registration, pins lowered. Proofs: keyed summary
  red on HEAD `query.py` (plan uses `idx_messages_type_timestamp`), green, red with every key
  routed keyed; bloat suite red with a `Remv`-only guard; runner suite red without
  `RecursionError`; alias page spec red on old code and under mutation. Real surface: prod DB
  copy (9410 rows) keyed == full scan; `*` 24->19 ms, group 20 20->14 ms, a DM 11.6->3.4 ms
  (Mac, 3 runs each); Chrome host switch 18080 <-> 18081: 816 old messages replaced by the new
  host's 20, offline cache emptied, the old host's 394 cursors neither shown nor pushed to the
  new host. Gate: `GATE: PASS`; mc-chat 3351 passed.

- **Wave 6** (2026-12-14): 7 writers (6A-6E, 6G, 6H; 6F dropped per Q13). Advisor: 1 must-fix
  (a 4xx on a flushed outbox row was re-queued: re-POSTed for 6 h, blocking younger rows) + should-fix
  (live 5xx parked with no flush trigger, stall reporter off for the session instead of per URL, 4xx
  toast/wait); fresh high rework, advisor APPROVED with S1/S2 applied by the orchestrator (a second
  5xx re-arms the deferred flush; refused outbox row toasts), flush delay 60 s instead of 10 min.
  Orchestrator: T-06 `scripts/check_suite_registration.py` (a suite counts only if its result
  reaches `all_ok`; dict/table registration understood) + gate steps; T-20 `build:strict` +
  `check:sw` and T-21 coverage floors (actual - 3, new `src/pwa/**` glob) in `gate.sh` via
  `test:coverage`; T-04 SKIPPED label in the runner; T-17 `fail_at_collect`; 6D's sha pins moved
  to `tests/test_fixture_sha_pins.py` (two pinned files had grown); 6A's can't-fail publish
  assertion replaced by an exact payload pin; `node_admin_service_tests` a1 replays only offered
  vectors (gate caught it after the P-34 re-copy). CLAUDE.md: `{CET}` per-half pins, sha pins.
  Proofs (orchestrator, /tmp copies): T-01 rank mutant red, T-02 each half red, T-03 both mutants
  red, T-13 regex mutant 8 of 35 red, registration check flags import-only and ungated results,
  S1/S2 red on the pre-fix helper. Gate: `GATE: PASS` (incl. coverage, build, check:sw), mc-chat
  3407 passed. Commits: mc-chat `923937b`, webapp `684ac2b`, MCProxy `82b2099`.

## Open items and follow-ups

- Wave 6 deferred: (a) a late `0x03` after `acked` still publishes the compat-floor `failed`
  event (webapp rank absorbs it); gating that publish on the rank write is a production change,
  backlog. (b) `sendQueueStore.outbox.spec.ts` (pinned) does not reset the scheduled-flush timer
  in `beforeEach`; harmless under per-file module isolation. (c) the 4xx toast carries no HTTP
  status. (d) a `type: 'command'` send on 5xx/network still retries up to MAX_RETRIES (outside
  the chat-only scope). (e) T-09, T-10, T-24 stay deferred as planned.

- Wave 5 deferred: (a) a store-owned `resetBackendScopedState()` in webapp `stores/messages.ts`
  (pinned) so the field list in `backendScope.ts` lives with the store. (b) runner
  `get_slot_meta` keeps a numeric/list `version` (refused by the venv/pyproject checks); mixed
  `deployed_at` types can raise `TypeError` in the runner's sorts (`update-runner.py:216/239`,
  pre-existing). (c) `scripts/slot_meta_atomic_tests.py` has 4 mypy errors (scripts/ not in the
  gated mypy run). (d) `currentBackendHost()` falls back to `location.host` before Pinia is
  active.
- Wave 5 incident: stopping the Chrome-check servers by port also killed a process not started
  by this session (`python3 srv.py 18081 0`, listening on 18081; origin unknown). If another
  session relied on it, it needs a restart.
- Wave 6 read-ahead (scout): firmware `remote_cmd_vectors.json` at `926ec1bb` has sha
  `0fc52e70...` (1149 lines) vs local `4f269c5d...` (981 lines). Verdict cites for T-14, T-16
  and T-20 do not match the current files; re-verify before briefing.

- `bootstrap/mcapp.sh:431-433` skips the tarball checksum when no `.sha256` is published
  (fail-open, same as D-09 was). Backlog at campaign end.
- `MCAPP_SKIP_CHECKSUM=1`: installing a pinned old release without `.sha256` assets now needs it.
  Note in RB/backlog at campaign end.
- `aggregate_hourly_buckets` uses INSERT OR REPLACE: the one hour straddling the last unfloored
  cutoff loses its partial sum once after the upgrade. Summing into the existing row would close
  it. Low; backlog.
- P-21: a numeric-string `alt` ("1234") is dropped, not coerced. Note only.
- Node Admin now reports in-flight/cool-down by `gate_state`; check in wave 3 that the webapp does
  not offer a send the server refuses after a forged reply.
- `node_console` no-loss case (timing, 40 trials, 30 ms yields) is a load flake, not wave 2:
  load-matched A/B with both trees exported to /tmp failed 1 of 6 on the pre-wave tree and 1 of 6
  on HEAD (load 10 to 26, another session's PlatformIO build). It failed the wave 2 gate.sh run;
  every other gate step passed. Candidate for T-10 (timing cases) at campaign end.

- BLE client `keepalive_expiry` (5 s) equals uvicorn's keep-alive; a dropped idle connection now
  fails a send instead of retrying it. Consider 2 s (advisor note, wave 1). Decide at campaign end.
- mc-chat's origin guard skips any path starting with `/health`, MCProxy only `/health` exactly.
  Harmless; noted for the end review.
- Wave 3 advisor notes, deferred: (a) push rows stored before v13 are never re-checked; purge
  once or check `endpoint_accepted` at delivery, both backends. (b) empty endpoint: MCProxy
  answers pydantic's 422, mc-chat its own 400, contract says 422 `push_endpoint_refused`. (c)
  `main.py` `_handle_messages_page_command` spreads `**page_data`; an allow-list would stop a
  future key overwriting `type`/`dst`/`data`. (d) cap eviction and upsert are two statements, two
  concurrent new subscribes can leave 21 briefly. (e) `deploy_app` does not mark the slot
  `incomplete` before deploying (activation is covered by the venv checks). (f) a run of rows
  sharing one timestamp is read whole (RANK, page extension), unbounded only by same-timestamp
  floods. (g) mc-chat stores the ETag before `_merge` runs. (h) `run_startup_tests.py` prints
  `page_cursor` after `messages_page_frame` (cosmetic).
- CORS preflight on the loopback app answered `access-control-allow-methods: GET, POST, OPTIONS`:
  check whether a cross-origin PUT/DELETE from the dev origin is refused (prod is same-origin).
- `/tmp/mcchat-probe.FFso` (wave 0 scout) holds a generated mc-chat MCP admin password in
  `run.log`; deleting it was refused in this session, so the operator should delete it.

## Writer brief template

`/tmp/campaign/rules.md` holds the rules every writer reads first (plan section 3 condensed, plus
the exact run/check commands). Each brief: findings with verdict line ranges, exclusive files with
pins, plan notes, acceptance checks. If /tmp was wiped, rebuild it from plan section 3.

## Local launchers

Never `uv run mcapp`.

- **MCProxy:** `uv run python /tmp/mcapp-launcher/launch.py 18080` from the repo root. Real
  `MessageRouter(storage)` (never started) + `SSEManager("127.0.0.1", port)._create_app()` +
  `uvicorn` on 127.0.0.1, temp DB and `MESHCOM_VAPID_PATH` in a fresh temp dir, callsign DK5EN-98
  (same setup as `route_table_tests.py`). Verified 2026-12-13: `/health`, `/api/status`, `/events`
  answer. If /tmp was wiped, rebuild it from that description. It must call
  `router.register_protocol("sse", manager)`, or every targeted answer (page requests) is dropped.
  `launch_w3.py` seeds group 20 (30 old / 60 blocked from DL9BLK-1 / 20 new); pass
  `BASE_T=1797197554088` so its timestamps match the browser's offline cache from earlier runs.
- **mc-chat:** `H=$(mktemp -d); HOME=$H /Users/martinwerner/WebDev/mc-chat/.venv/bin/python -I
/tmp/mcchat-launcher/shim.py` (port 18765). The shim patches `uvicorn.Config` to bind 127.0.0.1
  (stock `main.py:600` hard-codes 0.0.0.0) and runs `main()` with `--api-only --no-scraper
--api-port 18765`; `HOME` redirects `~/.meshcom-mock` (DB, JWT secret, MCP users). Verified
  2026-12-13: `/health`, `/api/status`, `/events`. Caveat: the startup blocklist loader fetches
  `sperrliste.json` from GitHub (read-only GET, no switch to disable it); no UDP, BLE or MCP traffic.

## Plan critic

Done 2026-12-13 (fresh Opus agent). The changes it caused are listed in plan section 10.

# Three-Repo Review — Fix Implementation Plan

> **Status (2026-12-14): campaign closed.** Waves 0-6 and the end review (wave E1) are committed;
> every high and medium finding is fixed. Open items: McApp `doc/backlog.md` B31. End review:
> `2026-12-14_1200-campaign-end-review-verdict.md`.

**Executes with:** `/orchestrate-waves` (advisor-gated, per `/fable-review` §4).
**Source:** [`2026-12-13_2030-three-repo-review-verdict.md`](2026-12-13_2030-three-repo-review-verdict.md)
(finding ids P-, D-, C-, W-, T- are defined there, each with its fix; a written regression test
only for the high, medium and some low-medium ones).
**Resume point:** [`three-repo-review-campaign-resume.md`](three-repo-review-campaign-resume.md).
**Repos:** MCProxy `/Users/martinwerner/WebDev/MCProxy`, mc-chat `/Users/martinwerner/WebDev/mc-chat`,
webapp `/Users/martinwerner/WebDev/webapp`. Each repo is committed on its own.

## Wave status log

| Wave | Content                                                  | Status | Commits                                                          |
| ---- | -------------------------------------------------------- | ------ | ---------------------------------------------------------------- |
| 0    | Prep: decisions, snapshot, local launchers               | done   | MCProxy `5628a91`                                                |
| 1    | Front door and on-air safety                             | done   | MCProxy `254cb9f`, mc-chat `12c73f2`, webapp `cd05cb1`           |
| 2    | Data integrity; push contract v13 into all three repos   | done   | MCProxy `1b10f24`+`f8bb83b`, mc-chat `fb8b7da`, webapp `7b64278` |
| 3    | Push validation in MCProxy; history paging cursor        | done   | MCProxy `e1721bf`, mc-chat `515464d`, webapp `44096da`           |
| 4    | Efficiency, input bounds, migration 49                   | done   | MCProxy `d2020b4`, mc-chat `a5078b3`, webapp `9f0ca84`           |
| 5    | Unread index routing, installer coexistence, host switch | done   | MCProxy `75ee326`, mc-chat `9cfcbfc`, webapp `dc717a7`           |
| 6    | Test-suite hardening                                     | done   | MCProxy `82b2099`, mc-chat `923937b`, webapp `684ac2b`           |
| End  | Lens review of the whole diff, sweep gate, archiving     | done   | MCProxy `22cbfca`, mc-chat `b1cafa4`, webapp `be96b5a`           |

After wave 3 the high finding and the three browser-reachable medium findings are closed. After
wave 5 every medium product finding is closed. Wave 6 can run later without risk to the others.

## 1. Scope

In the waves: 85 of the 96 findings. Deferred to the backlog, with the reason (the campaign's end
step writes them into `doc/backlog.md` from B31 on, and into mc-chat's `doc/backlog.md`):

| Finding                        | Why not now                                                                                        |
| ------------------------------ | -------------------------------------------------------------------------------------------------- |
| P-14 push prune on 403         | Needs a second contract rule; partial, low. Bundle with the next push contract change.             |
| P-16 `first_name` degrees      | Cosmetic, manual override exists, needs a migration that re-derives stored rows.                   |
| P-17 `merge_extras` order      | Very small reach; call site is in `ingest.py`, the hottest pinned file.                            |
| P-25 enrichment poll           | 4 to 22 rows a day lose one field group; the fix restructures the ingest claim path. Own campaign. |
| P-32 connect-burst window sort | No visible victim; `query.py` is already touched four times in this plan.                          |
| D-06 Caddy sudoers wildcard    | Field-proven setup that `/pi-ops` checks for; removing it needs an operator decision (Q7).         |
| D-12 root update unit          | Needs a root-owned copy of the runner, a new unit and an epoch bump for a low finding (Q7).        |
| C-07 absent fields as zero     | Changes the wire (`null` battery) for both backends and the webapp; needs a decision first.        |
| T-09, T-10, T-25               | Blind spots and flake exposure without a concrete failing case.                                    |
| C-10 (part)                    | scrypt for stored hashes, per-IP backoff, dropping `api_key` from the login answer (Q10).          |
| P-03 body limit (app + Caddy)  | Operator decision Q9 (2026-12-13): LAN-only use; wave 0 measures and reports, nothing changes.     |
| T-19 service-worker refactor   | Operator decision Q13 (2026-12-13): high-risk change, not approved; backlog.                       |

Not in scope at all: a release, a deploy, any change on the Pis. The rpizero webapp (v2.1.27) gets
these fixes only with a webapp deploy there (Q8).

## 2. Decisions for the operator

Each has a default. The campaign runs on the defaults unless told otherwise.

1. **Q1 Push endpoint rule.** A push subscription is a URL the browser hands us; we POST each
   notification there. (a) Structural rule: `https` only, no user/password part, no bare IP, no
   `.local` or single-word host, plus at most 20 stored subscriptions. No list to maintain; an
   attacker with a public HTTPS server can still receive notifications, but can no longer crash the
   box or reach LAN addresses. (b) Allowlist of the push services of Chrome, Firefox, Safari and
   Edge. Tighter, but a missing entry silently breaks push for that browser until a release.
   **Recommendation: (a).**
2. **Q2 Which web pages may send and change things through the API.** Today: any page in any
   browser on the LAN. Proposed: a page may send, save or delete only when it was loaded from a LAN
   name or private address (`*.local`, `*.fritz.box`, `*.home.arpa`, `*.lan`, `*.home`, a single
   word, `localhost`, a private IP), or from the box's own public TLS name. Reading stays as open
   as it is. Consequences: a webapp on one box can still drive another box on the LAN ("McApp
   hostname" setting). **Two groups lose sending:** a webapp served from one public hostname that
   talks to a different public hostname, and a box reached under a self-made DNS name outside the
   list above (it still works under its IP or `.local` name). The strict form is what stops a
   foreign web page that points its own domain at the box's LAN address (DNS rebinding); a lenient
   form that accepts every page whose name equals the name it called leaves that open.
   **Recommendation: strict as proposed.**
3. **Q3 mc-chat blocklist.** Today a station removed from `sperrliste.json` stays blocked in
   mc-chat until restart. Change to "replace every 15 min" like MCProxy, or keep.
   **Recommendation: replace.**
4. **Q4 Firmware commands `pins` and `gpio` in Node Admin.** The firmware's test vectors now
   contain two new remote commands. (a) Take the new vectors and mark both as "exists in firmware,
   not offered by McApp". (b) Offer them in Node Admin: a feature with UI work.
   **Recommendation: (a); (b) is a separate feature.**
5. **Q5 SSH on a root-only box (D-07).** The installer disables root login. On a board where root
   is the only login this locks the operator out after the first install. Keep root login with key
   there (and warn), or leave as documented. **Recommendation: keep root login with key there.**
6. **Q6 Longer gate (T-20).** Add the service-worker build check (`build:strict` + `check:sw`,
   about 1 min) to `gate.sh`; optionally run the tests with coverage floors (about 20 s more).
   **Recommendation: yes to the build check, yes to coverage after the floors are raised (wave 6).**
7. **Q7 D-06 and D-12** (two ways from a compromised service to root). Fix now as a wave 7 with an
   epoch bump, or backlog. **Recommendation: backlog; both need code execution inside a service
   first.**
8. **Q8 rpizero webapp v2.1.27.** Not part of this plan. **Recommendation: update it with the next
   release that carries these fixes.**
9. **Q9 Body limit.** 1 MB for every `/api/*` request. The largest legitimate body is the stall
   upload (100 records). **Recommendation: 1 MB; wave 0 lists the real maximum per route first.**
10. **Q10 mc-chat login answer.** It returns the MCP `api_key`. Dropping it is cleaner but may
    break tooling that reads it. **Recommendation: keep; fix only the comparison, the log line and
    the key file write.**
11. **Q11 Branch.** Commit on `development` in each repo, unpushed, as the repo flow prescribes,
    or on a campaign branch. **Recommendation: `development`, no push until you ask.**
12. **Q12 Body limit in Caddy on existing boxes.** The limit inside the app (wave 1) protects
    every box. The second limit in the Caddy config reaches an existing box only when its system
    epoch rises: the Update button runs the converge, and the converge stops early while the epoch
    is current (`bootstrap/mcapp.sh:770-773`). (a) No epoch bump: existing boxes get the Caddy limit
    with the next epoch bump that happens for another reason; new installs get it at once. (b) Bump
    the epoch to 11 now: every box rewrites its Caddy config at the next update, nothing else runs.
    **Recommendation: (a); the app limit is the protection, the Caddy limit is a second layer.**
13. **Q13 Service-worker refactor (T-19).** Making the push and update handlers testable means
    moving them inside the service worker, the part behind the Safari update-banner problems.
    (a) Do it in wave 6 as its own commit, and check the update banner on the iPhone PWA before the
    next production release. (b) Backlog. **Recommendation: (a).**

## 3. Rules for every brief

Restated in each brief; the orchestrator does not rely on agents finding them.

- **Exclusive file set** as listed per agent. Nothing else is touched. No file is created, stubbed
  or deleted at a path another agent owns.
- **No git commands, no worktrees.** The orchestrator owns all git in all three repos.
- **Banned outward actions:** no ssh to `mcapp.local` or `rpizero.local`; no deploy; no
  `release.sh`; no request to a real push service, QRZ, meshmap or GitHub; no `/api/send` against
  a real box; nothing that transmits on air; no `brew`, `uv add`, `uv sync`, `npm install`; never
  `uv run mcapp` (the full app fetches the blocklist from GitHub and wants `/etc/mcapp`).
- **Banned files:** the vendored subtrees `src/mcapp/classifier/` and `src/mcapp/contract/`
  (edits start in mc-chat); `scripts/file_size_baseline.json` and the webapp's
  `scripts/file-size-baseline.json`; ruff, mypy, eslint, prettier and tsconfig files (unless the
  brief names one); `scripts/run_startup_tests.py` and `scripts/gate.sh` (orchestrator only);
  `~/.backup/mcapp.local/config.json` (real node target and feed token).
- **Size pins.** Many files sit exactly at their pin and may not grow by a line. Each brief names
  them. New logic goes into a new module along a real boundary; the pinned file gets a call site
  with a net line count of zero or less. Trimming comments to make room is not allowed.
- **Regression test first.** Every fix ships with a test that fails on the unfixed code and passes
  after. The report pastes the failing output of the real before-run. No before-run means the item
  is reported as unverified. An ImportError is not a red test.
- **New suites, not grown ones.** `linkcheck_session_tests.py`, `commands/tests.py`,
  `push_tests.py`, `ack_status_tests.py`, `query_tests.py`, `node_admin_service_tests.py` and
  `internet_feed_tests.py` are at their pins. New cases go into the new suite file named in the
  brief; the orchestrator registers it in `run_startup_tests.py` at the gate.
- **Own suite only.** MCProxy writers run their suite alone, never the whole runner:

  ```bash
  # in-package suite (from the repo root)
  MCAPP_FORCE_CONSOLE=1 uv run python -c "import asyncio, inspect; from mcapp.storage.uptime_tests import run_uptime_tests as f; r = f(); r = asyncio.run(r) if inspect.isawaitable(r) else r; raise SystemExit(0 if r else 1)"
  # suite under scripts/: the same line, run from inside scripts/
  ```

  mc-chat: `uv run pytest tests/<own file> -q`. Webapp: `npx vitest run <own spec>`.

- **Cheap checks on own files before reporting.** MCProxy: `uvx ruff check <files>`,
  `uvx ruff format --check <files>`, `uv run python scripts/check_file_sizes.py`, and mypy with an
  own cache so parallel writers do not share one:

  ```bash
  uv run mypy --cache-dir /tmp/mypy-<agent> src/mcapp ble_service/src
  ```

  mc-chat: `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy --cache-dir /tmp/mypy-<agent> meshcom_mock tests`. Webapp: `npm run typecheck`,
  `npx eslint <files>`, `npx prettier --check <files>`, `npm run check:filesize`. Plus a grep for
  every caller of a changed signature.

- **After a mutation run, clear `__pycache__`** before trusting the next run (same-length edit
  plus same-second restore leaves a stale `.pyc`).
- **A failure in a file outside the own set** is a sibling's work in progress until the wave has
  returned. Report it, do not fix it.
- **Reuse before write.** `is_callsign_blocked` (`util.py:30`); `_split_host`, `_lan_names`,
  `_LAN_SUFFIXES`, `host_allowed` (`sse_routes/node_admin.py:34-82`); `strip_ack_suffix`
  (`util.py`); `backup_config_file`; `conversation_key_for_sidebar_key` (`storage/prefs.py:32`).
  Code needed from a file outside the set is a shared-module request in the report, never a copy.
- **Locate, then read a range.** No whole-file read of a file over 400 lines.
- **Report: at most 15 lines.** Files touched, the commands run with their pass/fail line, the
  before/after test output, deviations, open questions.

Models: every implementer is the `implementer` agent, Sonnet 5.5, effort medium. Advisor, plan
critic and rework review: fresh `general-purpose`, Opus 5.5, medium. Rework after an advisor list:
fresh `implementer`, Sonnet 5.5, high. Scouts: `scout`, Haiku 5.5. No Fable in the dispatch path.
At most 8 agents per message.

## 4. Interfaces fixed before dispatch

These are decided here so that parallel agents in different repos build the same thing.

**Origin rule (P-02).** Two functions in a new `src/mcapp/lan_origin.py`, built on the helpers of
`sse_routes/node_admin.py` (moved or imported, not copied):

- `lan_name(host: str) -> bool`: `localhost`; a name without a dot; a name ending in one of
  `_LAN_SUFFIXES` (`local`, `fritz.box`, `home.arpa`, `lan`, `home`); an IP literal that is
  loopback, private or link-local.
- `origin_trusted(origin: str | None, host: str | None, public_name: str | None,
extra: Collection[str]) -> bool`: true when there is no Origin header; when the Origin's
  hostname passes `lan_name`; when the Origin's hostname equals the Host header's hostname **and**
  that hostname passes `lan_name` or equals `public_name` (the `TLS_HOSTNAME` of `config.json` on
  a public-TLS box); when the Origin is in `extra` (configured dev origins). Ports and schemes are
  ignored, comparison is case-insensitive, an unparsable Origin is false.

The second condition on the same-host clause is what refuses DNS rebinding: a foreign domain
pointed at the box's LAN address has Origin host equal to Host, but that name is neither a LAN name
nor the box's public name. The shared test table (identical rows in both repos) holds at least:
no Origin; `https://evil.example` against Host `mcapp.local`; Origin and Host both `evil.example`
(rebinding); `https://other-box.local` against `mcapp.local`; `https://mcapp.fritz.box` against
`other.fritz.box`; a private IPv4 and IPv6 origin; the public TLS name against itself; the Vite dev
origin; `null`; garbage. mc-chat gets a port of both functions in `meshcom_mock/lan_origin.py`
(never imported across repos).

Residual risk, accepted: every device and every page served from the LAN can still call the API,
as today. Reads are not restricted, so a rebinding page can still read; it can no longer send or
change anything.

**Request guard (P-02, P-03).** Pure ASGI, never `BaseHTTPMiddleware`. For `http` scopes outside
`/events*`, `/update-stream` and `/health`: (1) a state-changing method (POST, PUT, PATCH, DELETE)
whose Origin fails `origin_trusted` answers 403 before the body is read; (2) `Content-Length` over
1 MB answers 413 before the body is read, and a streamed body is cut off at 1 MB with 413.
**Part (2) is dropped by Q9 (2026-12-13); the guard does only part (1).**
`StallMiddleware` stays the outermost layer; it taps the body chunk by chunk and does not buffer
(`stall_middleware.py:143-155`), so the guard directly inside it still cuts the body off. The CORS
answer comes from a `CORSMiddleware` subclass in the new module that asks `origin_trusted`, with
`allow_credentials=False`; `weblite.py` and its byte-identical copy are not touched.

**History page answer (W-02, P-23, C-01).** `proxy:messages_page` gains one optional key:
`next_before` (integer milliseconds): the timestamp of the oldest raw row the server read for this
page, before any blocklist filtering. It is present whenever the server read at least one row. A
page always ends on a whole timestamp value: when the row after the page has the same timestamp as
the last row in it, the page is extended by every remaining row of that timestamp. In mc-chat a
"timestamp value" is one second (its rows and its `before` comparison have second resolution);
`next_before` is that second in milliseconds. `has_more` keeps its current computation; after an
extended page it can be true once more and the following request then returns an empty page with
`has_more: false`. That is accepted and pinned by a test, so nobody turns it into a loop. Client:
when `next_before` is present it becomes the cursor for this conversation (never larger than the
current one); when absent the old behaviour applies. The webapp's SSE client rebuilds the frame
from a fixed key list (`useSSEClient.ts:393-405`), so the key must be added there and to its dev
validator, or it never reaches the store. Old clients ignore the key; a new client works against
an old server.

**Push contract v13 (P-01).** New clause `endpoints.subscribe.endpoint_semantics` in mc-chat's
`contract/push_contract.json`, with vectors `{endpoint, accepted}`: accepted only when the scheme
is `https`, there is no userinfo, the host is not an IP literal, the host has a dot and does not
end in `.local`, and the port is absent or 443. Refusal is HTTP 422 with the detail string
`push_endpoint_refused`. Clause `subscription_cap`: at most 20 stored subscriptions; a new one
beyond that evicts the one with the oldest `updated` time. (If Q1 is answered with the allowlist,
the clause carries the host suffix list instead; nothing else in this plan changes.)

**Contract sync.** The webapp's `pushFilter.spec.ts:124-127` compares its contract copy byte for
byte with both backends' copies, and `gate.sh` runs the webapp gate. The three copies therefore
move together, at the gate of wave 2: mc-chat commit, subtree split and pull, re-pin of
`push_tests.py`, byte copy into the webapp with its sha. That state is green on its own because
`push_tests.py:220-278` runs only the clauses it knows. Wave 3 then adds behaviour only.

**Schema.** `LATEST_SCHEMA_VERSION` goes 48 → 49 once, in wave 4 (agent 4A). No other agent adds a
migration.

**System epoch.** No bump (Q12 default). Three installer steps change without their converge row
being raised (`remove_bloat_packages`, `configure_ssh_hardening`, `install_apt_deps`). That departs
from the rule in `converge.sh:9-10` on purpose: the changes make the steps less destructive or
change only what a future full run does, and raising `install_apt_deps` would run a full apt
upgrade on every box. The deviation is recorded in a `converge.sh` comment and in CLAUDE.md at
campaign end. The Caddy body limit reaches fresh installs and full `mcapp.sh` runs; existing boxes
are covered by the in-app limit.

## 5. Shared resources

- **Machine:** 14 cores, 24 GB. No compile farm, no model checker. Heaviest processes: `vue-tsc`
  (at most three webapp writers per wave), mypy (own cache per writer, see section 3), the MCProxy
  runner (339 s, gate only), mc-chat pytest (gate only).
- **MCProxy suites** share temp state and some bind loopback ports: writers run their own suite
  only; the full runner runs once per wave, at the gate, with nothing else running.
- **One `.venv` and one `node_modules` per repo:** read-only for agents; no dependency changes in
  this campaign. `uvicorn` on `PATH` belongs to PlatformIO; always `uv run`.
- **`gate.sh` runs the webapp's gate too**, so it only runs when no webapp writer is active.
- **Other sessions and Dependabot:** at each wave start the orchestrator records the HEAD and the
  short status of all three repos in the resume doc. A file no row of the wave owns is never
  staged. `git fetch --tags` and a look at upstream movement happen at wave start (Dependabot
  merges on Mondays). From the wave 2 gate on, MCProxy holds an unpushed subtree merge commit: no
  plain `git pull --rebase` (it would drop it); integrate with `git pull --rebase=merges` or fetch
  plus merge, also for the eventual push.

## 6. Waves

Each wave ends with the gate of section 7. "Pinned" marks a file at its size pin.

### Wave 0 — prep (orchestrator, no writers)

- Record the decisions Q1 to Q13 in the resume doc.
- Snapshot of all three repos; confirm the trees are clean except the review documents and the
  health-log section §75 (commit those first if the operator wants them committed).
- One `scout`: every POST/PUT/DELETE route of MCProxy and mc-chat with its largest legitimate body
  (Q9); the name mc-chat is reachable under and whether it has a configured public hostname.
- One `scout`: does mc-chat start on loopback without a node and without network (temp config, temp
  DB)? If yes, the start command goes into the resume doc as the local backend for browser checks.
  If no, browser checks use `npm run preview` with the Playwright route mocks in `e2e/`.
- The orchestrator writes the MCProxy launcher into the resume doc: the real `_create_app()` under
  `uv run uvicorn` on a loopback high port, built as `SSEManager(host="127.0.0.1", port=<high>,
message_router=<stub>)` like `sse_handler.py:1180` and `:1273` do, with a temp database. No
  node, no BLE, no feeds, no blocklist fetch.

### Wave 1 — front door and on-air safety (8 writers)

| Agent | Repo    | Findings         | Exclusive files                                                                                                                                                                                                                                                                                                     |
| ----- | ------- | ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1A    | MCProxy | P-02, T-05       | new `src/mcapp/lan_origin.py` (rule, CORS subclass, origin refusal), `src/mcapp/sse_routes/node_admin.py` (only to move or export the host helpers), `src/mcapp/sse_handler.py` (pinned 1993; `_create_app` only), `src/mcapp/route_table_tests.py`, new `src/mcapp/origin_guard_tests.py`                          |
| 1B    | MCProxy | P-01 (a)         | `src/mcapp/push_send.py`, `src/mcapp/push_delivery.py` (pinned 926; the log call in `_deliver_one` only), new `src/mcapp/push_bounded_read_tests.py`                                                                                                                                                                |
| 1C    | MCProxy | P-04, P-29       | `src/mcapp/ble_client_remote.py` (pinned 1072), new `src/mcapp/ble_client_retry_tests.py`                                                                                                                                                                                                                           |
| 1D    | MCProxy | P-07, P-12, P-28 | `src/mcapp/commands/linkcheck.py` (pinned 685), new `src/mcapp/commands/linkcheck_guard_tests.py`                                                                                                                                                                                                                   |
| 1E    | mc-chat | C-10, C-11, T-11 | `meshcom_mock/auth.py`, `meshcom_mock/mcp_server.py`, `meshcom_mock/main.py` (comment at `:625-629`), `tests/test_auth.py`, new `tests/test_mcp_auth.py`                                                                                                                                                            |
| 1F    | webapp  | W-03, W-10       | new `src/utils/coordinateSign.ts`, `src/services/messageProcessor.ts` (pinned 804; `processPosition` only), `src/utils/positionHelpers.ts` (pinned 969), `src/stores/positions.ts` (pinned 1061), new `src/stores/__tests__/positions.hemisphere.spec.ts`, new `src/stores/__tests__/positions.fixThrottle.spec.ts` |
| 1I    | mc-chat | P-02             | new `meshcom_mock/lan_origin.py`, `meshcom_mock/api.py` (the CORS block at `:77-82` and the guard wiring only), new `tests/test_lan_origin.py`                                                                                                                                                                      |

Unowned, applied by the orchestrator at the gate: registration of the new MCProxy suites in
`scripts/run_startup_tests.py`. (1H, the body limit, was dropped by Q9.)

Notes for the briefs:

- 1A: the rule of section 4, with its whole test table. Test the real `_create_app()` (as
  `route_table_tests` does), not a hand-built router. `public_name` comes from `TLS_HOSTNAME` in the
  loaded config; absent on a LAN box. T-05: valid body for `/api/node-admin/send`, exactly 403, and
  no two routes with the same (method, path). Node Admin's own stricter guard is unchanged.
- 1C: `/api/ble/send`, `/api/ble/settime`, `/api/ble/config/save` are retried only on
  `httpx.ConnectError`, `httpx.ConnectTimeout` and 409. The test uses a fake ble_service on a
  loopback port or `httpx.MockTransport`; it never talks to a real one.
- 1D: the tests need live-shaped frames (`src_type: "ble_remote"`).
- 1E: Q10 default, the login answer keeps its shape.
- 1F: the three wire shapes are in the verdict (W-03). Cached rows go through the same normaliser.
- 1H (dropped, Q9): a pure ASGI class tested against a tiny ASGI app; it does not import `sse_handler`. Declared
  length over the limit: 413 without reading. Chunked body: 413 when the count passes the limit.
- 1I: the same table as 1A. mc-chat binds `0.0.0.0` (`main.py:600`), so the Host condition
  matters there. Trusted Host: the box's own LAN names, a private IP, and the public hostname if
  wave 0 found one.

Acceptance checks (the advisor judges against these):

1. Preflight from `https://evil.example` to `/api/send` carries no allow-origin header; from
   `https://other-box.local` and from the Vite dev origin it does. No response carries
   `access-control-allow-credentials`.
2. A POST with Origin and Host both `evil.example` (rebinding) gets 403. A `text/plain` POST to
   `/api/stalls/client` with a foreign Origin gets 403. Same-origin under `mcapp.local`, under a
   private IP and under the public TLS name: unchanged.
3. ~~Body limit~~ (dropped, Q9). `/events` and `/update-stream` still stream through the new
   guard (first event arrives, no buffering).
4. A 5 MB error body from a push endpoint: exception text and log line under 1 KB.
5. Two concurrent BLE client requests, one failing with a non-JSON 500: the send handler ran once.
6. Link check to an SSID of a bare-blocked call: refused, nothing sent. A pong from a third
   station does not complete an attempt.
7. mc-chat `/mcp` without, with wrong and with empty bearer: 401.
8. A station at 40.7 N 74.0 W is drawn at longitude -74 for all three wire shapes and its distance
   from 48.1 N 11.6 E is about 6490 km.

Real-surface check (orchestrator, at the gate): the MCProxy launcher of wave 0 and checks 1 to 3
with `curl`, including the Host and Origin headers a LAN Caddy and a public-TLS Caddy pass on;
mc-chat the same way for check 7 and the rebinding row; the built webapp against the local backend
in Chrome, fresh profile, 390 px and 1280 px wide: the map loads, a DL station sits where it sat
before, sending a message from the dev origin is accepted, the console shows no CORS error.

### Wave 2 — data integrity; push contract v13 into all three repos (8 writers)

| Agent | Repo    | Findings               | Exclusive files                                                                                                                                                                                                                                                                                                                                         |
| ----- | ------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 2A    | MCProxy | P-05, P-19             | `src/mcapp/storage/query.py` (pinned 2046; `prune_messages`, `aggregate_hourly_buckets` only), `src/mcapp/main.py` (pinned 3667; the nightly prune block only), `src/mcapp/storage/query_tests.py` (pinned 1349; the case at `:429-440` only), new `src/mcapp/storage/signal_rollup_tests.py`                                                           |
| 2B    | MCProxy | D-02, D-09             | `bootstrap/lib/deploy.sh` (pinned 1049; `deploy_app` and the release download function only), new `scripts/deploy_order_tests.py`                                                                                                                                                                                                                       |
| 2C    | MCProxy | P-13, P-18, P-27       | `src/mcapp/node_admin_service.py` (pinned 1320), `src/mcapp/storage/node_admin.py`, new `src/mcapp/node_admin_guard_tests.py`                                                                                                                                                                                                                           |
| 2D    | MCProxy | P-10, P-11, P-15, P-21 | `src/mcapp/internet_positions.py`, `src/mcapp/backpressure.py`, `src/mcapp/internet_feed.py` (pinned 941), `src/mcapp/udp_handler.py` (pinned 1628), new `src/mcapp/inbound_clamp_tests.py`                                                                                                                                                             |
| 2E    | mc-chat | P-01 (b, c), contract  | `contract/push_contract.json`, `meshcom_mock/push.py`, `meshcom_mock/schemas.py` (the push models only), `meshcom_mock/api.py` (the subscribe route at `:694` only), `meshcom_mock/storage.py` (`upsert_push_subscription` at `:2957` only), `tests/test_push.py` (sha pin line only), new `tests/test_push_endpoint.py`                                |
| 2F    | mc-chat | C-02, C-04, C-08       | `meshcom_mock/sperrliste.py`, `meshcom_mock/decoder.py`, `tests/test_sperrliste.py`, new `tests/test_decoder_tags.py`                                                                                                                                                                                                                                   |
| 2G    | webapp  | W-01, W-06, W-07       | `src/stores/messages.ts` (pinned 2195; the snapshot duplicate branch and the `send_failed` handler only), `src/services/messageProcessor.ts` (pinned 804; `processMessage` only), new `src/stores/messages/snapshotStatus.ts`, new `src/stores/__tests__/messages.snapshotStatus.spec.ts`, new `src/stores/__tests__/messages.sendFailedWindow.spec.ts` |
| 2H    | MCProxy | D-01                   | `scripts/release.sh` (pinned 1293), new `scripts/release_tags.sh` (the tag functions, sourced), new `scripts/release_tag_cleanup_tests.py`                                                                                                                                                                                                              |

Unowned, orchestrator, at the gate and in this order: registration of the new MCProxy suites;
commit mc-chat; `git subtree split --prefix=contract -b contract-subtree` in mc-chat; the subtree
pull in MCProxy (needs the operator's go, section 8); re-pin the sha in `push_tests.py:110` and
amend it into the pull's merge commit (as `771fd0c` did for v12); byte-copy the contract to
`webapp/src/pwa/__tests__/push_contract.json` and re-pin `pushFilter.spec.ts:56`; only then the
full gate. If the webapp spec turns out to run every clause generically and fails on the new one,
the copy waits and wave 2's full gate is replaced by the cheap checks plus all touched suites, with
the full gate at the end of wave 3.

Notes for the briefs:

- 2A: `prune_messages` calls the rollup itself, so no caller can skip it; the 5-minute delete uses
  the rollup's hour-floored cutoff. Removing the nightly call shrinks `main.py`; the orchestrator
  lowers the pin with `check_file_sizes.py --update` at the gate.
- 2B: move the `deploy_webapp` call, do not rewrite `deploy_app`. Tests stub `uv`, `curl` and the
  download; they run in a temp root, never against `/var/www`.
- 2C: the gates treat a `bad_tag` row by its timestamps; the displayed state stays `bad_tag`. The
  verified UPDATE and the high-water mark go into one `db_write` transaction. All existing Node
  Admin suites stay untouched and green.
- 2D: `ble_protocol.py:313` is not touched (its strip is needed for chat).
- 2E: contract v13 as fixed in section 4; the clause states the version that introduced it. The
  mc-chat sender gets the same bounded error read as 1B. Vectors for accepted and refused
  endpoints, including userinfo, IPv4 and IPv6 literals, `.local`, a single-label host and a
  non-443 port.
- 2F: Q3 default (replace, 15 min, ETag stored only for a payload that validated).
- 2G: the rank rule lives in one new module used by the live path and the snapshot path.
- 2H: the test builds a bare origin and two clones in a temp directory; no real remote, no `gh`.

Acceptance checks:

1. `prune_messages` alone on a DB with nine-day-old 5-minute buckets leaves the hourly rows; with
   `prune_hours_pos = 100` no 5-minute bucket younger than the rollup cutoff is deleted.
2. A deploy whose `uv sync` fails leaves the served `version.html` at the old version. A release
   download whose `.sha256` cannot be fetched fails and leaves the slot untouched.
3. A forged reply does not open the in-flight gate, the cool-down or the lockout guard.
4. A feed position stamped one hour ahead is refused; a UDP frame with `alt: "abc"` is stored
   without `alt`.
5. mc-chat refuses `http://127.0.0.1:9/x` with 422 and stores nothing; a 21st subscription evicts
   the oldest. A blocklist entry removed upstream is gone after the next refresh.
6. After a simulated SSE gap the snapshot moves a resident message to `acked`, `held` or `failed`;
   a new failure does not mark a ten-minute-old message with the same text.
7. A release run from an unfetched clone leaves a foreign remote tag in place.
8. The three contract copies are byte-identical and every sha pin matches.

Real-surface check: the 9-day rollup case against a copy of the real database
(`~/.backup/mcapp.local/messages.db`, copied to a temp file first, never opened in place): bucket
counts before and after `prune_messages`. For 2G: Chrome against the local backend, send a message,
stop the SSE stream, change the row's status in the backend's DB, resume: the bubble changes.

### Wave 3 — push validation in MCProxy; history paging cursor (7 writers)

| Agent | Repo    | Findings            | Exclusive files                                                                                                                                                                                                                                                                                                                                                        |
| ----- | ------- | ------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 3A    | MCProxy | P-01 (b, c)         | new `src/mcapp/push_endpoint.py`, `src/mcapp/sse_routes/push.py`, `src/mcapp/sqlite_storage.py` (pinned 1769; `upsert_push_subscription` only), new `src/mcapp/push_endpoint_tests.py`                                                                                                                                                                                 |
| 3B    | MCProxy | P-23, W-02 (server) | `src/mcapp/storage/query.py` (pinned; `get_messages_page` only), `src/mcapp/main.py` (pinned; `_handle_messages_page_command` only), new `src/mcapp/storage/page_cursor.py`, new `src/mcapp/storage/page_cursor_tests.py`                                                                                                                                              |
| 3C    | mc-chat | C-01, W-02 (server) | `meshcom_mock/storage.py` (`get_messages_page` at `:2604` only), `meshcom_mock/api.py` (the page frame at `:440-451` only), new `tests/test_page_cursor.py`                                                                                                                                                                                                            |
| 3D    | webapp  | W-02 (client)       | `src/stores/messages.ts` (pinned; `processMessagesPage` at `:1605` and its two call sites only), `src/stores/messages/pagination.ts`, `src/composables/useSSEClient.ts` (the `messages_page` envelope at `:393-405` and its validator at `:96-102` only), `src/types/wireFrame.ts`, `src/events/eventTypes.ts`, new `src/stores/__tests__/messages.pageCursor.spec.ts` |
| 3E    | webapp  | P-01 (webapp side)  | `src/composables/usePushNotifications.ts`, new `src/composables/__tests__/usePushNotifications.refused.spec.ts`                                                                                                                                                                                                                                                        |
| 3F    | MCProxy | D-03, D-08          | `bootstrap/lib/deploy.sh` (pinned; the port-1799 block at `:828-839`, `write_slot_meta`, `get_target_slot` only), `scripts/update-runner.py` (pinned 1340; `_validate_activation_target` only), `src/mcapp/sse_handler.py` (pinned; `_slot_blocked_reason` only), new `scripts/deploy_slot_guard_tests.py`                                                             |
| 3G    | MCProxy | P-30                | `scripts/replay_stall.py`, new `scripts/replay_stall_tests.py`, `doc/runbook/RB-007-stall-query-and-replay.md` (one warning line)                                                                                                                                                                                                                                      |

Unowned, orchestrator: suite registration.

Notes for the briefs:

- 3A: runs the contract's vectors (the corpus is the test); the validator is the only place that
  parses the endpoint. A refused subscribe stores nothing and answers 422 with the fixed detail.
- 3B and 3C build the answer of section 4 exactly. A page whose rows are all blocklisted returns
  `next_before` and an empty list. More rows in one timestamp than the limit must not loop. The
  `has_more` behaviour after an extended page is pinned as described in section 4.
- 3C: second resolution. Extra test for the seam between the initial load and the first page: the
  client's first cursor is the oldest message it holds (milliseconds, compared as a second); rows
  of that same second that were not in the initial load must arrive. If that fails, report it with
  the smallest server-side fix; the webapp drops duplicates.
- 3D: the store spec alone is not enough, the key must survive `useSSEClient`: one test feeds the
  raw SSE frame. An empty page with `next_before` moves the cursor; a page without the key behaves
  as today.
- 3E: a 422 on subscribe is shown to the operator (the push status in Settings says the browser's
  push service was refused), not only logged; today the error is swallowed at `:232`.
- 3F: the kill applies only to a process whose executable or command line lies under the slot tree
  or the old install directory; otherwise one warning with pid, unit and command line. Stubs for
  `ss`, `systemctl`, `/proc` and `kill`; no real process is signalled.
- 3G: GET and HEAD only unless `--allow-mutating`; the test patches `httpx.request`.

Acceptance checks:

1. MCProxy refuses `http://127.0.0.1:9/x`, `https://user:pw@example.com/x`, `https://10.0.0.5/x`
   and `https://box.local/x` with 422 and stores nothing; a real FCM, Mozilla and Apple endpoint
   shape is accepted.
2. 60 blocklisted rows in a row: the client reaches the row behind them in two requests, starting
   from the raw SSE frame.
3. Five rows with one timestamp across a page edge arrive exactly once, in both backends; the
   request after an extended page returns empty with `has_more: false` and the client stops.
4. A webapp from before this change (v2.1.27, as on rpizero) still pages against the new servers.
5. A foreign listener on UDP 1799 is not signalled; a stale mcapp from a slot is.
6. A slot without `.venv/bin/mcapp` cannot be activated and is not offered.
7. `replay_stall.py` on a recorded `POST /api/send` row sends nothing without `--allow-mutating`.

Real-surface check: Chrome against the local backend with a seeded conversation that holds a run
of 60 blocked rows: scroll to the top, the older messages appear. Subscribe from the browser with
its real push endpoint: accepted (this sends nothing; no test notification is triggered).

### Wave 4 — efficiency, input bounds, migration 49 (8 writers)

| Agent | Repo    | Findings               | Exclusive files                                                                                                                                                                                                                                                                 |
| ----- | ------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 4A    | MCProxy | P-06 (part 1)          | `src/mcapp/storage/migrations.py`, `src/mcapp/storage/constants.py` (`LATEST_SCHEMA_VERSION`), `src/mcapp/storage/query.py` (pinned; `load_dump` at `:1679` only), new `src/mcapp/storage/convkey_backfill_tests.py`                                                            |
| 4B    | MCProxy | P-08, P-24             | `src/mcapp/sse_routes/weather.py`, `src/mcapp/telemetry_cache.py`, `src/mcapp/telemetry_fill_service.py`, new `src/mcapp/telemetry_cache_stale_tests.py`                                                                                                                        |
| 4C    | MCProxy | P-33                   | `src/mcapp/main.py` (pinned; the contract loading in `build_app` only), new `src/mcapp/startup_offloop_tests.py`                                                                                                                                                                |
| 4D    | MCProxy | P-09, P-20, P-22, P-31 | `src/mcapp/commands/admin_commands.py`, `src/mcapp/schemas.py` (`ReadCursorRequest` only), `src/mcapp/sse_routes/prefs.py`, `src/mcapp/storage/prefs.py` (pinned 616; `_set_identifier_list` only), `src/mcapp/secret_box.py`, new `src/mcapp/input_bounds_tests.py`            |
| 4E    | MCProxy | P-26                   | `src/mcapp/qrz_service.py` (pinned 762), new `src/mcapp/qrz_generation_tests.py`                                                                                                                                                                                                |
| 4F    | mc-chat | C-05, C-06, C-09       | `meshcom_mock/storage.py` (the filtered getters and `_add_prefix_filter` only), `meshcom_mock/schemas.py` (`SendMessageRequest.limit` only), `meshcom_mock/api.py` (`post_read_cursor` at `:595` only), new `tests/test_storage_bounds.py`, new `tests/test_read_cursor_key.py` |
| 4G    | webapp  | W-14                   | `src/composables/useReadMarker.ts`, `src/composables/__tests__/useReadMarker.spec.ts`                                                                                                                                                                                           |
| 4H    | webapp  | W-08, W-13             | `src/stores/nodeAdmin.ts` (pinned 869), `src/stores/nodeAdminObserved.ts`, new `src/stores/__tests__/nodeAdmin.piClock.spec.ts`                                                                                                                                                 |

Unowned, orchestrator: suite registration.

Notes for the briefs:

- 4A: migration 49 sets `conversation_key` for every `type='msg'` row where it is NULL and
  `compute_conversation_key(src, dst)` is not, in a Python loop like migration 18
  (`migrations.py:295-306`); `load_dump` writes the key. The test proves the invariant "key is
  NULL exactly when the destination is a refused shape" on a fixture with rows of each shape (`0`,
  `100000`, a `#TAG`, a via-path destination, a dump-import DM, `*`, `262`).
  `migration_chain_tests` must pass. No query changes yet; that is 5H.
- 4B: the yearly key may be 24 h stale and is refreshed in the background; the cache stays bounded
  (one yearly body is about 9 MB).
- 4C: both loads start right after `install_executor()` and are awaited where the classifier is
  built; the exception handling around `load_axes` stays.
- 4D: a cursor more than a small slack ahead of the server clock is clamped to now. The secret-box
  test uses a temp key path.
- 4E: the 30 s spacing and the budget guards are not touched; Q3b, Q8, Q20b-k, Q30, Q40-Q49 stay
  green.
- 4H: Pi time comes from the `now_ms` the store already gets from `/state`.

Acceptance checks:

1. Schema 49 after the chain, the chain test green; on the copy of the real database no
   `type='msg'` row with a computable key is left NULL.
2. A two-hour-old yearly entry is answered from the cache; `hours=999999` answers 400.
3. The loop's longest gap during contract loading is under 100 ms in the new test.
4. A read cursor one year ahead is stored as now; a duplicate in an identifier list is saved once.
5. `!kb NF0JN-13 del` with the bare entry present says the station is still blocked.
6. A credential change during a login does not end in `auth_failed` for the new credentials.
7. One `mark` call per conversation per intersection batch.

Real-surface check: run migration 49 on a temp copy of the real database (storage layer only, no
app start), record its run time and the number of rows it filled; open the yearly telemetry view in
Chrome against the local backend twice and read the second call's duration.

### Wave 5 — unread index routing, installer coexistence, host switch (8 writers)

| Agent | Repo    | Findings            | Exclusive files                                                                                                                                                                                                                                                                                                         |
| ----- | ------- | ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 5A    | MCProxy | D-04, D-07, D-10    | `bootstrap/lib/system.sh` (pinned 1807; `remove_bloat_packages`, `configure_ssh_hardening` only), new `scripts/bootstrap_bloat_tests.py`, new `scripts/bootstrap_ssh_rootonly_tests.py`                                                                                                                                 |
| 5B    | MCProxy | D-05                | `bootstrap/lib/packages.sh` (pinned 1067; `install_apt_deps`, `CADDY_CONFIG_VERSION`), the four Caddyfile templates under `bootstrap/templates/caddy/`, `bootstrap/lib/converge.sh` (one comment), `scripts/caddy_config_tests.py`, new `scripts/bootstrap_apt_conffile_tests.py`                                       |
| 5C    | MCProxy | D-11                | `bootstrap/mcapp.sh` (pinned 1015; `write_system_epoch` only), `bootstrap/lib/deploy.sh` (pinned; `write_slot_meta` only), `scripts/update-runner.py` (pinned; `get_slot_meta`, `set_slot_meta` only), `src/mcapp/sse_handler.py` (pinned; `read_slot_info` only), new `scripts/slot_meta_atomic_tests.py`              |
| 5E    | webapp  | W-04                | `src/composables/useConnectionManager.ts` (pinned 700), new `src/services/backendScope.ts`, new `src/composables/__tests__/useConnectionManager.hostSwitch.spec.ts`                                                                                                                                                     |
| 5F    | webapp  | W-05, T-24          | `src/utils/callsignUtils.ts`, `src/stores/messages/sidebar.ts`, `src/components/chat/ContactsSidebar.vue`, `src/composables/useConversationSummary.ts`, `src/stores/messages.ts` (pinned; the alias test at `:1716` only), `src/utils/__tests__/callsignUtils.spec.ts`, `src/stores/messages/__tests__/sidebar.spec.ts` |
| 5G    | mc-chat | C-03, W-11 (server) | `meshcom_mock/storage.py` (`store_message` pre-dedup, `is_duplicate`, `is_duplicate_for`), `meshcom_mock/messaging.py`, new `tests/test_pn_retry_dedup.py`, new `tests/test_send_after_transmit.py`                                                                                                                     |
| 5H    | MCProxy | P-06 (part 2)       | `src/mcapp/storage/query.py` (pinned; `get_conversation_summary` and the key clause passed to `_conv_dedup_subquery` only), new `src/mcapp/storage/summary_key_route.py`, new `src/mcapp/storage/keyed_summary_tests.py`                                                                                                |
| 5I    | webapp  | W-09                | `src/stores/sendQueueStore.ts` (pinned 1160; the outbox flush only), `src/services/offlineCache/outbox.ts`, new `src/stores/__tests__/sendQueueStore.outboxHost.spec.ts`                                                                                                                                                |

Unowned, orchestrator: suite registration.

Notes for the briefs:

- 5A: `apt-get -s purge` first; skip and warn when the simulation would remove a package outside
  the five-name list or one marked manual; no `autoremove` without explicit names. SSH: Q5 default.
  All tests stub `apt-get`, `dpkg`, `apt-mark` and `sshd` on `PATH`; nothing real runs.
- 5B: both `apt-get` calls get `--force-confdef --force-confold`; no epoch row is raised (section
  4), and the `converge.sh` comment says why. The Caddy body limit, the template edits and the
  `CADDY_CONFIG_VERSION` bump are dropped (Q9); 5B touches no Caddyfile template.
- 5C: temp file plus rename; a broken meta file reads as an empty slot that cannot be activated.
- 5E: per-backend state (messages, positions, read cursors, blocklist, offline cache) is cleared
  on a real host change, after the existing guard. `backendScope.ts` exports the normalised host
  that 5I's outbox rows carry: `currentBackendHost(): string`.
- 5H: the key clause stays one clause, built once and used by the aggregate and the candidate
  query; `_CONV_NEWER_EXPR`, `_CONV_NEWER_SPAM_EXPR`, `_CONV_ANCHOR_SQL` are not touched.
  `m.conversation_key = ?` only for key shapes `compute_conversation_key` can produce, `COALESCE`
  otherwise. `conv_dedup_tests.py` cases 10 to 13 and `unread_suppression_tests.py` case 9 stay
  green and unedited. The test compares keyed and full-scan unread for every key of the fixture of
  4A.
- 5I: an outbox row carries its host and is never flushed to another one. Until 5E's module
  exists in the tree, 5I reads the host the way `sendQueueStore.ts` reads it today and marks the
  call site `TODO(shared-module)`; the orchestrator points it at `backendScope.ts` at the gate.
- 5G: variants are sender-scoped and apply to personal destinations only (the low bits are part of
  the sender's node id). A storage error after the frame was sent does not become a 500.

Acceptance checks:

1. `EXPLAIN QUERY PLAN` of the keyed summary names `idx_messages_convkey_ts` for a DM, a group and
   `*`; keyed equals full-scan for every key.
2. With `python3-picamera2` depending on the camera stack, no purge runs and a warning names the
   package. No `apt-get autoremove` call without package names.
3. On a simulated root-only box the drop-in holds `PermitRootLogin prohibit-password`.
4. Both apt calls carry the two dpkg options. All four rendered Caddy templates hold the body
   limit inside the `/api/*` handle.
5. An empty `meta/slot-2.json` gives three slots with slot 2 empty, no exception.
6. After a host switch no message, cursor or blocklist entry of the old host is visible, and a
   parked DM is not sent to the new host.
7. `ALL` and `TIME` conversations sit under Groups and their badge clears; the
   `conversation_key` corpus passes through `sidebarKeyFor`.
8. Three retries of one DM (msg_id bits 10 and 11 differ) are stored once in mc-chat.

Real-surface check: on the migrated copy of the real database, time `get_conversation_summary`
for `*`, a group and a DM before and after (same machine, three runs each) and record the ratio.
(Caddy container check dropped with Q9.) Formerly: render `Caddyfile.mcapp` and run real Caddy in a container on a loopback high port with `admin
off` (image `caddy:2.11.9`, already present locally): `caddy validate` passes, a 2 MB POST to
`/api/x` answers 413, `/events` still streams, `/webapp` assets keep their headers. Webapp:
Chrome, switch the host setting between two local backends with different data.

### Wave 6 — test-suite hardening (8 writers; test-only except 6F and 6H)

| Agent  | Repo    | Findings               | Exclusive files                                                                                                                                                                                                                                             |
| ------ | ------- | ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 6A     | MCProxy | T-01, T-02, T-07, T-08 | new `src/mcapp/storage/delivery_rank_pin_tests.py`, `src/mcapp/storage/uptime_tests.py`, `src/mcapp/storage/ack_status_tests.py` (pinned 1995; case 20c2's assertion only), `src/mcapp/msg_core_tests.py`                                                   |
| 6B     | MCProxy | T-03, T-04             | `scripts/bootstrap_config_backup_tests.py`, `scripts/bootstrap_venv_tests.py`, `scripts/bootstrap_tmpdir_tests.py`                                                                                                                                          |
| 6C     | MCProxy | P-34                   | `src/mcapp/remote_cmd_vectors.json`, `src/mcapp/remote_cmd_tests.py`                                                                                                                                                                                        |
| 6D     | mc-chat | T-13, T-14, T-18       | new `tests/test_directed_dst_vectors.py`, `tests/test_commands.py`, `tests/test_hashtag_dst.py`, `tests/test_storage.py`, `tests/test_decoder.py` (sha pins only in these four), `tests/test_admin_control.py`                                              |
| 6E     | mc-chat | T-12, T-15, T-16       | new `tests/test_netutil.py`, new `tests/test_receive_loop_errors.py`, `tests/test_push.py`, `tests/test_integration.py`, `tests/test_api.py`, `tests/test_mcp_resources.py`                                                                                 |
| ~~6F~~ | webapp  | T-19 (backlog, Q13)    | `src/sw.ts`, new `src/pwa/swHandlers.ts`, new `src/pwa/__tests__/swHandlers.spec.ts`                                                                                                                                                                        |
| 6G     | webapp  | T-22, T-23             | the six spec files named in T-22, `src/services/messageProcessor/__tests__/ackMatchVectors.spec.ts`                                                                                                                                                         |
| 6H     | webapp  | W-11 (client), W-12    | `src/composables/useSSEClient.ts`, `src/stores/sendQueueStore.ts` (pinned; `sendViaClient`, `processQueue` only), `src/services/stallReporter.ts`, new `src/stores/__tests__/sendQueueStore.status.spec.ts`, `src/services/__tests__/stallReporter.spec.ts` |

Unowned, orchestrator: T-06 (an orphan-function check in `gate.sh`, from the verifier's AST scan);
T-04's SKIPPED label in the runner; T-17 (`empty_parameter_set_mark = "fail_at_collect"` in
mc-chat's `pyproject.toml`); T-21 (coverage floors in `vitest.config.ts`, about actual minus 3 per
glob, a new glob for `src/pwa/**`); T-20 per Q6 (`gate.sh` steps); suite registration. The CLAUDE.md
sentence that claims the `{CET}` hop rule is pinned by three frames is corrected once T-02 makes it
true, and the "bump `EXPECTED_SHA256`" sentence once T-22 makes it true.

Notes for the briefs:

- 6A: T-01 is one case, "acked then failed stays acked, no downgrading publish", through the real
  `store_message`; it must go red when only `failed` is allowed to overwrite `acked` (the
  verifier's mutation of the rank guard). T-02: a `ble_remote` multi-hop relay and a `lora` frame
  without `via`.
- 6C: the source is the file `tools/tests/remote_cmd_vectors.json` at commit `926ec1bb` on branch
  `fork-dev` of `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main`, read with `git show`,
  copied byte-exact, with the new sha256. Q4 default: a named exclusion set `{pins, gpio}` in the
  test; `ALLOWLIST` is not changed.
- 6F is dropped (Q13: backlog). Original note: 6F (Q13 default): behaviour of `sw.ts` must not change; the handlers move, with `registration`,
  `clients` and `navigator` injected. `npm run build:strict` and `npm run check:sw` must pass. Own
  commit.
- 6H: a 4xx fails at once; a 5xx on a chat send goes to the outbox echo gate, no blind retry. The
  stall reporter drops a batch on 400, 404, 405, 413, 422 and stops for the session on 404 or 405.

Acceptance checks: every new or changed test goes red under the mutation named in the verdict for
its finding and green without it (the orchestrator runs the mutations for T-01, T-02, T-03, T-11
and T-13 itself). No production file changes outside 6F and 6H. (6F dropped, Q13.) Former real-surface check for 6F: the
built service worker registers in Chrome, an update to a second build shows the update prompt, and
`check:sw` passes. A test notification is **not** sent (it needs the operator's OK). Chrome does
not cover the iPhone: the update banner on the installed iOS PWA is checked by the operator after
the next dev release and is a condition for the production release.

### Campaign end

- Lens review of the whole campaign diff in all three repos (`/fable-review` finder fan-out with
  verification): correctness, security with real hostile input against the running local app, and
  a test-reversal pass.
- Sweep gate in all three repos, then `npx --yes prettier@3 --write` on every touched `.md`, then
  `uvx ruff format --check .`.
- Deferred items into the backlogs (section 1). CLAUDE.md gets the new rules: the origin rule and
  body limit (Web Layer), push contract v13 (Web Push), `next_before`, "prune rolls up first", the
  deliberate converge-row deviation (System Epoch).
- Verdict and plan move to `doc/archive/` with a status banner.
- A dev release and the deploy to `mcapp.local` are separate steps the operator starts
  (`/dev-release`). After it, `/ai-ops` checks `/api/read_cursor` stalls, the yearly telemetry
  call and the startup loop lag against §75, and the operator checks sending from the webapp under
  each name the box is reached by (Q2) and the iPhone update banner (Q13).

## 7. Gate after each wave

In this order, only once every agent of the wave has returned:

1. `ls` every file the wave should have produced.
2. Orchestrator edits: suite registration, pin updates after a shrink (`check_file_sizes.py` with
   `--update`, only downward), shared-module requests.
3. Cheap checks in the touched repos (lint, format, typecheck, size check) and each new suite
   alone.
4. Advisor pass (fresh Opus, medium) on the wave's diff against its acceptance checks and the
   earlier waves' checks. Waves 1, 3 and 5 also get a real-input lens (hostile and oversized
   input against the running local app). Wave 6 skips the advisor except for 6F and 6H.
5. The orchestrator reproduces the sharpest proof itself: the wave's key regression test red on
   the unfixed code, green with the fix, red again under one mutation of the fix. Under `timeout`.
6. Full gate once on the approved state. MCProxy: `./scripts/gate.sh`, exit code read directly,
   must end `GATE: PASS`. mc-chat:

   ```bash
   uv run ruff check . && uv run ruff format --check . && uv run mypy meshcom_mock tests && uv run pytest tests/ -m "not live"
   ```

7. The wave's real-surface check.
8. Commit per repo, explicit paths, `[fix]`/`[test]`/`[perf]` messages, staged list compared with
   the wave's file sets and the wave-start snapshot. Update the status log above and the resume
   doc. Then the compaction marker as the last line of the wave report.

Rework: must-fix items go to a fresh implementer at high; a second list for the same wave is taken
by the orchestrator. Nothing is dropped silently: a deferred item gets a line in the resume doc.

## 8. Commands that will prompt

Pre-allow these at approval, or the campaign stalls on them:

- `git add <explicit paths>` and `git commit` in all three repos, once per wave and repo.
- Once, at the gate of wave 2: `git subtree split --prefix=contract -b contract-subtree` in
  mc-chat, then `git subtree pull --prefix=src/mcapp/contract mc-chat contract-subtree --squash`
  in MCProxy, then `git commit --amend` on that unpushed merge commit (sha re-pin only). The pull
  is blocked in auto mode unless you ask for it: approving this plan with wave 2 is that request,
  or say so then.
- `uv run python scripts/check_file_sizes.py --update` (lowers pins only).
- `docker run --rm caddy:2.11.9 ...` in wave 5 (image already present, no download).
- Local servers on loopback ports (uvicorn with the real app, mc-chat, `npm run preview`), and
  Chrome against them.

Never without a new, explicit request: `git push`, merge, tag, `release.sh`, ssh to either Pi, a
deploy, a test push notification, any transmission on air.

## 9. Cost and time (estimates, not measurements)

Basis: 47 implementer briefs sized for about 25 min each, the skill's recorded rework rate of
about 60 % per wave, a 339 s MCProxy test run plus the webapp and mc-chat gates.

| Wave | Writers | Wall-clock | Cost       |
| ---- | ------- | ---------- | ---------- |
| 0    | 2 scout | 20 min     | $2         |
| 1    | 8       | 2 h        | $80        |
| 2    | 8       | 2 h 15 min | $80        |
| 3    | 7       | 2 h        | $70        |
| 4    | 8       | 2 h        | $80        |
| 5    | 8       | 2 h        | $80        |
| 6    | 8       | 1 h 30 min | $65        |
| End  | review  | 1 h        | $60        |
| Sum  | 47      | 12 to 15 h | about $520 |

Per wave: writers in parallel about 25 to 30 min, advisor 10 min, one rework round with its
re-check 35 min, proof reproduction 5 min, full gates 12 min, real-surface check 15 min, commits
and documents 10 min. Usage: at most 8 Sonnet agents at once, one Opus advisor at a time. The
campaign spans more than one day; each wave ends in a committed, green state, so it can stop
between any two waves.

## 10. Plan critic

A fresh Opus agent that did not write this plan checked it against the code. What changed because
of it:

1. **Contract copies move together at the wave 2 gate.** The webapp gate compares its push
   contract copy with both backends byte for byte; the first draft left it red between waves 2 and 3. The pull's merge commit now carries only the sha re-pin, as the v12 pull did.
2. **`useSSEClient.ts` added to 3D.** The SSE client rebuilds the page frame from a fixed key list
   and would have dropped `next_before` before it reached the store.
3. **Origin rule tightened against DNS rebinding.** "Origin equals Host" alone is satisfied by a
   foreign domain pointed at the box. The same-host clause now needs a LAN name or the box's public
   name; the LAN suffix list matches what Caddy serves. This is now part of Q2.
4. **The Caddy body limit does not reach existing boxes through the Update button.** Stated
   plainly, with the choice as Q12.
5. **No full app start in any check.** The full app fetches the blocklist from GitHub and wants
   `/etc/mcapp`; checks use the real web app object with a stub router, or the storage layer.
6. Smaller: mc-chat's one-second timestamps and the initial-load seam (3C); the `has_more`
   behaviour after an extended page is pinned; `1A`, `1E`, `4A` and `5E` were split; T-19 became
   Q13 with an iPhone check; an own mypy cache per writer; `--rebase=merges` for the eventual
   push; time raised from 10 h to 12 to 15 h.

Not checked by the critic: the file sets of the low findings against their fixes (only P-01 to
P-08, D-01, D-02, W-01 to W-03 were traced), whether mc-chat starts without a node (wave 0), and
the memory use of mypy and `vue-tsc` per process.

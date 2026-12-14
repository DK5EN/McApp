# Three-Repo Campaign — End Review Verdict

> **Status (2026-12-14): campaign closed.** Waves 0-6 and the end review (wave E1) are committed;
> every high and medium finding is fixed. Open items: McApp `doc/backlog.md` B31. End review:
> `2026-12-14_1200-campaign-end-review-verdict.md`.

Lens review of the whole campaign diff (MCProxy `b90d324..eb6b82e`, mc-chat `ac87aa0..923937b`,
webapp `a3b20b2..684ac2b`). 7 finders (correctness x4, live hostile input, test audit with ~95
mutants, parity + concurrency), 6 Opus verifiers. Every item below was reproduced against real
code or a running local app. "Reg" = introduced by the campaign.

## Fixed in wave E1

| Id    | Repo        | Sev        | Reg | Finding                                                                                                                                                                                  |
| ----- | ----------- | ---------- | --- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| E-01  | mc-chat     | medium     | new | Push endpoint `https://127.0.0.1\.fcm.googleapis.com/` passes the v13 check; `requests` connects to 127.0.0.1 (any LAN IP, 169.254.169.254). MCProxy accepts it, httpx does not connect. |
| E-02  | both        | low        | no  | Push check accepts LAN suffixes (`.localhost`, `.lan`, `.home`, `.home.arpa`, `.fritz.box`, `.internal`) that `lan_origin` treats as LAN.                                                |
| E-03  | both        | low        | no  | Push endpoint length unbounded (5 MB stored).                                                                                                                                            |
| E-04  | MCProxy     | low        | yes | Cap eviction and upsert are two commits: 5 concurrent new subscribes at 19 rows give 21-24 rows.                                                                                         |
| E-05  | MCProxy     | low-medium | yes | Feed message up to 24 h ahead is accepted, read cursor is clamped to now + 60 s: badge can never clear.                                                                                  |
| E-06  | both        | low        | mc  | `ALL`/`TIME` cursor key re-paired to `ALL<>DK5EN`, no row carries it: badge stuck at 1.                                                                                                  |
| E-07  | mc-chat     | low        | no  | Read cursor: no future clamp (parity gap), ts >= 2^63 / NaN -> 500, key length uncapped.                                                                                                 |
| E-08  | both        | low        | no  | Paging `before` >= 2^63: MCProxy 200 + ERROR traceback per request, mc-chat 500.                                                                                                         |
| E-09  | mc-chat     | low        | yes | First-run auth writes `mcp_users.json` before `mcp_admin_password`; JWT secret `write_text` then `chmod`.                                                                                |
| E-10  | webapp      | medium     | yes | Positions panel shows `33.9249 / 18.4241` for signed BLE coordinates (no `lat_dir`): S/W lost.                                                                                           |
| E-11  | webapp      | low        | yes | Snapshot merge passes the unpatched message to `statusPatch`: stale local ack hides server `failed`/`held`.                                                                              |
| E-12  | webapp      | low-medium | no  | Host switch does not cancel a pending read-cursor POST: box A's cursor lands on box B (`*`, group 262).                                                                                  |
| E-13  | webapp      | low        | yes | Outbox host check reads the setting, not the connected client (switch lag 800 ms): A's rows go out through B.                                                                            |
| E-14  | webapp      | low        | yes | Persistent 5xx re-POSTs once a minute for 6 h with no cap; 408/429 retire the row like a permanent 4xx.                                                                                  |
| E-15  | MCProxy     | low-medium | no  | `deploy_app` switches `current` to a slot without `.venv/bin/mcapp` (meta says incomplete); direct `mcapp.sh` run takes the service down.                                                |
| E-16  | MCProxy     | low        | no  | Runner rollback picks a venv-less newer slot over a good older one, then refuses it.                                                                                                     |
| E-17  | MCProxy     | low        | yes | `ssl-tunnel-setup.sh` never restarts mcapp: writes from the new public name get 403 until a restart. Guard logs nothing on refusal.                                                      |
| E-18  | MCProxy     | low        | no  | `check_suite_registration.py` misses an aliased import whose function name also exists elsewhere (classifier suite).                                                                     |
| T-gap | MCProxy, mc | test       | -   | Unpinned: origin guard PUT/PATCH/DELETE, Origin `0.0.0.0`, LAN suffix `endswith(".x")` (`evillocal`), `/events*`/`/health` passthrough.                                                  |

## Deferred to backlog (needs an operator decision or out of scope)

- Contract v14 text + vectors for E-01..E-03 and the empty-endpoint status (mc-chat 400, MCProxy
  pydantic 422, contract 422 `push_endpoint_refused`). The contract lives in mc-chat; reaching
  MCProxy needs a `git subtree pull`, which needs the operator's go.
- Cap policy: 20 unauthenticated subscribes evict every real subscription. Contract v13 requires
  eviction; refusing new endpoints at the cap is a contract change (operator decision).
- DNS-rebinding defence covers writes only; reads (`/events`, `/api/update/slots`,
  `/api/read_cursors`) answer a foreign Host. Q2 kept reads open; needs its own decision.
- Origin guard refuses same-origin writes via Tailscale/CGNAT IPv4, public IPs, `*.ts.net` (intended
  by Q2); `MCAPP_TRUSTED_ORIGINS` is undocumented. `ssl-tunnel-setup.sh` may leave `config.json`
  root-owned 0600 (unchecked on a box).
- `ssh_root_only_box` counts any uid >= 1000 login-shell user, password/keys ignored: root-only
  operator on an image with a key-less default user gets `PermitRootLogin no`. Narrower than before.
- Bloat purge all-or-nothing, no autoremove (design trade-off).
- Meta/epoch rename without fsync: empty epoch file re-runs every converge step (self-heals).
- Webapp: host switch leaves pendingSends bubbles queued and the legacy queue sends via the new
  host; outbox rows parked for another host are never reclaimed; unknown `delivery_status` written
  as-is (no backend sends one).
- Hourly rollup overwrite from the never-cleared in-memory partial bucket (pre-existing, needs > 8 d
  uptime and a station silent > 8 d). Fix: drop buckets older than the current window after flush.
- Test gaps: `inbound_clamp` bool/negative/non-finite, `_read_bounded` failure, mc-chat
  `BoundedSession stream=True`, `escape_like`, `.tmp` secret perms, webapp `applyNextBefore`,
  `snapshotStatus` held->failed, outbox `bulkPut` stamping, status 499, `fillsFixGap`, misc minors.

## Refuted claims (do not re-investigate)

- MCProxy push SSRF via backslash host: httpx resolves the whole string as a name, never 127.0.0.1.
- Lenient Host/Origin parsing (`localhost:evil.com`, duplicate Host): no browser can send it; two
  Host headers get 403.
- 403 body JSON vs text: webapp never branches on it.
- Outbox host key mismatch on a non-default port: settings are awaited before any outbox access.
- Hashtag page requests carrying `src`: both backends check the hashtag first.
- 5xx duplicate transmission on air: MCProxy only answers 5xx before anything is sent.
- `_push_tag` SIGPIPE under pipefail: exactly one output line, 0 of 300.
- `convkey_backfill` `src: null` crash: old code also aborted (NOT NULL); the path is a dead one-time import.
- Rollup overwrite caused by the startup prune: a restart empties the partial buckets.
- mc-chat `get_messages_page` unclamped limit and 4-variant dedup lookup: caller clamps; 0.34 ms.

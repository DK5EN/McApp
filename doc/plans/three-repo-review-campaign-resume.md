# Three-Repo Review Campaign — Resume Point

Read this first after a compaction or in a new session. Keep it to one screen.

- **Verdict:** `doc/plans/2026-12-13_2030-three-repo-review-verdict.md` (96 findings, ids P-, D-, C-, W-, T-).
- **Plan:** `doc/plans/2026-12-13_2100-three-repo-review-impl-plan.md` (waves, file ownership, gates).
- **Skills:** `/orchestrate-waves` for dispatch, `/fable-review` §4 for the advisor gate.

## State

- **Campaign status:** approved 2026-12-13; all prompting commands of plan section 8 pre-approved,
  including the one-time contract `git subtree pull` at the wave 2 gate. Run all waves through,
  report once at the end.
- **Next step:** wave 2 (plan section 6). Waves 0 and 1 done.
- **Reviewed commits:** MCProxy `b90d324`, mc-chat `ac87aa0`, webapp `a3b20b2`, all `development`.
- **Documents:** the health-log section §75, the verdict, the plan and this file are committed on
  `development` (2026-12-13). No source file was changed by the review.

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

## Wave results

- **Wave 1** (2026-12-13): 7 writers, advisor APPROVED with 3 should-fix, all applied (positions panel
  "-74W", `*.localhost` + bare suffix as LAN names in both ports, a test pinning the BLE client's
  in-flight reset). Orchestrator fixes: mc-chat first-run password to a 0600 file
  `mcp_admin_password` (it would otherwise be unrecoverable), mc-chat size ratchet. Proof:
  lenient-origin mutant red on the rebinding rows. Gate: MCProxy `GATE: PASS`; mc-chat
  `pytest -m "not live"` 3275 passed (the `profile/` tests are live-only, CI excludes them).
  Real surface: curl against the launcher; Chrome: W2NYC-1 drawn at -74, Munich unchanged, a
  cross-origin write from the dev origin is accepted, no CORS errors.

## Open items and follow-ups

- BLE client `keepalive_expiry` (5 s) equals uvicorn's keep-alive; a dropped idle connection now
  fails a send instead of retrying it. Consider 2 s (advisor note, wave 1). Decide at campaign end.
- mc-chat's origin guard skips any path starting with `/health`, MCProxy only `/health` exactly.
  Harmless; noted for the end review.
- `/tmp/mcchat-probe.FFso` (wave 0 scout) holds a generated mc-chat MCP admin password in
  `run.log`; deleting it was refused in this session, so the operator should delete it.

## Local launchers

Never `uv run mcapp`.

- **MCProxy:** `uv run python /tmp/mcapp-launcher/launch.py 18080` from the repo root. Real
  `MessageRouter(storage)` (never started) + `SSEManager("127.0.0.1", port)._create_app()` +
  `uvicorn` on 127.0.0.1, temp DB and `MESHCOM_VAPID_PATH` in a fresh temp dir, callsign DK5EN-98
  (same setup as `route_table_tests.py`). Verified 2026-12-13: `/health`, `/api/status`, `/events`
  answer. If /tmp was wiped, rebuild it from that description.
- **mc-chat:** `H=$(mktemp -d); HOME=$H /Users/martinwerner/WebDev/mc-chat/.venv/bin/python -I
/tmp/mcchat-launcher/shim.py` (port 18765). The shim patches `uvicorn.Config` to bind 127.0.0.1
  (stock `main.py:600` hard-codes 0.0.0.0) and runs `main()` with `--api-only --no-scraper
--api-port 18765`; `HOME` redirects `~/.meshcom-mock` (DB, JWT secret, MCP users). Verified
  2026-12-13: `/health`, `/api/status`, `/events`. Caveat: the startup blocklist loader fetches
  `sperrliste.json` from GitHub (read-only GET, no switch to disable it); no UDP, BLE or MCP traffic.

## Plan critic

Done 2026-12-13 (fresh Opus agent). The changes it caused are listed in plan section 10.

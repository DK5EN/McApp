# Reconnect recovery: no terminal give-up for transient failures

Status: PLAN, awaiting operator approval. Bug report:
`~/homeautomation/rpizero/aiops/pi-ops/2026-12-15-mcapp-applink-reconnect-gives-up.md` (INC-148).
Baseline: MCProxy `development` 016c0a6, webapp `development` 1319929.

## Root cause (verified)

`_retry_connect` (`ble_service/src/main.py:864`) walks `RECONNECT_DELAYS_S = (5, 10, 20, 60)`
once, emits `reconnect_exhausted` and returns. A new attempt starts only on another unexpected
disconnect, startup or a password push, none of which can happen while disconnected. mcapp
(`src/mcapp/ble_client_status.py:215`) only sets ERROR and toasts. Errno 101 attempts count
like any other failure (`ble_adapter_applink.py:260` maps every `OSError` to `DISCONNECT_LOST`).
The startup auto-connect (`_STARTUP_CONNECT_PROFILE`) has the same 4-step limit.

## Target behaviour

| Phase        | When                                                  | Cadence                                       | Counts as attempt  |
| ------------ | ----------------------------------------------------- | --------------------------------------------- | ------------------ |
| fast         | first 4 attempts (unchanged)                          | 5, 10, 20, 60 s                               | yes                |
| slow         | after the fast phase, until success or a stop         | 60, 120, 240, then 300 s capped, indefinitely | yes                |
| network-wait | last failure was `ENETUNREACH` / `ENETDOWN` (own net) | probe every 10 s                              | no (phase is held) |

- Stops (unchanged): user disconnect, `/api/ble/cancel_reconnect`, a node-said-stop
  (`_stop_after_failed_attempt`), a stop recorded by another path, the BLE PIN suppression exit
  (`main.py:784`), service shutdown.
- `EHOSTUNREACH` is NOT a local-network error: on a LAN it means ARP failed, i.e. the node is
  off. It goes through the normal fast/slow schedule.
- A backend's `retry_after_s` stays a floor on every wait (4429: 60 s, 503: 10 s).
- Applies to both profiles (auto-reconnect and startup) and both transports (BLE has no
  network-wait class; it only gains the slow phase).
- **User actions preempt the background loop**: `/api/ble/connect` and a transport switch from
  the connect dialog (`scan_adapter_or_409`, `transport_manager.py:244`) cancel and await a
  running reconnect/startup task via `_cancel_background_connect_tasks` (as
  `/api/ble/ensure_connected` already does) instead of answering 409. Without this, the
  operator's 08:33 switch to BLE would have been refused for as long as App Link kept
  retrying. A plain same-transport scan keeps its 409 `wait_or_cancel` (see open question 2).

## Wire contract (fixed before dispatch, all three repos code against it)

ble_service status event `reconnecting`, all phases:

```json
{
  "state": "reconnecting",
  "attempt": 7,
  "max_attempts": 0,
  "phase": "slow",
  "next_retry_in": 240,
  "device_name": "...",
  "device_address": "..."
}
```

- `phase`: `"fast" | "slow" | "network_wait"` (new, additive).
- `max_attempts`: `4` in the fast phase (byte-identical to today), `0` = unbounded in
  `slow` / `network_wait`.
- `attempt` keeps counting across phases; `network_wait` probes do not increment it.
- `reconnect_exhausted` is no longer emitted for transient failures. The constant and all
  consumers stay (older ble_service builds, cached PWA bundles).
- `GET /api/ble/status` gains `reconnect_phase` (additive, `None` when not reconnecting).

mcapp relay (`ble_status`, `command: "reconnecting BLE"`): passes `phase` and `next_retry_in`
through; `msg` becomes `Reconnecting to X (attempt N, next try in Ns)` when `max_attempts == 0`,
`Waiting for network (retrying every 10 s)` in `network_wait`, unchanged in `fast`.

Logging budget (journal): ble_service one INFO per counted attempt (as today); one WARNING at
fast to slow (`... fast attempts used up, retrying every 60-300 s`, mcapp mirrors it, so pi-ops'
`reconnect exhausted` grep must change to `fast attempts used up`); one INFO entering and one
leaving `network_wait`, probes at DEBUG. 30 min node off is about 12 lines.

## Waves

### Wave 1: three parallel implementers (disjoint files, two repos)

| Agent | Scope                                                                                                                                                                                                                                                                                                               | Exclusive files                                                                                                                                                                                                                                           |
| ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A     | ble_service: new pure policy module (schedule, phase, errno class); move `_RetryProfile` + both profiles into it; rework `_retry_connect` to fast/slow/network-wait; App Link maps `ENETUNREACH`/`ENETDOWN` to `DisconnectInfo("net_unreachable", stop=False)`; connect + transport switch preempt background tasks | `ble_service/src/reconnect_policy.py` (new), `ble_service/src/main.py`, `ble_service/src/ble_adapter_applink.py`, `ble_service/src/transport_manager.py`, `ble_service/src/ble_models.py` (status field), `scripts/ble_reconnect_recovery_tests.py` (new) |
| B     | mcapp relay: `phase`, `next_retry_in`, new `msg` texts, fast-to-slow WARNING                                                                                                                                                                                                                                        | `src/mcapp/ble_client_status.py`, `src/mcapp/ble_transport_status_tests.py`                                                                                                                                                                               |
| C     | webapp: reducer stores `phase`/`nextRetryIn`; modal shows "Reconnecting, attempt N, next try in Ns" / "Waiting for network" when `maxAttempts == 0`; the 120 s reconnect safety timeout in `useBtConnectionState.ts:662` re-armed from `next_retry_in + 60 s` (a 300 s cadence would otherwise drop the state)      | `src/stores/bleStatusReducer.ts`, `src/stores/bleStore.ts` (only if a field needs adding), `src/composables/useBtConnectionState.ts`, `src/components/bluetooth/BtConnectionModal.vue`, their `__tests__` specs                                           |

Orchestrator-owned hotspot: `scripts/run_startup_tests.py` (register agent A's new suite),
`scripts/file_size_baseline.json` (lower `main.py`'s entry only if it shrank; never raise).

Constraints given to every brief: no git, no whole-repo formatter, no network beyond loopback,
nothing touches mcapp.local or a real node. `ble_service/src/main.py` is pinned at 1781 lines
and may not grow: the profile/policy extraction is the module-boundary split that pays for the
new loop. `scripts/ble_service_tests.py` (6860, pinned) gets no new tests; they go into the new
suite. `useBtConnectionState.ts` is pinned at 807 in the webapp.

Agent A's required tests (fail before, pass after, before-run output in the report):

1. Ladder does not end: after 4 failures the loop keeps going in `slow` with 60/120/240/300/300.
   Regression test for INC-148: fails on today's code (returns `False` after 4).
2. `ENETUNREACH` failures hold the phase and do not increment `attempt`; first non-network
   failure resumes where it was; success after the network returns ends the loop.
3. `EHOSTUNREACH` and `refused` advance the normal schedule.
4. User disconnect and `cancel_reconnect` during a slow-phase sleep end the loop at once.
5. A node-said-stop (4401) mid-slow-phase ends the loop; 4429's 60 s floor is honoured.
6. Startup profile: same transitions, 30 s per-attempt timeout unchanged.
7. `/api/ble/connect` and a BLE scan from an App Link backend during the slow phase cancel the
   loop and proceed (no 409).
8. The fast phase's `reconnecting` events are byte-identical to today apart from `phase`.

Time sleeps are injected (the policy returns delays; tests patch the sleeper), so the suite runs
in well under a second and offline.

### Wave 1 gate (orchestrator)

1. `ls` the new files, register the suite, size checks in both repos.
2. Cheap checks, then an advisor pass (fresh Opus, medium) on the combined diff against the
   contract and tests above, with a real-input lens on the errno mapping.
3. Reproduce test 1 myself: red on 016c0a6's `_retry_connect`, green with the fix, red again
   with one mutation (slow phase disabled).
4. `./scripts/gate.sh` (both repos) on the approved state.
5. Real-surface check on this Mac: ble_service in dev mode on App Link against
   `scripts/applink_fake_node.py` on loopback. Kill the fake node for 3 min (refused, into
   slow), restart it, observe the reconnect within one slow interval; then `/api/ble/disconnect`
   during slow, observe no further attempts. Webapp in a browser against the local mcapp:
   the modal shows the slow-phase text and does not fall back to "Disconnected" after 120 s.
6. Commit per repo: `[fix] Reconnect keeps retrying after the fast ladder (INC-148)` in MCProxy,
   `[fix] Show unbounded reconnect phases` in webapp.

### Wave 2: field verification (after the operator's OK, not part of approval)

Cut a dev release (`/dev-release`) and deploy to mcapp.local. Acceptance criteria 1 and 2 of the
bug report need App Link active and either a 3-min WiFi cut on mcapp.local or a reboot of
DK5EN-98, the production gateway. Both need an explicit go each time, so this wave is offered
separately.

## Cost and wall-clock

| Step         | Agents                         | Est. wall-clock | Est. cost   |
| ------------ | ------------------------------ | --------------- | ----------- |
| Wave 1       | 3 x implementer, Sonnet medium | 25-30 min       | ~$6-9       |
| Advisor      | 1 x Opus medium                | 8-10 min        | ~$3-4       |
| Rework (60%) | 1 x implementer, Sonnet high   | 15 min          | ~$3-4       |
| Gate + local | orchestrator                   | 20-25 min       | ~$4         |
| **Total**    |                                | **~1.5 h**      | **~$15-20** |

The plan critic was skipped: 1 implementation wave, 3 writers (the threshold is 3+ waves or 4+
writers).

## Permission prompts to pre-allow

- `git commit` in MCProxy and webapp (explicit paths, on `development`).
- No push, no release, no deploy in this plan (Wave 2 is separate).

## Open questions

1. **Slow-phase cap 300 s?** A node coming back waits at most 5 min. Shorter (120 s) costs more
   log lines and BLE connect attempts; longer saves nothing measurable. Recommendation: 300 s.
2. **Same-transport scan during the slow phase:** keep today's 409 with "cancel reconnect"
   (recommended: a scan does not mean "stop chasing my node"), or let a scan cancel the loop?
3. **Wave 2 field test:** App Link on mcapp.local is off since 08:33 (BLE active). Verify on
   the box by switching back to App Link for the test, or accept the local fake-node check plus
   the next natural AP reboot (Tuesday) as evidence?
4. **pi-ops grep**: change the skill's `reconnect exhausted` alert to `fast attempts used up`,
   or should the alert fire only after, say, 30 min in the slow phase? Recommendation: alert on
   30 min continuous slow phase; the fast-to-slow line alone is not an incident.

## Campaign state

- Approved 2026-12-15 with all recommendations; decision 3: no on-box test without a separate
  go, evidence is the local fake-node check plus the next Tuesday AP reboot.
- Wave 1 start: MCProxy `016c0a6`, webapp `1319929`; both trees clean except this plan file.
- Wave 1: implemented (A ble_service, B mcapp relay, C webapp). Three advisor rounds:
  round 1 rework (loop self-cancel, second endless loop, untested errno mapping, mcapp log
  volume, loose assertions); round 2 rework (Python 3.11 `wait_for` child task defeated the
  task-identity guard, replaced by the ContextVar `IN_RETRY_LOOP`; a success with the link
  already down now counts as a failed attempt); round 3 APPROVED. Local fake-node harness
  PASS (reconnected 75 s after the node returned; no attempts after a user disconnect).
- Deviations: `/api/ble/connect` preempts inside `_connect_and_initialize` (the route body
  is sha256-pinned); shared BLE fakes split into `scripts/ble_fakes_tests.py` (the pinned
  `ble_service_tests.py` could not grow); mcapp relays `network_wait` frames at most once
  per 60 s; probe failures log at DEBUG.
- Follow-ups (not in this campaign): pi-ops alert to fire after 30 min of continuous slow
  phase instead of on `reconnect exhausted` (decision 4); Wave 2 field check only with the
  operator's go (decision 3).

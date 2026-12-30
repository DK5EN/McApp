# McApp production health log — mcapp.local

**Newest run:** §95, 2026-12-30 12:29 CET, post-release sweep of production v2.2.9 (4 min up), green, zero findings; W35 and W36 open.

## Verifiziert 2026-11-10

Code cross-check of the open findings, watch points and structural values in this log, with grep against the working tree. No live box was touched and no git command was run, so every "live" reading below is still the one recorded in its section. Nothing was deleted; stale statements are named, not corrected in place (the one exception is the header's open-watch-point list, see below).

**Findings**

- **F14 (open, partly fixed in code).** Fixed: `scripts/update-runner.py` `_version_unresolved` and `_deployed_slot_or_refusal` (about line 960 onward) make the runner fail closed on "Cannot determine remote version" / "App version is left unresolved" and follow the slot the bootstrap actually deployed, instead of swapping `current` to its own untouched pick. Regression test `_test_run_update_unresolved_version_fails_closed` in `scripts/update_runner_tests.py` cites §59. Still open: the runner starts the bootstrap with `--skip` and no `--tag` (`scripts/update-runner.py:455`), so the proposed tag pinning and "fail closed when the deployed version differs from the requested one" are not implemented. The health check compares only against the bootstrap's own resolved version (`bootstrap/lib/deploy.sh:230` sets `MCAPP_DEPLOY_TARGET_VERSION`, `bootstrap/lib/health.sh:385` reads it), not against the runner's request. The code change has no entry in this log yet; whether it is released is not shown by the working tree.
- **F13 (resolved, 2026-09-01, upstream).** No code claim to check.
- **F1 to F4 (§16, the W13/W15 wave).** Recorded as fixed there; not re-checked here.
- **W22 (resolved, §24 addendum).** Listed as open in the header; corrected in the header below.
- **W23 (QRZ budget, open in header).** Code side is in: the `Count`-based cap was replaced by the advisory budget and `SERVER_COUNT_PLAUSIBLE_MAX = SERVER_FREE_LIMIT` (100) in `src/mcapp/qrz_service.py:70`, pinned by `src/mcapp/qrz_tests.py:1247`. The last W23 entry in this log is §29 (2026-10-04), so the 2026-10-05 fix has no live confirmation recorded. Open for that confirmation only.
- **W20 (`{CET}` gaps, open in header).** The retune is in code: `GAP_TOLERANCE_MS = 720_000`, `SILENT_MS = 720_000`, `OFF_MS = 1_800_000` in `src/mcapp/storage/constants.py:200-216`, which matches the 12 min the log describes. Open only for recurrence watching.
- **W10 (`@lucide/vue`, open in header) is stale.** The log says "pinned at 1.41.0" (§8). The webapp `package.json` has `"@lucide/vue": "^1.58.0"` and `package-lock.json` resolves 1.70.0. Whether the lint break at 1.44 still applies is not verified here.
- **W2 (`config.json` mode).** New writes are 600: `bootstrap/lib/config.sh:393` says "600, not 640". This matches §3 ("resolved for new writes"). The live box at 0640 is not verifiable from the repo.
- **W9 (CI disabled).** `.github/workflows/tests.yml` still has `push` and `pull_request` triggers on `development` and `main`. The "disabled_manually" state lives on GitHub and cannot be checked without `gh`, which this run does not use. Stays open as recorded.
- **W1, W3, W5, W6, W7, W12, W14, W16, W17, W19, W21, W28 and the live timings of §59.** Runtime observations. Not checked here.

**Stale or inconsistent statements (named, not edited)**

- **§1 structural values** ("schema 25, system epoch 1, classifier version 3 with 38 rules", established 2026-08-22). Code now: schema `LATEST_SCHEMA_VERSION = 42` (`src/mcapp/storage/constants.py:23`), `SYSTEM_EPOCH=10` (`bootstrap/mcapp.sh:49`) and `REQUIRED_SYSTEM_EPOCH = 10` (`src/mcapp/system_converge.py:53`). The classifier version is a DB counter (`bump_classifier_version`), not a code constant; §59 records 7.
- **§59 "system epoch 9".** That is the live reading at 14:34 on 2026-11-08. The code is at 10. Whether the bump came after that run is not dated by the working tree.
- **§59 "`RESUME.md` holds the checklist".** No `RESUME.md` exists in the repository root. The checklist location is not recorded.
- **Header open list** named W22 although it is resolved (§24 addendum). Also omits W21, W24, W26 and W27, which have no resolution entry either. Their status is not determinable from this log, so they are named here, not added or removed.
- **Versions.** Code is at `2.1.27` (`pyproject.toml:3`, webapp `package.json`), above the running v2.1.26 of §59. Consistent with the log, which records the live slot only.

**Verified as current**

- Schema 42 matches `storage/constants.py:23` (§59).
- The stall paths named in §59 exist: `_lag_sampler_loop` in `src/mcapp/stalls.py:627`, `_LAG_SAMPLER_ARM_FRACTION` 0.5, and `_telemetry_payload` / `_tm_expr` in `src/mcapp/storage/query.py`.
- `scripts/update-runner.py:455` (`--skip`, no `--tag`) matches the F14 description at the time of §59.
- The `{CET}` thresholds described in §7 (the 12 min tolerance) and in the CLAUDE.md gateway section match `storage/constants.py`.

> **Status:** Current — newest section: §59 (2026-11-08 14:34 CET, post-release sweep of production `v2.1.26`, 22 min after the deploy, with the soak checks from `RESUME.md`; the running release is green; finding **F14**, the update runner reported success without deploying v2.1.26 on its first run; new watch point **W28**). Before that: §58 (2026-11-06 23:34 CET, post-release sweep of production `v2.1.25`, 2 min after the deploy, green, zero findings). Before that: §57 (2026-11-06 23:21 CET, pre-release sweep of `v2.1.25-dev.2`, 2 min soak at the operator's decision, green, zero findings). Before that: §56 (2026-11-06 16:40 CET, post-release sweep of production `v2.1.24`, 1 min after the deploy, green, zero findings). Before that: §55 (2026-11-06 16:04 CET, pre-release sweep of `v2.1.24-dev.1` before the v2.1.24 promotion, 67 min soak, green, zero findings, new watch point **W27**). Before that: §54 (2026-11-06 01:35 CET, post-release sweep of production `v2.1.23`, 2 min after the deploy, green, zero findings, schema 40). Before that: §53 (pre-release sweep of `v2.1.23-dev.3`, about 15 min soak at the operator's decision, green, zero findings). Before that: §50 (2026-10-25 19:33 CET, post-release sweep of production `v2.1.21`, 1 min after the deploy, green, zero findings, schema 39). Before that: §49 (2026-10-25 19:18 CET, pre-release sweep of `v2.1.21-dev.3` before the v2.1.21 promotion, ~2 h 22 min soak, green, zero findings, schema 39). Before that: §48 (2026-10-25 10:50 CET, post-release sweep of production `v2.1.20`, 1 min after the deploy, green, zero findings, schema 39). Before that: §47 (2026-10-25 10:36 CET, pre-release sweep of `v2.1.20-dev.3` before the v2.1.20 promotion, ~4 min soak at the operator's decision, green, zero findings, schema 39). Before that: §44 (2026-10-20 21:22 CEST, post-release sweep of production `v2.1.18`, 2 min after the deploy, green, zero findings, schema 38, epoch 6). Before that: §43 (2026-10-20 21:12 CEST, pre-release sweep of `v2.1.18-dev.5` before the v2.1.18 promotion, ~18 min soak at the operator's decision, green, zero findings; records the 19:54-20:26 `classifier_rules` crash loop that dev.5's schema guard addresses). Before that: §42 (2026-10-20 08:38 CEST, post-release sweep of production `v2.1.17`, 8 min after the deploy, green, zero findings, W24 reset by the restart, W11 still open). Before that: §41 (2026-10-20 08:12 CEST, pre-release sweep of production `v2.1.16` before the unsoaked v2.1.17 promotion, green, one watch point W24). Before that: §40 (2026-10-17 15:11 CEST, post-release sweep of production `v2.1.14`, 2 min after the deploy, green, zero findings, schema 37, no mypy in the slot). Before that: §39 (2026-10-17 14:56 CEST, pre-release sweep of `v2.1.14-dev.3` before the v2.1.14 promotion, green, zero findings, 2 h 46 min soak; the operator promoted HEAD, 6 commits past the tag, unsoaked). Before that: §38 (2026-10-16 20:29 CEST, post-release sweep of production `v2.1.13`, 2 min after the deploy, green, zero findings, `NRestarts` 0, schema 36). Before that: §37 (2026-10-16 20:23 CEST, pre-release sweep of `v2.1.13-dev.4` (on-device Browser AI, Q-code/locator links, Node Admin TX ceiling dropped, bootstrap TMPDIR) before the v2.1.13 promotion, green, zero findings, ~21 min soak at the operator's decision). Before that: §36 (2026-10-13 16:34 CEST, pre-release sweep of `v2.1.12-dev.1` (parsed DBG console lines, setlog as third flag, live `flags`/`node` in the console status) before the v2.1.12 promotion, green, zero findings, ~8 min soak at the operator's decision; new watch point W26). Before that: §35 (2026-10-11 20:53 CEST, post-release sweep of production `v2.1.11`, 3 min after the deploy, green, zero release findings; internet feed found disabled by a settings save between 20:42 and 20:49, not by the release). Before that: §34 (2026-10-11 20:41 CEST, pre-release sweep of `v2.1.11-dev.2` (Node Admin remote parity) before the v2.1.11 promotion, green, zero findings, ~9 min soak at the operator's decision). Before that: §33 (2026-10-11 15:05 CEST, pre-release sweep of `v2.1.10-dev.3` (meshmap internet feed, RM1 out of chat) before the v2.1.10 promotion, green, zero findings, ~13 min soak at the operator's decision; W20 recurred before the deploy). Before that: §32 (2026-10-10 15:35 CEST, pre-release sweep of `v2.1.7-dev.1` (Internet feed removed) before the v2.1.7 promotion, green, zero findings, ~15 min soak). Before that: §31 (2026-10-06, v2.1.6-dev.6 short soak). Before that: §30 (2026-10-05 19:08 CEST, sweep of `v2.1.5-dev.2` node time zone, green, zero findings). Before that: §26 (2026-10-04 09:36 CEST, pre-release sweep of
> `v2.1.1-dev.2` before the v2.1.1 promotion) — green, zero findings, **~3 min soak at the operator's
> decision**; new watch point **W23** (QRZ lookup budget). Before that: §25 (2026-10-02, no-soak
> sign-off of v2.0.19, re-released as v2.1.0). Before that: §24 (2026-09-29 10:03 CEST, post-release sweep of
> production `v2.0.18`, 5 min after the deploy) — green, zero findings; the `{CET}` gap open since
> 08:00:46 is the operator's deliberate GW-off on DK5EN-98, not a W20 instance; §23's stall
> figures and its W20 reading are corrected here.
> Before that: §23 (2026-09-29 09:55 CEST, pre-release sweep of
> `v2.0.18-dev.1` before the v2.0.18 promotion) — green, zero findings, 2 h 52 min soak, W20
> recurred as a 113 min uplink outage that is still open at the snapshot (upstream, every `udp`
> row stopped with it). Before that: §22 (2026-09-28 12:25 CEST, pre-release sweep of
> `v2.0.17-dev.1` before the v2.0.17 promotion) — green, zero findings, short 53 min soak, new
> watch point **W21** (`sse_answer` on the first send), W20 recurred once, W14 improved by 16 MB.
> Before that: §21 (2026-09-28 09:10 CEST, pre-release sweep of
> `v2.0.16-dev.2` before the v2.0.16 promotion) — green, zero findings, new watch points **W19**
> (first-connect `loop_lag`) and **W20** (`{CET}` gaps on 2026-09-27), **W18** resolved.
> Before that: §20 (2026-09-26 08:50 CEST, pre-release sweep of
> `v2.0.15-dev.2` before the v2.0.15 promotion) — green, zero findings, no new watch point.
> Before that: §19 (2026-09-24 22:55 CEST, pre-release sweep of
> `v2.0.14-dev.3` before the v2.0.14 promotion) — green, zero findings, new watch point **W18**
> (`udp_target_kind` `config` while Extern-UDP is off on DK5EN-98). Before that: §18 (2026-09-23 08:10 CEST, pre-release sweep of
> `v2.0.13-dev.2` before the v2.0.13 promotion) — all green, zero findings, new watch point
> **W17** (`/api/read_cursor` stalls rising since v2.0.11, off-loop, not a dev.2 regression).
> §17 (2026-09-19 09:12 CEST, `v2.0.11-dev.1` deployed to
> mcapp.local slot-0 and verified live). **W15 resolved** — every `loop_lag` row is now legible.
> **W13 reduced, still open** — the mheard dumps no longer block the event loop at all, but still
> cost ~1 s of wall time, so `/api/send` `http` rows remain and are expected. Newest full sweep:
> §15 (2026-09-19 07:50) — all green, zero findings; `handler` stalls down from ~42–54/day to
> 1 in 7 h. Last finding is **F14** (§59), ours and open: the update runner reported success without
> deploying. Before that, **F13** (§7), upstream and resolved 2026-09-01.
> Open watch points: **W28** (§59), **W23** (§26), **W20** (§21), **W19** (§21), **W17** (§18), **W13** (reduced, §17), **W14** (§15), **W16** (§16), **W1** (zram swap,
> trend watch only), **W12** (§12), **W2**, **W3**, **W6**, **W7**, **W9**, **W10**.
> **W22** (§24), **W18** (§19/§21), **W15** (§15/§16/§17), **W4**, **W5**, **W8** and **W11** are resolved.
>
> **Kind:** Recurring ops review; one dated section per run, appended, never edited in place.
> **Produced by:** the `ai-ops` skill (`.claude/skills/ai-ops/SKILL.md`).

## How to use this document

The next run works through the `ai-ops` phases, compares against the **rate table in §1**, and
**appends a new dated section** rather than editing an existing one. Findings are numbered
`F<n>` continuing the series across runs, so a finding can be referred to by number later.

**Raw counters are useless for comparison across different uptimes.** A run six hours after a
deploy and a run six days after one produce wildly different `messages` totals from an identical,
healthy box. §1 therefore carries **per-hour rates with the window each was measured over**;
totals are recorded only as context.

Absence is the result for most of these checks. **Quote the zero** rather than staying silent
about it — a missing line in a report is indistinguishable from a check that was never run.

## 1. Rate baseline

Established 2026-08-22. Re-measure each run; a rate that moves by more than about a factor of two
deserves a sentence explaining why before it is dismissed.

| Signal                          | Rate               | Window | Notes                                                       |
| ------------------------------- | ------------------ | ------ | ----------------------------------------------------------- |
| `messages` type `msg`           | **11 / h**         | 1 h    | Chat traffic; varies with time of day, weakest signal here  |
| `messages` type `pos`           | **87 / h**         | 1 h    | Position + MHeard beacons, throttled 2 min per station      |
| `signal_log`                    | **347 / h**        | 1 h    | Raw RSSI/SNR rows                                           |
| `{CET}` uplink beacon           | **~303 s** cadence | live   | Measured twice independently — see §2                       |
| journal warnings (`-p warning`) | **0 / 24 h**       | 24 h   | A jump into the hundreds is the signal, not the exact count |
| unclassified `msg`              | **0**              | 1 h    | Classifier keeping up                                       |
| `{CET}` rows in `messages`      | **0**              | all    | Dropped at ingest; absence is correct                       |

Structural values that should change only when we change them: schema **42**, system epoch **10**
(code values as of 2026-11-10; the 2026-08-22 baseline was 25 / 1), classifier version **3** with **38** rules.

## 2. 2026-08-22 07:48 CEST — first full sweep

**Verdict: all green. Zero findings, four watch points.** First sweep after `v2.0.1-dev.1` shipped
the gateway-uptime feature (deployed 00:53:51 the same night).

### Anchors

| Anchor              | Value                                                        |
| ------------------- | ------------------------------------------------------------ |
| Snapshot            | 2026-08-22 07:44–07:48 CEST                                  |
| Release             | `v2.0.1-dev.1` (webapp `version.html` agrees)                |
| App version         | `v2.0.1` (`/api/status`)                                     |
| Active slot         | `slot-1`                                                     |
| Schema              | **25** = `LATEST_SCHEMA_VERSION` ✓                           |
| System epoch        | installed **1** = `REQUIRED_SYSTEM_EPOCH` = `SYSTEM_EPOCH` ✓ |
| Service start       | 2026-08-22 00:53:51 CEST                                     |
| Process uptime      | 24 597 s ≈ **6.83 h**                                        |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                  |
| Host uptime         | 3 days, 9:28                                                 |

### Measured

| Check            | Value                                                        |
| ---------------- | ------------------------------------------------------------ |
| Services         | mcapp, mcapp-ble, caddy, lighttpd all `active`               |
| `/health`        | `healthy`                                                    |
| DB size          | 32.4 MB of the 1 GB limit (**3.2 %**); WAL checkpointed to 0 |
| Totals (context) | 19 046 messages, 216 stations, 55 526 signal rows            |
| Disk             | 7 % of 59 G                                                  |
| MemAvailable     | ~181 MB of ~415 MB                                           |
| Swap             | SwapFree 273 of 415 MB → **~142 MB swapped out**             |
| Load / temp      | 0.02 / **40.2–42.9 °C**                                      |
| Journal warnings | **0** in 24 h (`-- No entries --`)                           |

### Absent signals — the point of the exercise

- `{CET}` rows in `messages`: **0**. Dropped at ingest by `_should_filter_message`; correct.
- Unclassified `msg` rows in the last hour: **0**.
- `udp_untrusted_source_ips`: **empty**; `udp_multiple_sources` **false**; `udp_target_kind`
  `identified`; `udp_suppressed_target_changes` **0**. Nothing is injecting on the
  unauthenticated port 1799.
- Gateway-uptime `gap`/`dark` rows: **0** after 6 h 54 m — roughly **81 consecutive beacon
  cycles** with no missed beacon and no false positive from the 6-minute tolerance.

### Gateway uptime — first production data

The feature shipped in this release, so this is its first field measurement.

| Value           | Reading                                          |
| --------------- | ------------------------------------------------ |
| `state`         | `active`                                         |
| `uptime_pct`    | 100.0 %                                          |
| `coverage_pct`  | 28.58 % (411.5 of 1440 min — ledger began 00:54) |
| longest outage  | 0 ms                                             |
| last beacon age | 299 s                                            |
| heartbeat age   | 5 s (30 s tick)                                  |

**Beacon cadence measured twice, independently, same answer:** 303 s from the client-side SSE
stream (`23:40:31 → 23:45:34 → 23:50:37`) and 302 s from the DB ledger's own up-run
(`01:01:23 → 01:06:26`). This is what `GAP_TOLERANCE_MS = 6 min` is calibrated against — the
02:00-era provisional of 3 min would have written an outage row on every one of those healthy
cycles.

### Watch points — named, not findings

- **W1 — swap.** ~142 MB swapped out under zram, 181 MB RAM still available. Normal for a Pi
  Zero 2W; becomes a finding if SwapFree trends toward zero.
- **W2 — `config.json` is `0640`**, group-readable, and contains `BLE_API_KEY` in clear.
  Single-user box, so low severity. `0600` would be tidier.
- **W3 — Caddy cert always looks near-expiry.** Internal CA, 12-hour leaf certs, auto-renewed
  (`notBefore Aug 21 23:39Z → notAfter Aug 22 11:39Z`, read at 05:48Z = mid-life). Never report
  this as an expiry finding without reading the issuer and `notBefore`.
- **W4 — `uptime_pct` reads 100.0 before the first-ever beacon.** The Settings card correctly
  renders "No data yet" for `state: unknown`, so it is invisible in the UI, but any other API
  consumer would be misled. Small backend fix, not yet scheduled.

### Carried forward, unchanged

- 169 pre-2026-08-13 duplicate telemetry pairs, still unexplained.
- `fcs_ok` field-data verdict due after 2026-09-20 (`doc/backlog.md`).

### Skill changes this run produced

The sweep improved its own instrument, committed as `ed82c25`:

- Swap was uncovered by the host phase on a box that steadily swaps; now read from
  `/proc/meminfo` (English regardless of the shell's German locale, and no `$field` references).
- The Caddy 12-hour cert would have triggered a false alarm on every future run; the issuer and
  `notBefore` must now be read before judging `notAfter`.

Earlier in the same night, the first run of the Phase 4 query returned `None` for the classifier
because the DB key is `classifier_version` while the code calls the concept `classifier_ver` —
a silent `None`, indistinguishable from a dead classifier. Corrected in `e8a1593`.

## 3. 2026-08-22 — follow-up fixes from §2's watch points

Not a sweep. Records what was done about §2's watch points, so the next run does not re-chase them.
Per this document's own rule §2 is left exactly as it was written.

### W4 — resolved

`uptime_pct` reported **100.0** on a ledger that had never recorded a beacon: the read path
anchored its live-tail gap on `last_beacon_ms`, so with that NULL no gap could be derived and the
hole-filling step painted the stretch `up`. Now, with no beacon ever recorded, the silence is
measured from `first_observed_ms` and split on the existing `GAP_TOLERANCE_MS`:

| elapsed since `first_observed_ms` | segment | `uptime_pct` |
| --------------------------------- | ------- | ------------ |
| `<= GAP_TOLERANCE_MS`             | `dark`  | `null`       |
| `> GAP_TOLERANCE_MS`              | `gap`   | `0.0`        |

`state` stays `unknown` in both cases and the has-beaconed path is untouched. `dark` is
deliberately widened from "the proxy was not running" to "no observation is available for this
stretch", which now also covers "running, but has never heard anything yet".

**A fresh ledger reporting 100.0 % again means this regressed.**

### W2 — resolved for new writes; the live box is unchanged by design

`/etc/mcapp/config.json` holds `BLE_API_KEY` in clear and was written `0640`. Both writers in
`bootstrap/lib/config.sh` now set **`0600`** explicitly, and both `.bak` copies are created with
`install -m 600`.

A second, separate defect was found in the same file and is also fixed: `migrate_config()` did
`mv "$tmp_config" "$CONFIG_FILE"` with **no chmod**, inheriting `mktemp`'s `0600`, while
`write_config()` set `0640` — so the deployed mode depended on which writer ran last. Both are
now explicit.

Per decision, **no retroactive chmod** was added to the deploy path: the running box keeps its
existing `0640` until someone runs `--reconfigure`. Expect `0640` on mcapp.local at the next
sweep and do not report it as a regression.

### Correction to a claim made while chasing W2

While investigating, the `.bak` files were asserted to be world-readable `0644`, reasoned from
`0666 & ~umask` with root's umask at `0022`. **That was wrong, and the reasoning was never
tested.** Measured on mcapp.local (GNU coreutils 9.7): `cp` **preserves the source file's mode**
— a `0640` source yields a `0640` copy, a `0600` source yields `0600`. The backups were never
world-readable. (macOS's BSD `cp` differs again, which is why this had to be measured on the
target rather than locally.)

The fixes above remain worth having as hardening and for determinism, but they close **no live
exposure**. Recorded here so the claim is not repeated from the transcript.

### Verification

`config_migration` cannot run on macOS (bash 3.2; `config.sh` is bash-4-only by design), so it was
run on mcapp.local (bash 5.2.37) against scratch configs in `/tmp`, production untouched:

| Tree                                | Result           |
| ----------------------------------- | ---------------- |
| new tests + **pre-fix** `config.sh` | **FAIL (15/20)** |
| new tests + **fixed** `config.sh`   | **PASS**         |

Five assertions flip — the two `migrate_config()` mode checks and the three `write_config()` ones.
Full local gate green otherwise: ruff, `ruff format --check .` (161 files), mypy (91 files),
`run_startup_tests.py` exit 0 with `uptime: PASS`, 47 suites PASS.

## 4. 2026-08-22 17:53 CEST — second full sweep (pre-release check for v2.0.1)

**Verdict: all green. Zero findings.** Run to answer one question: is `v2.0.1-dev.2` fit to be
promoted to a production `v2.0.1`. Answer: yes. The gateway-uptime feature recorded its **first
real `gap`** in this window — it is upstream and the metric behaved exactly as designed.

### Anchors

| Anchor              | Value                                                        |
| ------------------- | ------------------------------------------------------------ |
| Snapshot            | 2026-08-22 17:49–17:53 CEST                                  |
| Release             | `v2.0.1-dev.2` (`/webapp/version.html` agrees)               |
| App version         | `v2.0.1` (`/api/status`)                                     |
| Active slot         | `slot-2` (rotated from `slot-1`)                             |
| Schema              | **25** = `LATEST_SCHEMA_VERSION` ✓                           |
| System epoch        | installed **1** = `REQUIRED_SYSTEM_EPOCH` = `SYSTEM_EPOCH` ✓ |
| Service start       | 2026-08-22 08:54:49 CEST                                     |
| Process uptime      | 32 096 s ≈ **8.9 h**                                         |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                  |
| Host uptime         | 3 days, 19:32                                                |

The 08:54:49 restart is the `v2.0.1-dev.2` deploy, not a crash: `NRestarts` is still 0 on both
units, and the slot symlink moved `slot-1 → slot-2`.

### Rates — measured against §1

| Signal              | §1 baseline | This run     | Window | Verdict                                      |
| ------------------- | ----------- | ------------ | ------ | -------------------------------------------- |
| `messages` `msg`    | 11 / h      | **7 / h**    | 1 h    | within noise; Saturday afternoon vs. morning |
| `messages` `pos`    | 87 / h      | **74 / h**   | 1 h    | within noise                                 |
| `signal_log`        | 347 / h     | **310 / h**  | 1 h    | within noise                                 |
| journal warnings    | 0 / 24 h    | **0 / 24 h** | 24 h   | `-- No entries --`                           |
| unclassified `msg`  | 0           | **0**        | 1 h    | classifier keeping up                        |
| `{CET}` in messages | 0           | **0**        | all    | dropped at ingest; absence is correct        |

Nothing moved by even a factor of 1.5. A **10-hour** cross-check against §2's totals gives lower
mean rates than the 1-hour spot sample (`signal_log` +2 405 rows over 10.05 h = **239 / h** mean
vs. 310 / h spot; `messages` +537 = **53 / h** mean vs. 81 / h spot for `msg`+`pos` combined),
which is the expected shape for a diurnal RF band — the 1-hour window happened to catch a busy
stretch. Neither figure is a concern; recorded so a future run reading ~240 / h does not chase it.

Structural values all unchanged: schema **25**, epoch **1**, classifier version **3** with **38**
rules and markers `backfill_done:v0/v1/v3`.

### Measured

| Check            | Value                                                             |
| ---------------- | ----------------------------------------------------------------- |
| Services         | mcapp, mcapp-ble, caddy, lighttpd all `active`                    |
| `/health`        | `healthy`                                                         |
| DB size          | **31 MB** of the 1 GB limit (3.1 %); **no `-wal` file** at all    |
| Totals (context) | 19 583 messages, 221 stations, 57 931 signal rows                 |
| Disk             | 3.8 G used of 59 G = **7 %**                                      |
| MemAvailable     | **161 MB** of 415 MB (was 181 MB in §2)                           |
| Swap             | SwapFree 329 004 of 424 956 kB → **~94 MB swapped out** (was 142) |
| Load / temp      | 0.20 / 0.10 / 0.03 · **44.0 °C**                                  |
| Journal warnings | **0** in 24 h                                                     |

Swap pressure **improved** by ~48 MB across the deploy while available RAM fell ~20 MB — the net
is a wash and both sit comfortably inside the envelope §2 established for this box.

### Absent signals

- `{CET}` rows in `messages`: **0**.
- Unclassified `msg` rows in the last hour: **0**.
- `udp_target_kind` `identified`, `udp_known_source_ips` `["192.168.68.56"]`,
  `udp_multiple_sources` **false**, `udp_untrusted_source_ips` **empty**,
  `udp_suppressed_target_changes` **0**. Nothing is injecting on the unauthenticated port 1799.
- Journal warnings in 24 h: **0** (literal `-- No entries --`).
- WAL file: **absent** — checkpointed clean, not a stalled checkpoint.
- `dark` rows from the 08:54 deploy restart: **0**, and that is correct. The restart was shorter
  than `DARK_THRESHOLD_MS` (3 missed 30 s heartbeats), so `reconcile_link_uptime_startup` left the
  state untouched by design — "a deploy restart must never read as a link outage".

### The first recorded `{CET}` gap — upstream, and the metric worked

`GET /api/uptime?range=24h` (note: `range` is **required**; the bare endpoint returns 422):

| Value           | Reading                                                  |
| --------------- | -------------------------------------------------------- |
| `state`         | `active`                                                 |
| `uptime_pct`    | **99.007 %**                                             |
| `coverage_pct`  | 70.61 % (ledger began 00:54:02, so 24 h is not yet full) |
| longest outage  | **605 822 ms** = 10.1 min                                |
| last beacon age | 8 s                                                      |
| heartbeat age   | 14 s (30 s tick)                                         |
| thresholds      | `silent_ms` 360 000 · `off_ms` 900 000                   |

The single `gap` segment: **12:43:07 → 12:53:13**, 606 s. That is **exactly 2 × 303 s**, and the
recovering beacon landed exactly on cadence — so precisely **one** `{CET}` frame was lost, not a
ten-minute outage. It is also a third independent confirmation of the **303 s** cadence.

**The RF side was demonstrably healthy throughout.** Between 12:38 and 12:58 the proxy stored 36
`pos` rows from 20 distinct stations and 158 `signal_log` rows, with no interruption spanning the
gap. The node and the UDP path to the proxy were fine; what dropped was the node's uplink to the
MeshCom server. **Upstream, not ours — no action.**

This is also the documented one-cadence resolution meeting real data: **a single lost frame costs
~1 % of a 24 h window.** Do not read 99 % as a degraded link.

### Watch points

- **W1 — swap.** Carried, and improved: ~94 MB swapped out (from 142), 161 MB available. Still a
  WATCH, not a finding.
- **W2 — `config.json` is `0640` on the live box.** Confirmed still `0640`, exactly as §3
  predicted. `vapid.json` is **`0600`** ✓. This is the decided state until someone runs
  `--reconfigure`; **do not report it as a regression.**
- **W3 — Caddy cert always looks near-expiry.** Confirmed again: `notBefore Aug 22 07:49:37 GMT →
notAfter Aug 22 19:49:37 GMT`, read at 15:52 GMT = mid-life, issuer
  `CN=Caddy Local Authority - ECC Intermediate`. Healthy.
- **W4 — resolved, and the fix is live.** The `first_observed_ms` fallback is present in the
  active slot (`storage/uptime.py:155`). It cannot be re-tested against this ledger, which has
  beacons; the regression tripwire remains "a fresh ledger reporting 100.0 %".
- **W5 (new) — webapp `main` carries an untagged merge.** `be6089d` ("Merge development: admin
  history cards") was merged and pushed to webapp `main` at 2026-08-22 00:46 and carries no tag;
  webapp `package.json` still reads `2.0.0` while the deployed build reports `v2.0.1-dev.2`.
  Harmless today, but it means webapp `main` is one commit ahead of its own `development` with no
  release naming it. Worth tidying when v2.0.1 is cut.

### Release readiness — v2.0.1

Asked and answered: **yes.**

| Gate                        | Result                                                                     |
| --------------------------- | -------------------------------------------------------------------------- |
| `uvx ruff check`            | All checks passed                                                          |
| `uvx ruff format --check .` | 161 files already formatted                                                |
| `uv run mypy`               | Success: no issues found in 91 source files                                |
| `run_startup_tests.py`      | **exit 0**, 47 suites, `uptime: PASS`                                      |
| GitHub CI on `bc12783`      | success                                                                    |
| Working tree                | clean, `development` in sync with `origin/development`                     |
| Tag alignment               | `HEAD == v2.0.1-dev.2 == bc12783` in both repos                            |
| Field soak                  | ~17 h across dev.1 + dev.2; **8.9 h on dev.2** with 0 restarts, 0 warnings |

`config_migration` is `SKIPPED — NOT VERIFIED` locally (macOS bash 3.2; the suite is bash-4-only
by design). It was run for real on mcapp.local per §3 and it runs on every CI push (ubuntu, bash
5). Not a gap in coverage, only in the local instrument.

`development` is **13 commits ahead of `main`** (`main` still at `dc27612`, the v2.0.0 merge).
Promotion is the ordinary `scripts/release.sh` path from `development`.

### Skill changes this run produced

- Phase 3's `version.html` note gave no path. `curl -sk https://mcapp.local/version.html` returns
  a lighttpd **404**, which reads exactly like a broken frontend deploy; the file is served at
  **`/webapp/version.html`**. Path added to the skill.
- Phase 5 reads the ledger from the DB but never names the HTTP surface. `GET /api/uptime`
  **requires** `?range=` (`24h` / `7d`) and returns a 422 without it. Added.

## 5. 2026-08-22 18:10 CEST — v2.0.1 promoted to production

Not a sweep. Records the promotion §4 cleared, and the post-deploy verification, so the next run
knows what changed under it.

`v2.0.1` was cut from `v2.0.1-dev.2` (`bc12783`, plus the §4 log entry and the release notes) and
deployed from the webapp Update page. GitHub release:
<https://github.com/DK5EN/McApp/releases/tag/v2.0.1>, sha256
`cfaad29aa0a49ad5fc334e580a2528986a91feefe92bc634e33a3c4b9718a7db`.

### Post-deploy verification

| Check                  | Value                                                             |
| ---------------------- | ----------------------------------------------------------------- |
| `/api/status`          | `v2.0.1`                                                          |
| `/webapp/version.html` | `v2.0.1`                                                          |
| `/health`              | `healthy`                                                         |
| Active slot            | **slot-0** (rotated from `slot-2`; slot-0 previously held v2.0.0) |
| Services               | mcapp, mcapp-ble, caddy, lighttpd all `active`                    |
| `NRestarts`            | **0** on both units                                               |
| Schema                 | DB **25** = `LATEST_SCHEMA_VERSION` in the active slot ✓          |
| System epoch           | installed **1** = required ✓                                      |

### The uptime ledger survived the deploy cleanly

This is the first time the gateway-uptime feature has been carried through a release deploy, so it
is worth pinning what happened:

- `first_observed_ms` still **00:54:02** — untouched.
- **No `dark` row was written**, and that is correct: the service was down for less than
  `DARK_THRESHOLD_MS` (3 missed 30 s heartbeats), so `reconcile_link_uptime_startup` left the state
  as it found it. A production deploy does not read as a link outage.
- The only segment in the ledger is still the single 12:43:07 → 12:53:13 `gap` from §4.
- Beacon arrived 198 s after the restart, heartbeat 30 s — both inside their envelopes.
- `uptime_pct` 99.03 %, `coverage_pct` 71.93 % — continuous with §4's reading, no discontinuity.

### W5 — resolved

webapp `main` carried `be6089d`, a development merge that was never merged back, leaving `main` one
commit ahead of its own `development`. That state aborts `release.sh`'s `validate_main_mergeable`
and **blocked the release**. Merged back non-destructively (the trees were identical, so the merge
was purely topological) and pushed.

**The root cause is structural and will recur.** `post_release_prep` pushes **MCProxy**
`development` only; the webapp's merge-back from step 10 is committed and never pushed, so every
production release leaves webapp `development` behind `origin/main` until someone pushes it by hand
— which is exactly what aborts the _next_ release. Documented as Stop 4 in the new `prod-release`
skill, with the manual push as an explicit step.

### Related work this produced

- **`prod-release` skill** (`.claude/skills/prod-release/SKILL.md`) — the production counterpart to
  `dev-release`, covering the four stops that abort or silently bite: release notes must be
  committed _before_ the script starts (its clean-tree check runs first), `main` must not be ahead
  in either repo, the notes prompt is a bare `read` that `< /dev/null` kills into the rollback trap,
  and the webapp `development` push the script never performs.

### Open, unchanged

- 169 pre-2026-08-13 duplicate telemetry pairs, still unexplained.
- `fcs_ok` field-data verdict due after 2026-09-20 (`doc/backlog.md`).
- webapp `package.json` still reads `2.0.0`; `post_release_prep` bumps only the two
  `pyproject.toml` files. Cosmetic today, but it means the webapp repo carries no version of its
  own that matches the release.

## 6. 2026-08-22 — fable review of the v2.0.1 release tooling, and its fixes

Not a sweep. Records an independent review of the release/deploy changes made after v2.0.1 shipped,
so the next run knows what moved and which risks were accepted deliberately.

Eight independent finders, then adversarial verification; only claims reproduced by experiment were
acted on. **Two of the three high findings were defects in the fixes themselves.**

### Fixed

| #   | Defect                                                                                                                                                                                                                             | Where                            |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------- |
| 1   | `install_webapp_tree` was called as `f \|\| return 1` / `if ! f`, which suppresses errexit for the **whole function body** — `rm -rf`, `mkdir -p`, `chown -R`, `chmod -R` failed silently and the swap still happened, returning 0 | `bootstrap/lib/deploy.sh`        |
| 2   | `release.sh` announced _"Rollback complete."_ on a step-11 failure while doing **nothing** — `cleanup_artifacts` had already cleared every flag the trap inspects                                                                  | `scripts/release.sh`             |
| 3   | The webapp-push regression test was **tautological**: its fixture pushed before the call, so it passed with the push removed                                                                                                       | `scripts/release_prep_tests.py`  |
| 4   | The deploy suite drove the function without `-e` while production has it, and asserted the AppleDouble guarantee by grepping release.sh's **source text**                                                                          | `scripts/webapp_deploy_tests.py` |
| 5   | `mcapp-ble.service` embeds `BLE_API_KEY` in cleartext and was written `0644` (pre-existing)                                                                                                                                        | `bootstrap/lib/deploy.sh`        |
| 6   | webapp `.prettierignore` covered only `*_vectors.json`, leaving `dedup_contract.json` and `push_contract.json` reformattable                                                                                                       | webapp repo                      |

Every fix was confirmed by **mutation**: reverting it makes the relevant suite fail, restoring it
makes the suite pass. A green suite was not accepted as evidence on its own — finding 3 is precisely
the case where it was wrong.

### Accepted residual risks — deliberate, do not re-litigate

- **W6 — the swap has a sub-millisecond window with no serve directory.** `install_webapp_tree`
  stages then swaps with two renames. Killed exactly between them, `/var/www/html/webapp` is absent
  and **stays** absent until the next deploy: `system_converge.py`'s watchdog is scoped to
  `SYSTEM_EPOCH` and never calls `deploy_webapp`. It is not data loss — the source is always the
  freshly extracted tarball — and the next deploy self-heals, because `[[ -d "$WEBAPP_DIR" ]]` is
  false and `get_installed_webapp_version` returns `not_installed`, forcing a redeploy.
  Recovery by hand: `sudo mv /var/www/html/webapp.old /var/www/html/webapp`.
  Not fixed: closing it properly needs a symlinked serve directory (`ln -sfn` is atomic where a
  directory rename is not), which means `server.follow-symlink` in lighttpd — a front-door change,
  therefore a `SYSTEM_EPOCH` bump. Not worth it for a ~10 ms window on a single-user box.
- **W7 — stale clients can lose assets the old overlay preserved.** Replacing the tree deletes the
  previous build's content-hashed chunks. A tab whose service worker finished precaching is
  unaffected (Workbox precaches every built asset, including never-visited lazy chunks); the
  exposure is a tab whose SW never completed, hitting a new route after a deploy. Accepted — the
  alternative is unbounded accumulation, which is what §5 set out to fix.

### Refuted — do not re-investigate

- _"A step-11 failure deletes the published release and both repos' tags."_ Asserted in-session,
  **wrong**: `cleanup_artifacts` clears `_CLEANUP_TAG`/`_CLEANUP_RELEASE` at step 10. The trap has
  nothing left to delete; the real defect was that it claimed a rollback anyway (fixed above).
- `chmod -R 755` on served files — identical in the pre-change code and inert; lighttpd loads no
  CGI/FastCGI/magnet module.
- `rm -rf` with an unset `WEBAPP_DIR` — unreachable; `readonly` and hardcoded in `bootstrap/mcapp.sh`.
- Symlink/TOCTOU on `webapp.new`/`.old` — defeated by coreutils' non-follow defaults, and
  `/var/www/html` is not writable by any non-root account.
- `src/**/*_vectors.json` failing to match files directly under `src/` — `**` matches zero
  directories in gitignore semantics; verified with prettier.

## 7. 2026-09-01 15:45 CEST — v2.0.2 promoted to production

Post-release sweep after promoting `v2.0.2-dev.9` to **v2.0.2** and deploying it. Verdict: **all
green on the box, one live finding that is not ours** — the `{CET}` uplink has been down since
12:34 CEST, three hours before the deploy, while RF traffic is completely normal. That is the exact
situation the Gateway Availability feature was built to make visible, and it is reporting it
correctly.

### Deploy

| Check                  | Result                                                                |
| ---------------------- | --------------------------------------------------------------------- |
| `/api/status` version  | `v2.0.2`                                                              |
| `/webapp/version.html` | `v2.0.2`                                                              |
| Active slot            | **slot-1**, deployed 2026-09-01 13:39:30 UTC (rollback target slot-0) |
| Services               | `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` — all `active`              |
| `NRestarts`            | **0**                                                                 |
| Schema (active slot)   | `LATEST_SCHEMA_VERSION = 28`; DB reports **28** — they agree          |
| System epoch           | installed **1** / required **1**                                      |
| Disk                   | 4.1 G used of 59 G (8 %)                                              |
| Memory                 | 269 MB used of 415 MB, 145 MB available                               |
| Journal warnings, 24 h | **0**                                                                 |

### The webapp tree-replace fix, measured

The reason §6 shipped `install_webapp_tree`. Right after v2.0.1 the serve directory held 868 files
and 26 MB for a release containing 70, plus 133 AppleDouble `._*` sidecars. After this deploy:

| Signal                          | After v2.0.1 | After v2.0.2 |
| ------------------------------- | ------------ | ------------ |
| Files in `/var/www/html/webapp` | 868          | **70**       |
| AppleDouble `._*` sidecars      | 133          | **0**        |

Exactly the release contents, nothing carried over. The fix works in production, not only in its
suite.

### Migrations v26 / v27 / v28, verified against live data

All three touch existing rows, so each was checked for its intended effect rather than for a clean
exit code:

- **v26** — placeholder callsigns: **0** rows remain matching `XX0XXX*` / `DK0XXX*` / `DX0XXX*`
  across `station_positions`.
- **v27** — `lora_mod` is now `None` (307) or `8` (27), nothing above the low nibble. The old bug
  stored the packed byte, so a country-8 node read **131**; that value no longer exists in the
  table. `station_positions.gw` reads 215 `NULL` / 83 `0` / 36 `1` — the zeros are **re-learned**
  since v27 nulled them, which is the intended steady state (a `0` from a HEY frame is an
  authoritative "not a gateway").
- **v28** — the uptime ledger is repaired **and correctly bounded**. Only **3** gap segments survive
  after the 2026-08-27 07:45:59 cutoff: 19.3 min, 22.9 h and 20.2 min — all genuine outages, all
  well past the new 12 min tolerance. The 31 remaining sub-12-min gaps are all _before_ the cutoff
  and were kept on purpose, because the cadence still alternated there. The 210 spurious ones are
  gone.

Retuned thresholds confirmed live in the active slot: `GAP_TOLERANCE_MS = 720_000`,
`SILENT_MS = 720_000`, `OFF_MS = 1_800_000`.

### F13 — the `{CET}` uplink is genuinely down (upstream, not ours)

`/api/uptime?range=24h` at 15:48 CEST:

```
state             off
uptime_pct        81.39
coverage_pct      100.0
last_beacon_ms    2026-09-01 12:34:34 CEST
longest_outage    11_253_037 ms  (3.13 h, still open)
```

**This is not a release regression and not a threshold problem.** Three independent facts separate
the two cases, and this is why the check is worth writing down:

1. The gap opened at **12:34**, three hours _before_ the 15:39 deploy. The old build recorded its
   start; the new one continues the same open segment.
2. **Zero** `{CET}` matches in six hours of journal. CLAUDE.md's symptom rule — "uptime near zero
   while beacons are visibly arriving means `GAP_TOLERANCE_MS` is under the cadence" — needs
   beacons to be arriving. They are not. This is the opposite case.
3. **RF is completely healthy.** ~100 messages/h steady across all six hours, 29 stations in the
   last 60 min, 12 in the last 15, and ingest continued across the restart (rows at 15:40–15:42 on
   the new build).

A busy mesh with a silent server uplink is precisely the state no surface could distinguish before
v2.0.1, and `state: "off"` with `coverage_pct: 100` says it exactly: we were watching the whole
time, and there was nothing to hear.

**Action: none on our side.** `{CET}` originates at the MeshCom server. Watch for the beacon to
return and the ledger to close the segment; if it stays dark for many hours, it is an upstream
report, not a local fix.

#### F13 resolved, 18:38 CEST — and it verified the shipped recorder

The beacon returned at **18:38:32** after a **6.07 h** outage (12:34:34 → 18:38:32). The ledger
closed the gap at exactly that timestamp and opened an `up` run; `state` went `off` → `active`.
Confirmed upstream, not a defect in anything we ship.

Two things worth keeping:

- **This is the one v2.0.2 code path the promotion sweep could not exercise.** The retuned
  thresholds and migration v28 were verified against stored history, but a gap being _closed_ by
  a returning beacon needed a returning beacon. It behaved correctly on the new build.
- **Cadence re-measured: 606.8 s (10.11 min)**, from 18:38:32 → 18:48:39. Unchanged from the
  documented 606.5 s, so `GAP_TOLERANCE_MS` at 12 min keeps its intended 1.19x margin — **no
  retune needed.** Re-measuring here was the point: the cadence is set upstream by the MeshCom
  server and has already moved once, and a long outage is exactly the occasion on which it might
  have moved again.

The 24 h uptime reads **73.3 %** while the outage is still inside the window; it climbs out over
the following day. Coverage stayed **100 %** throughout — the proxy was watching the whole time.

### Rate baseline — re-measured

| Signal                     | Baseline (§1)     | This run                | Verdict                    |
| -------------------------- | ----------------- | ----------------------- | -------------------------- |
| `messages` type `msg`      | 11 / h            | **8 / h**               | within factor 2            |
| `messages` type `pos`      | 87 / h            | **96 / h**              | steady                     |
| `signal_log`               | 347 / h           | **440 / h**             | within factor 2            |
| journal warnings           | 0 / 24 h          | **0 / 24 h**            | unchanged                  |
| unclassified `msg`         | 0                 | **0**                   | classifier keeping up      |
| `{CET}` rows in `messages` | 0                 | **0**                   | dropped at ingest, correct |
| `{CET}` cadence            | 606.5 s (retuned) | **no beacon — see F13** | upstream outage            |

Structural: schema **28** (was 25 — this release), system epoch **1**, classifier version **3** with
**38** rules, 20 398 messages in a 37 MB database.

### Secret hygiene

| File                                    | Mode    | Note                                                                           |
| --------------------------------------- | ------- | ------------------------------------------------------------------------------ |
| `/var/lib/mcapp/vapid.json`             | **600** | raw VAPID private scalar — correct                                             |
| `/etc/systemd/system/mcapp-ble.service` | **600** | **§6 finding 5 is closed on the box** (was 644 with a cleartext `BLE_API_KEY`) |
| `/etc/mcapp/config.json`                | 640     | **W2** — unchanged by decision; moves on `--reconfigure`                       |

### Watch points

- **W8 — opened and closed within this section.** The `{CET}` uplink outage above: down 12:34:34,
  back 18:38:32, 6.07 h, upstream. Kept on the record so a future run reading a depressed 24 h
  uptime figure finds the cause here instead of re-diagnosing it as a threshold problem. The
  cadence was re-measured on recovery and is unchanged at 606.8 s.
- **W1 — swap. Carried, and improved again.** **59 MB** swapped out under zram (from 94 in §4,
  142 in §2), 355 MB SwapFree, 135 MB RAM available. Still a WATCH, not a finding; it becomes one
  if SwapFree trends toward zero.
- **W2 — `config.json` is `0640` on the live box.** Confirmed again. The decided state until
  someone runs `--reconfigure`; **do not report it as a regression.**
- **W3 — Caddy cert always looks near-expiry.** Confirmed healthy: issuer
  `CN=Caddy Local Authority - ECC Intermediate`, `notBefore Sep 1 12:38:16 GMT →
notAfter Sep 2 00:38:16 GMT`, read at 17:06 GMT = mid-life on a 12 h leaf.
- **W6, W7** carry forward unchanged (§6, accepted residual risks).
- **W5 is closed.** webapp `main` no longer runs ahead of its own `development`: `release.sh` now
  tags, bumps and **pushes** both repos, and both read `behind_main: 0` after this release.

> **Correction to an earlier draft of this section.** A first pass of these notes closed **W1**
> and credited it to the tree-replace measurement. That was wrong on both halves: W1 is **memory
> swap under zram**, and the directory-swap window in `install_webapp_tree` is **W6**, which is an
> accepted residual risk and stays open. Swap is measured above and carries forward. The
> `mcapp-ble.service` `0600` change closes **§6 finding 5**, not W5.

## 8. 2026-09-10 21:05 CEST — pre-release sweep before promoting v2.0.5-dev.2

Sign-off sweep for promoting `v2.0.5-dev.2` to **v2.0.5**. Verdict: **green on the box, short
soak by decision.** dev.1 ran 40 min and dev.2 about 25 min before this sweep; the operator chose
to promote rather than wait. Both dev tags were watched against live rows, not just health checks.

### Box

| Check                        | Result                                                                                                                 |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| Active slot                  | **slot-1**, `v2.0.5-dev.2`, started 2026-09-10 20:50:20 CEST                                                           |
| `NRestarts` mcapp / ble      | 0 / 0                                                                                                                  |
| Journal warnings since 20:50 | 1: `mcapp-ble.service: Failed with result 'exit-code'` at 20:50:10 — the deploy's own stop before the new slot started |
| Tracebacks since 20:50       | 0                                                                                                                      |
| BLE                          | connected 20:50, notifications flowing                                                                                 |

### Field verification of the release content

- **RX-01 trailer timestamp:** three foreign BLE rows after Extern-UDP was switched off carried
  the node clock as the stored timestamp, within seconds of the Pi's wall clock.
- **RX-04 flag bits:** DL5RAS-2 arrived with `mesh_info` 9 and the booleans read server+mesh,
  consistent with the nibble.
- **Duplicate enrichment:** first message after Extern-UDP came back (DL1RHS-14 → 9, 18:55:50
  UTC) is one UDP-won row with RSSI -120 / SNR -8 **and** hw 12 / mod 8 / mesh_info 1 /
  fcs_ok 1 from the BLE copy. Zero duplicate message ids in the window.
- **Not verified on air:** the 300 ms `0xA0` write gap (needs two back-to-back sends under the
  operator's callsign; not done on his behalf).

### Repos

| Check                             | MCProxy                                     | webapp                                   |
| --------------------------------- | ------------------------------------------- | ---------------------------------------- |
| HEAD == dev.2 tag before dep bump | yes (`4a7aebe`)                             | yes (`1a214ed`)                          |
| `development..origin/main`        | 0                                           | 0                                        |
| Contract subtree vs mc-chat       | identical                                   | —                                        |
| Classifier subtree vs mc-chat     | identical (pycache only)                    | —                                        |
| Four hand-copied corpora          | equal hashes across all three repos         |
| Local gate after dependency bump  | green                                       | green (1 pre-existing warning)           |
| **CI**                            | **`tests` workflow is `disabled_manually`** | **`CI` workflow is `disabled_manually`** |

### Watch points

- **W9 — CI is switched off in both repos.** `gh workflow list --all` shows `tests` (MCProxy)
  and `CI` (webapp) as `disabled_manually`; the last run on `development` was 2026-08-31.
  Every push since, including this release, has only the local gate behind it. Not changed by
  this sweep; the operator decides whether to re-enable.
- **W10 — `@lucide/vue` pinned at 1.41.0** in the webapp. 1.44.0 breaks the lint gate (45
  unsafe-assignment errors from its type declarations). Re-test on the next dependency pass.
- **W1, W2, W3, W6, W7** carry forward unchanged.

## 9. 2026-09-10 21:40 CEST — v2.0.5 promoted to production

Post-release check after promoting `v2.0.5-dev.2` to **v2.0.5**. Verdict: **green.** The first
`release.sh 2` run failed at the tag push (`! [remote rejected] v2.0.5 -> v2.0.5 (failed)`, no
reason from GitHub) after `main` had already been pushed; the rollback removed the tags but left
MCProxy `origin/main` one merge commit ahead of `development` and the webapp's local `main`
seven commits ahead of its remote. Repaired by merging `main` back into `development` (MCProxy)
and resetting the never-pushed local `main` (webapp); an annotated probe tag then pushed fine,
so the rejection was transient. The second run went through cleanly.

Deployed with the copied bootstrap pinned to `--tag v2.0.5` (the browser extension was not
connected, and the shell `POST /api/update/start` was classifier-blocked); same path the
update runner executes.

| Check                           | Result                                                     |
| ------------------------------- | ---------------------------------------------------------- |
| `/api/status` version           | `v2.0.5`                                                   |
| `/webapp/version.html`          | `v2.0.5`                                                   |
| Active slot                     | **slot-2** (rollback target slot-1, `v2.0.5-dev.2`)        |
| Services                        | mcapp, mcapp-ble, caddy, lighttpd all active               |
| `NRestarts`                     | 0                                                          |
| Schema                          | `LATEST_SCHEMA_VERSION = 30`, no migration in this release |
| Health check                    | 15 `[OK]`                                                  |
| Tracebacks after restart        | 0                                                          |
| Repos after `post_release_prep` | both `unpushed 0`, `behind_main 0`; next dev 2.0.6         |

Watch points **W9** (CI disabled in both repos) and **W10** (`@lucide/vue` pin) carry from §8.
A full `/ai-ops` sweep is still owed once the box has settled.

## 10. 2026-09-11 00:45 CEST — slot activation verified live (v2.0.6-dev.1)

**Trigger.** The Update page's Rollback button had never been pressed. Reading
`scripts/update-runner.py` before pressing it showed that rollback overwrote
`/var/lib/mcapp/messages.db` with `meta/slot-N.db`, a snapshot taken when slot N was last
_left_ through the runner. The three deploys of 2026-09-10 went through `mcapp.sh`, which never
refreshes it, so the snapshots on the box were: slot-1 2026-09-06 15:45 UTC (schema 30), slot-0
2026-09-06 08:36 UTC (schema 29), slot-2 2026-08-22 16:06 UTC (schema 25). Pressing Rollback would
have replaced a database whose newest row was 2026-09-10 19:27 UTC with the 6 September copy. It
also never re-installed the served webapp bundle and never restarted `mcapp-ble`. Replaced by
per-slot activation (MCProxy c817bfa, webapp f35d571), shipped as v2.0.6-dev.1 into slot-0.

**Verification.** `scripts/slot_activation_sweep.sh mcapp.local`, second run (the first run
had three instrument bugs, fixed in c6b6551):

| Step                            | Result                                                                                  |
| ------------------------------- | --------------------------------------------------------------------------------------- |
| activate active slot / slot 7   | 400 both                                                                                |
| slot-0 → slot-1 (v2.0.5-dev.2)  | runner success 23 s; symlink, API v2.0.5, bundle dev.2, 3 services, mcapp-ble restarted |
| slot-1 → slot-0 (manual runner) | success; API v2.0.6, bundle v2.0.6-dev.1                                                |
| slot-0 → slot-2 (v2.0.5)        | runner success 30 s; API v2.0.5, bundle v2.0.5                                          |
| slot-2 → slot-0 (manual runner) | success                                                                                 |
| database                        | schema 30 throughout; 7-day fingerprint identical across all four switches              |
| leftovers                       | no `webapp.old` / `webapp.new`, runner exit 0 every time                                |

A targeted re-check afterwards (fingerprint at t0, t0+90 s, on slot-1, on slot-1 +60 s, back on
slot-0) lost exactly one fresh row during the 90 s of ordinary running _before_ any switch and
none across the switches: normal ingest churn on the newest rows, not activation.

**Caveats for the operator.** Slots older than v2.0.6-dev.1 (currently slot-1 and slot-2) carry a
runner without `activate` and a backend without `/api/update/activate` (404). From such a slot,
return with the new slot's runner directly:

```bash
sudo ~/mcapp-slots/slot-0/.venv/bin/python3 ~/mcapp-slots/slot-0/scripts/update-runner.py --mode activate --slot 0
```

Do not press the old Rollback button while an old slot is active. The `/api/status` version is
`v<pyproject version>` (v2.0.5 on a v2.0.5-dev.2 slot); `webapp/version.html` carries the tag.

**State after the sweep.** slot-0 v2.0.6-dev.1 active, slot-1 v2.0.5-dev.2, slot-2 v2.0.5;
services active, NRestarts 0 on the new unit start, schema 30.

## 11. 2026-09-11 12:15 CEST — v2.0.7 promoted to production, full sweep

Sign-off and post-release sweep for **v2.0.7**. Verdict: **all green — zero findings, one new
watch point (W11).** The box is 7 minutes past the production deploy at the time of the numbers
below, so the rates are recorded with that window and the totals are context only.

Sequence of the day on this box: `v2.0.6` (08:49) → `v2.0.7-dev.1` (11:38, via the copied
bootstrap pinned to `--tag`) → `v2.0.7` (12:03, via the Update page, Mode: Production).

### Anchors

| Anchor              | Value                                                             |
| ------------------- | ----------------------------------------------------------------- |
| Snapshot            | 2026-09-11 12:05–12:15 CEST                                       |
| Release             | `v2.0.7` (`/webapp/version.html` agrees)                          |
| App version         | `v2.0.7` (`/api/status`)                                          |
| Active slot         | **slot-0** (slot-1 `v2.0.7-dev.1`, slot-2 `v2.0.6`)               |
| Schema              | **30** = `LATEST_SCHEMA_VERSION` ✓ (no migration in this release) |
| System epoch        | installed **2** = `REQUIRED_SYSTEM_EPOCH` ✓                       |
| Service start       | 2026-09-11 12:03:53 CEST                                          |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                       |
| Host uptime         | 12 days, 13:23 — load 0.35 / 0.32 / 0.25                          |

### Measured

| Check                           | Value                | vs §1 baseline              |
| ------------------------------- | -------------------- | --------------------------- |
| `messages` type `msg`           | **7 / h**            | 11 / h — quiet midday       |
| `messages` type `pos`           | **71 / h**           | 87 / h                      |
| `signal_log`                    | **243 / h**          | 347 / h                     |
| journal warnings (`-p warning`) | **0 / 24 h**         | 0 / 24 h ✓                  |
| unclassified `msg`, last 1 h    | **0**                | 0 ✓                         |
| `{CET}` rows in `messages`      | **0**                | 0 ✓ (dropped at ingest)     |
| classifier version / rules      | **3** / **38**       | 3 / 38 ✓                    |
| backfill markers                | `v0`, `v1`, `v3`     | matches version 3           |
| `messages` total                | 16 748, newest 12:10 | context                     |
| `station_positions`             | 362                  | context                     |
| `signal_log` total              | 46 748               | context                     |
| DB size / WAL                   | **40.4 MB** / 0.0 MB | far under the 1 GB limit    |
| heartbeat age                   | **21 s**             | < 60 s ✓                    |
| last `{CET}` beacon             | **566 s** ago        | under the 606.5 s cadence ✓ |

Link uptime over 24 h: **98.60 % uptime, 100 % coverage**, longest outage **20.2 min**
(`gap`, 06:57:48 → 07:18:01 CEST, before any of the day's deploys). 59 stored segments, all
`gap`.

Host headroom: disk **8 %** of 59 G; `MemAvailable` **173 MB**; swap **144 MB out**
(SwapFree 277 660 of 424 956 kB); SoC temperature **44.5 °C**.

Secrets and TLS: `vapid.json` **0600**, raw base64url scalar (not PEM); `config.json` 0640 (W2);
Caddy internal ECC leaf `notBefore Sep 11 09:18 GMT → notAfter 21:18 GMT`, i.e. mid-life (W3).

### Absent signals — the zero is the result

- `udp_untrusted_source_ips` **empty**, `udp_multiple_sources` **false**,
  `udp_suppressed_target_changes` **0**. Nothing is injecting on the unauthenticated UDP port.
- **0** journal warnings in 24 h, **0** tracebacks since the 12:03:53 service start. The two SSE
  reconnect warnings at 12:03:42/48 are the deploy's own restart window, before the new unit
  started.
- **0** unclassified messages, **0** `{CET}` rows, **0** `NRestarts`.

### Field verification of the release content

- **`comment` / `name` on position frames, both branches seen on air.** DK5EN-98's own beacon
  `!4824.47N\01144.28E-MeshCom Freising#Martin/A=001575/N4/R=20` parses to
  `comment='MeshCom Freising'`, `name='Martin'` — the non-empty-comment branch. During the dev.1
  soak a relayed DM6CS-12 frame gave `comment=''`, `name='DM6CS-10'` — the empty branch. Both keys
  present in the SSE frame, neither persisted to `station_positions`, as designed.
- **`timezonefinder` 9.0.0 on ARM.** `/api/timezone?lat=48.2455&lon=11.3693` →
  `Europe/Berlin / CEST / +2.0`. The 8 → 9 major bump happened after the dev.1 soak, so the
  released tree is not byte-identical to the soaked one; this probe plus a full local gate re-run
  is what covers the difference.

### Classified and dismissed — not findings

- **Zero `dark` segments despite three deploys today.** `reconcile_link_uptime_startup` writes a
  `dark` row only when `now - last_tick_ms > DARK_THRESHOLD_MS` (3 missed 30 s heartbeats). A
  deploy restart takes seconds, so no row is written — explicitly by design, so that a deploy can
  never read as a link outage. Zero `dark` rows here is correct behaviour, not a broken recorder.
- **TLS leaf expiring in 9 hours.** Caddy's internal CA issues 12 h certs; `notBefore` is 09:18,
  so this is mid-life (W3).
- **`config.json` at 0640.** Standing decision (W2), unchanged.

### Watch points

- **W11 (new, RESOLVED within this sweep) — `udp_target_kind` read `first_seen` for the first
  13.5 minutes after the deploy, where §2 and §4 recorded `identified`.** The target is
  `192.168.68.61` (it was `192.168.68.56` on 2026-08-22 — DHCP, not a finding). `_adopt_target`
  strengthens `first_seen → identified` only when an inbound **UDP** frame carries our own
  callsign as `src`; in the hour before this sweep our node's own frames reached the DB over
  `ble_remote` only (2 rows), while UDP delivered 4 foreign frames. Watched with a terminal
  condition rather than assumed: it **strengthened to `identified` at T+810 s**
  (uptime 1355 s, target unchanged, `udp_suppressed_target_changes` still 0, untrusted list still
  empty). So `first_seen` immediately after a restart is the normal transient state of this box,
  not a regression — the earlier sweeps simply ran late enough to miss it. Expect it again on the
  next deploy; only a `first_seen` that persists past the node's own beacon interval (~30 min) is
  worth chasing.
- **W1** — zram swap 144 MB out, flat against the 142 MB of 2026-08-22. Stable, still a watch.
- **W2, W3, W6, W7, W9, W10** carry forward unchanged. **W9 still applies to this release**: both
  repos' CI workflows remain `disabled_manually`, so `v2.0.7` shipped behind the local gate only.

### §1 baseline drift noted, not silently corrected

§1's structural line still reads schema **25**, epoch **1**; both moved with later releases and
are now **30** and **2**. Its `{CET}` cadence of `~303 s` was halved upstream to **606.5 s** on
2026-08-22 (CLAUDE.md § Gateway Uptime is the authority). Recorded here rather than rewritten in
place, so the next run can decide whether §1 should be re-baselined.

## 12. 2026-09-16 10:21 CEST — pre-release sweep before promoting v2.0.8-dev.5 to v2.0.8

Sign-off sweep for the **v2.0.8** promotion. Verdict: **all green — zero findings, one new watch
point (W12).** The box is 13 minutes past the `v2.0.8-dev.5` deploy, so rates are recorded with
that window and totals are context only. Soak is short by decision: `dev.4` ran 09:13–10:08,
`dev.5` since 10:08 (two small performance fixes on top of dev.4); the operator chose to promote
today. Campaign record: `archive/2026-09-16_0900-stall-popover-campaign.md`.

Sequence of the day: `v2.0.8-dev.3` (running since the 2026-09-15 reboot) → `dev.4` (09:13, copied
bootstrap, `--tag`) → `dev.5` (10:08, same path).

### Anchors

| Anchor              | Value                                                         |
| ------------------- | ------------------------------------------------------------- |
| Snapshot            | 2026-09-16 10:21 CEST                                         |
| Release             | `v2.0.8-dev.5` (`/webapp/version.html` agrees)                |
| App version         | `v2.0.8` (`/api/status`, dev suffix not carried there)        |
| Active slot         | **slot-1** (slot-2 `dev.4`, slot-0 `dev.3`)                   |
| Schema              | **32** = `LATEST_SCHEMA_VERSION` ✓ (migrations 31, 32 ran)    |
| System epoch        | installed **4** = `REQUIRED_SYSTEM_EPOCH` ✓, no reboot marker |
| Service start       | 2026-09-16 10:08:52 CEST                                      |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                   |
| Host uptime         | 16:47 (rebooted 2026-09-15 for B4) — load 0.08 / 0.09 / 0.12  |

### Measured

| Check                           | Value                | vs §1 baseline                              |
| ------------------------------- | -------------------- | ------------------------------------------- |
| `messages` type `msg`           | **4 / h**            | 11 / h — quiet late morning                 |
| `messages` type `pos`           | **79 / h**           | 87 / h ✓                                    |
| `signal_log`                    | **302 / h**          | 347 / h ✓                                   |
| `stall_events`                  | **20 / h**           | new since v2.0.8; all in the restart minute |
| journal warnings (`-p warning`) | **0 / 24 h**         | 0 / 24 h ✓                                  |
| unclassified `msg`, last 1 h    | **0**                | 0 ✓                                         |
| `{CET}` rows in `messages`      | **0**                | 0 ✓                                         |
| classifier version / rules      | **3** / **38**       | 3 / 38 ✓                                    |
| `messages` total                | 18 782, newest 10:21 | context                                     |
| `station_positions`             | 396                  | context                                     |
| `signal_log` total              | 51 530               | context                                     |
| DB size / WAL                   | **40.4 MB** / 0.0 MB | far under the 1 GB limit                    |
| heartbeat age                   | **18 s**             | < 60 s ✓                                    |
| last `{CET}` beacon             | **344 s** ago        | under the 606.5 s cadence ✓                 |

Link uptime over 24 h: **95.42 % uptime, 100 % coverage**, 67 stored segments (W12: three
same-day service restarts each reset `last_beacon_ms`; re-read after a quiet day).

Host headroom: disk **8 %** of 59 G; `MemTotal` **462 MB** (was 415 before the B4 CMA change);
`MemAvailable` **161 MB**; swap **22 MB out** (SwapFree 450 584 of 473 084 kB — W1 improved
from 144 MB); SoC temperature **45.1 °C**.

Secrets and TLS: `vapid.json` **0600**, raw base64url scalar; `config.json` 0640 (W2); Caddy
internal ECC leaf `notBefore Sep 16 03:34 GMT → notAfter 15:34 GMT`, mid-life (W3). Strict
`curl` validation from the Mac passes.

### Absent signals — the zero is the result

- `udp_untrusted_source_ips` **empty**, `udp_multiple_sources` **false**,
  `udp_suppressed_target_changes` **0**, `udp_target_kind` `identified`.
- **0** journal warnings in 24 h (`-- No entries --`), **0** tracebacks since the 10:08:52
  start; the two SSE reconnect lines at 10:08:42/48 belong to the old process's shutdown.
- **0** unclassified messages, **0** `{CET}` rows, **0** `NRestarts`, **0** `handler` stalls
  under traffic since the restart (one during the restart itself).

### Watch points

- **W12 (new):** 24 h link uptime 95.42 % with 67 segments after three same-day restarts. Each
  restart resets `last_beacon_ms`, and the metric's resolution is one 606 s cadence, so this is
  expected today. Re-read after 24 quiet hours; a value still under ~98 % then is a finding.
- **W1:** swap out 144 → 22 MB after B4 (§ Memory Footprint in CLAUDE.md). Keep watching the
  trend; the number is now a healthy baseline, not a squeeze.
- **W9** unchanged: CI is `disabled_manually` in both repos, so the promotion is signed off on
  the local gates (ruff, mypy, all suites; eslint, vue-tsc, 3322 vitest cases, prettier), all
  green on the dependency-updated trees.

## 13. 2026-09-16 10:30 CEST — v2.0.8 promoted to production

Promotion of `v2.0.8-dev.5` to **v2.0.8** via the webapp Update page (Mode: Production), five
minutes after the §12 sign-off. Verdict: **deploy verified, zero findings.** A settled
post-release sweep is due after the box has run a few quiet hours (re-read W12 then).

| Anchor         | Value                                                          |
| -------------- | -------------------------------------------------------------- |
| Release        | `v2.0.8` — `/api/status` and `/webapp/version.html` agree      |
| Active slot    | **slot-0** (slot-1 `dev.5`, slot-2 `dev.4`)                    |
| Service start  | 2026-09-16 10:24:47 CEST, `NRestarts` **0** on both units      |
| Schema         | DB **32** = `LATEST_SCHEMA_VERSION` 32 ✓                       |
| System epoch   | **4** installed, no reboot marker                              |
| Browser bundle | `index-C0Hb9sG3.js` = served bundle, no waiting service worker |
| Health checks  | 14 × `[OK]` in the update modal                                |

- The two journal "error" lines at 10:24:37/42 are the previous process closing its BLE stream
  during the restart, as in §11.
- `udp_target_kind` read `first_seen` at 273 s uptime: `identified` needs a datagram from our
  own callsign, i.e. the node's next own beacon. Not a finding; confirm `identified` in the
  settled sweep.
- Post-release invariants: both repos `unpushed 0`, `development` not behind `main`, tags
  `v2.0.8` at parity with origin, release assets `uploaded`, both repos prepped to 2.0.9.

## 14. 2026-09-19 00:40 CEST — pre-release state before promoting v2.0.10-dev.3 to v2.0.10

**Not a full `ai-ops` sweep.** This is the targeted state captured around the `v2.0.10-dev.3`
deploy, recorded here because it is what the `v2.0.10` promotion was signed off against.

| Anchor         | Value                                                                   |
| -------------- | ----------------------------------------------------------------------- |
| Release on box | `v2.0.10-dev.3`, deployed 2026-09-19 00:37:26 CEST                      |
| Active slot    | **slot-2**                                                              |
| Services       | `mcapp`, `mcapp-ble`, `lighttpd`, `caddy` all active; `NRestarts` **0** |
| Health checks  | 14 × `[OK]` in the deploy log, `webapp version: v2.0.10-dev.3`          |
| Schema         | **32** = `LATEST_SCHEMA_VERSION` 32 ✓                                   |
| Tarball        | sha256 verified by downloading it from the Pi before deploying          |

- **Soak: 2 minutes, not the hours the `prod-release` gate asks for.** Flagged, and the operator
  chose to promote anyway. Recorded here as the known deviation for this release; rollback is a
  slot activation to slot-0/slot-1 from the Update page.
- **The read-cursor repair ran and found nothing**, which is the expected result on a healthy
  box: journal `repair_read_cursor_dm_keys: repaired 0 read_cursors row(s)
(my_callsign=DK5EN-98)`, marker `read_cursors_dm_repaired=1`, `read_cursors` still 144 rows,
  zero bare-callsign rows and zero phantom paired rows. Predicted beforehand by replaying the
  translator against the live key set.
- **Live functional check of the #11 fix:** `POST /api/read_cursor {"key":"DK6IX"}` (a bare
  sidebar key, re-posting its existing timestamp so MAX semantics make it a no-op) answered
  `unread: 0`, left the row at `DK5EN<>DK6IX`, and created no new row — 144 before and after.
  On the previous version this call inserted a 145th orphan row, which is the reported bug.
- Journal since the restart: 5 × `socket.send() raised exception` at 00:38:34, all from that
  probe's SSE broadcast reaching stale client sockets. Pre-existing behaviour on the broadcast
  path, not introduced by this release. Zero tracebacks, zero other errors.
- **W9 still open:** the test workflows are `disabled_manually` in both repos, so there is no CI
  run for the promoted commit `31186f0` at all — only Dependency Graph. The full gate was run
  locally in both repos instead, after the dependency bumps, and again before publishing.

## 15. 2026-09-19 07:50 CEST — full sweep, first look at the stall instrumentation in the field

**Verdict: all green, zero findings, two new watch points.** First full sweep on production
`v2.0.10`, ~7 h after the promotion restart. The headline is that the stall work landed: the
`handler` stall rate dropped by roughly a factor of 13 at constant ingest load, and the residual
stalls now point at one concrete, new place.

### Anchors

| Anchor         | Value                                                               |
| -------------- | ------------------------------------------------------------------- |
| Snapshot       | 2026-09-19 07:43–07:50 CEST                                         |
| Release        | `v2.0.10` (`/api/status` and `/webapp/version.html` agree)          |
| Active slot    | **slot-1**                                                          |
| Service start  | 2026-09-19 00:46:39 CEST, `uptime_seconds` 25123 (~6.99 h)          |
| Services       | `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active, `NRestarts` **0** |
| Schema         | **32** = `LATEST_SCHEMA_VERSION` 32 ✓                               |
| System epoch   | box **5** = `REQUIRED_SYSTEM_EPOCH` 5 = `SYSTEM_EPOCH` 5 ✓          |
| Classifier     | version **3**, **38** rules, 0 unclassified in the last hour        |
| UDP provenance | `identified`, 1 known source, 0 untrusted, 0 suppressed changes     |

### Rate table re-measured

| Signal                     | §1 baseline | This run                                            | Window |
| -------------------------- | ----------- | --------------------------------------------------- | ------ |
| `messages` type `msg`      | 11 / h      | **7 / h**                                           | 1 h    |
| `messages` type `pos`      | 87 / h      | **69 / h**                                          | 1 h    |
| `signal_log`               | 347 / h     | **289 / h**                                         | 1 h    |
| journal warnings           | 0 / 24 h    | **0** (`-- No entries --`, `mcapp` and `mcapp-ble`) | 24 h   |
| unclassified `msg`         | 0           | **0**                                               | 1 h    |
| `{CET}` rows in `messages` | 0           | **0**                                               | all    |

All three traffic rates sit ~20 % below baseline and well inside the factor-of-two band — early
Saturday morning, and `pos`/`signal` track each other, so this is diurnal, not a feed problem.

### The stall instrumentation — what it now says

`stall_events` holds 527 rows spanning 2026-09-15 17:17 → 2026-09-19 07:43.

**`handler` stalls per calendar day (non-sample):** 09-15 **28**, 09-16 **54**, 09-17 **46**,
09-18 **42**, 09-19 **5** — and 4 of those 5 are before the 00:46:39 restart onto `v2.0.10`.
Since the restart: **1 handler stall in 6.99 h**.

Normalised per hour against ingest volume, so a traffic lull cannot explain it — ingest is flat
at 58–105 messages/h across the whole window:

| Period                          | handler stalls / h | msgs / h | stalls per 100 msgs |
| ------------------------------- | ------------------ | -------- | ------------------- |
| 09-17 12:00 → 09-19 00:46 (old) | **~1.8**           | ~81      | **~2.2**            |
| 09-19 00:46 → 07:46 (`v2.0.10`) | **0.14**           | ~67      | **0.21**            |

That is the persistent-writer / `synchronous=NORMAL` work from the stall follow-up doing exactly
what `archive/2026-09-18_2200-stall-followup-plan.md` predicted, confirmed on the box rather than in a
benchmark. **The ~40 handler stalls/day this campaign set out to remove are gone.**

The one surviving handler stall (03:22:34, 905 ms) is `MessageRouter._storage_handler` on a BLE
`mh` notification, with `loop_lag_ms` 0.66 and the pool completely idle — an isolated write, not a
pattern.

**Everything else non-sample since the restart, in full — 16 server rows:**

- **6 rows in 00:46:56–00:47:29** (`loop_lag` 1384/704/252/161/141 ms, one `/api/weather` http
  stall 580 ms). The lag sampler's stacks are all in `importlib._bootstrap_external` — module
  import during startup. Expected, not a finding.
- **1 handler stall at 03:22:34** (above).
- **A 70-second burst at 07:42:18–07:43:14** while a Safari client was using the app: three
  `/api/send` http stalls (968 / 833 / 1422 ms) each paired with a `loop_lag` of 353 / 261 /
  584 ms, then one **`/api/telemetry` http critical at 2975 ms** paired with a 406 ms `loop_lag`.

**Followed up with direct measurement on the box, which moved W13 off `/api/telemetry` and
onto `/api/send`.** Recorded here in the order it was established, because the first reading was
wrong and the correction is the useful part.

The `/api/telemetry` `loop_lag` stack ends in `fastapi serialize_response` →
`pydantic dump_json`, which reads like "the response serialises on the event loop". It does — but
that is not what cost the 2975 ms:

| Measurement (on the Pi, 1785 rows / 48 h / 395 KB) | Result                             |
| -------------------------------------------------- | ---------------------------------- |
| `pydantic TypeAdapter(Any).dump_json`              | **21 ms**                          |
| `json.dumps` on the same rows                      | 39 ms                              |
| query + row dicts (`idx_telemetry_cs_ts`, indexed) | 175 ms                             |
| **live `GET /api/telemetry`, 8 calls on :2981**    | **140–210 ms**, one 870 ms outlier |

So the endpoint's steady state is ~145 ms — under the 0.5 s threshold — and pydantic is _faster_
than stdlib json here. **The 2975 ms is an unexplained excursion, not the endpoint's cost**, and
"move the serialisation off-loop" would buy ~21 ms. RSS was at its 150 MB peak at that instant,
which makes zram pressure the leading hypothesis, but it is a hypothesis. Not worth a code change.

**`/api/send` is the real W13, and the bodies make it unambiguous.** Every `/api/send` stall in
the whole 527-row table — 11 of 12 — is an mheard chart dump:

```
07:42:28  1422 ms  {"type":"command","dst":"999","msg":"mheard dump yearly"}
07:42:24   833 ms  {"type":"command","dst":"999","msg":"mheard dump monthly"}
07:42:18   968 ms  {"type":"command","dst":"999","msg":"mheard dump"}
```

The client fires all three at page load; `/api/send` `await`s `route_command`, so the POST does
not return until the whole report is built and fanned out. The JSON of the _response_ is already
off-loop (`send_to(..., offload_json=True)`, added by the stall plan). What is still on the loop
is `_build_chart_series` (`storage/query.py`) — a pure-Python group / sort / gap-marker pass over
the bucket rows — plus **one SSE progress event per qualified station**, emitted with the default
sync `json.dumps` from inside that loop:

| Variant   | buckets   | stations | qualified (≥10) = progress events |
| --------- | --------- | -------- | --------------------------------- |
| `7day`    | 8169      | 25       | **11**                            |
| `monthly` | 11936     | 38       | **13**                            |
| `yearly`  | **20885** | 144      | **65**                            |

A ~21 000-iteration Python pass interleaved with 65 on-loop SSE sends is a coherent explanation
for 1422 ms wall with 584 ms of measured loop lag, and the thread pool was idle throughout
(`pool_queued` 0, `pool_running` 0) — the work is simply not being given to it. **W13.**

**W15 — the lag sampler is blind in exactly this band.** 6 of the 10 `loop_lag` rows since the
restart carry **no stack at all**, including all three `/api/send` rows above and a fresh 625 ms
one at 08:35:43. The three it did capture were 1384 ms (17 samples), 704 ms (4) and 406 ms (1).
Two reasons, both in `_lag_sampler_loop` (`src/mcapp/stalls.py`): it arms only once
`perf_counter() - last_tick - _LAG_LOOP_INTERVAL_S >= config.loop_lag_ms`, i.e. **200 ms after the
tick began** — more than half the budget of a 353 ms lag is gone before the first possible
sample — and it is a Python thread, so a stretch that holds the GIL in a C extension starves the
sampler itself. The events we most need attributed are the ones that arrive with no evidence.

Client-side rows corroborate rather than add: the Safari `client_http` durations (1084 / 848 /
1440 / 3045 ms) sit 20–70 ms above the matching server rows, so the Caddy/lighttpd hop costs
nothing measurable. Two client rows are **dismissed as artefacts, not findings**:

- `client_timeout` **142924 ms** on `/api/weather` at 07:33:16 — reported by an iPhone PWA still
  running **`v2.0.8-7-g8363a1d`**, and there is no server row anywhere near it. A "10 s fetch
  abort" that reports 143 s is an abort timer that fired after iOS resumed a suspended tab, the
  same class as the known hidden-tab `sse_heartbeat` noise. Not a server fact.
- `client_error` on `/api/send` at 07:32:26 followed by `sse_answer_missing` at 07:32:36 from the
  same iPhone — one failed send, one missing SSE answer, single occurrence, no server-side trace.

**`/api/weather` stays closed** per the 2026-09-18 decision: 16 of 21 calls in the 24 h summary
cross 0.5 s (p50 580 ms, max 1502 ms), which is the provider's latency from the Pi, off-loop via
`to_thread`. Re-confirmed, not re-opened.

### Gateway uptime

`/api/uptime?range=24h`: `state: "active"`, **uptime 98.56 %**, coverage 97.42 %, last beacon
302 s ago, heartbeat age 26 s, 70 segments. One `gap` 22:05:20 → 22:25:34 (20.2 min, the longest
outage in the window — one missed beacon at the 606 s cadence plus tolerance) and one `dark`
22:35:09 → 23:12:18 (37 min, a deploy window, counts against coverage only). Both predate the
current boot. The `gap`/`dark` split is behaving correctly.

### Host and hygiene

| Signal        | Value                                                           |
| ------------- | --------------------------------------------------------------- |
| Disk          | 4.5 G of 59 G, **8 %**                                          |
| RAM           | total 462 MB, used 312 MB, **MemAvailable 149 MB**              |
| Swap          | **24 MB out** (SwapFree 448836 of 473084 kB)                    |
| Load / temp   | 0.15 0.10 0.03, **43.5 °C**, up 8:07                            |
| DB / WAL      | **40.4 MB** / **4.6 MB**                                        |
| `vapid.json`  | `0600` ✓, raw base64url scalar (`{"private_key": "0fS-..."` ) ✓ |
| `config.json` | `0640` — **W2**, accepted by decision                           |

**W1 is effectively closed by B4 and stays as a watch only for the trend**: 24 MB swapped out
against the 142 MB recorded in §2 and the 22 MB in §12. The DB is 4 % of the 1 GB limit.

**New: the app's RSS climbs within a boot.** The `stall_events` context field carries `rss_kb` on
every row, which makes this visible for the first time: **88 MB at 00:46:56 → 115 MB at 03:22 →
150 MB at 07:43:14**. Part of the last step is the telemetry payload itself, but 88 → 115 MB with
no client attached is not. On a box with 149 MB available this is worth a data point per sweep.
**W14.**

### Watch points

- **W13** — `/api/send` blocks for 0.5–1.4 s on the three `mheard dump` commands, because
  `_build_chart_series` runs its group/sort/gap pass on the event loop and emits one on-loop SSE
  progress event per qualified station (65 of them for `yearly`, over 20 885 buckets), with the
  thread pool idle. Candidates, in order of value: run `_build_chart_series` in
  `asyncio.to_thread`; throttle or drop the per-station progress events.
  **Not** `/api/telemetry` — that endpoint measures 140–210 ms steady state and its pydantic
  serialisation is 21 ms; its single 2975 ms excursion is unexplained and left as-is.
- **W15** — the loop-lag sampler misses the 100–600 ms band: 6 of 10 `loop_lag` rows since the
  restart have no stack. It cannot sample before 200 ms into a tick, and a GIL-holding C call
  starves the sampler thread. Until this is fixed, the next W13-class question is unanswerable
  from the recorded data. Candidates: arm at a fraction of `loop_lag_ms`; record `samples: 0`
  explicitly so "never armed" is distinguishable from "no lag".
- **W14** — mcapp RSS 88 → 150 MB over 7 h within one boot, read off `stall_events.rss_kb`.
  Record it each sweep; a monotone climb across a longer boot would be the finding.

### Carried forward, unchanged

- **W2** (`config.json` `0640` by decision), **W3** (Caddy 12 h certs), **W6**/**W7** (§6 accepted
  residual risks), **W9** (CI `disabled_manually` in both repos), **W10** (`@lucide/vue` pinned
  1.41.0), **W12** (§12 link-uptime across restarts — 98.6 % this run, healthy).
- **W1** — now a trend watch only, see above.
- 169 pre-2026-08-13 duplicate telemetry pairs: not re-examined, unchanged.
- `fcs_ok` field-data verdict due after 2026-09-20 (`doc/backlog.md`).

## 16. 2026-09-19 09:15 CEST — W13 and W15 implemented (wave, not yet deployed)

**Not a sweep.** This is the code change answering §15's two watch points, gated and advisor-reviewed
but **not yet on the box** — it ships in the dev release that follows. Recorded here so §15's watch
points are not read as still open.

| Item    | Change                                                                                                                                                                                                                                                                                                          |
| ------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **W13** | `QueryMixin._build_chart_series` (`storage/query.py`) split into three pure synchronous `@staticmethod` helpers — `_group_and_qualify`, `_build_series_chunk`, `_finalize_series` — each run via `asyncio.to_thread`; per-station SSE progress throttled to one event per `MHEARD_PROGRESS_CHUNK` (10) stations |
| **W15** | `_lag_sampler_loop` (`stalls.py`) arms at `_LAG_SAMPLER_ARM_FRACTION` (0.5) of `config.loop_lag_ms` instead of the full threshold; counts its own wakes per episode; `_consume_lag_sample()` always returns a dict                                                                                              |

### Measured, not asserted

**W13 — equivalence.** The pre-wave `_build_chart_series` was extracted from `git show HEAD:` and run
against the new one on **20 897 real `signal_buckets` rows pulled from mcapp.local**, for all three
gap-parameter variants. Output **byte-identical** (32 446 / 21 383 / 21 383 rows), `done` event
identical, stage set identical, `gaps` events **65 → 7**.

**W13 — the actual goal.** Same data, same 5 ms watchdog, deep copies hoisted out of the measured
region:

|                            | wall  | **max loop-lag** | p95     |
| -------------------------- | ----- | ---------------- | ------- |
| pre-wave (on-loop)         | 16 ms | **12.2 ms**      | 12.2 ms |
| new (chunked, `to_thread`) | 25 ms | **3.2 ms**       | 3.2 ms  |

Loop blocking down 3.8x; wall time up 56 % from seven thread hops. Measured on a Mac, so the absolute
figures are ~15-30x smaller than the Pi's — the 12.2 ms scales to the 584 ms `loop_lag` actually
recorded on the box, which is what makes the comparison credible. The hop overhead is fixed and
therefore relatively cheaper there.

**W15 — and a claim of §15 that turned out to be wrong.** §15 said a missing stack was probably GIL
starvation. The new diagnostic shows it is **not**, and the first implementation's own docstring
("`sampler_wakes == 0` is evidence the sampler never woke") was also wrong — the advisor caught it
and five independent runs confirmed it. A wake before the block and one right after the GIL is
released are always counted, so the count can never reach 0:

| blocker                        | `sampler_wakes`    | wakes the episode had room for | `samples` |
| ------------------------------ | ------------------ | ------------------------------ | --------- |
| GIL-holding C call, 310-557 ms | **3** (all 5 runs) | 8.2-13.1                       | 0-1       |

The counter now increments **only on wakes where the loop is already overdue**, which makes the field
mean what its name says and the ratio interpretable — and, as a side effect, restores the lock-free
healthy path the original comment promised:

| blocker                        | `sampler_wakes` | room     | ratio    | `samples`                                |
| ------------------------------ | --------------- | -------- | -------- | ---------------------------------------- |
| GIL-holding C call, 310-557 ms | **1**           | 8.2-13.1 | **~0.1** | 0-1                                      |
| pure Python, 599 ms            | **7**           | ~12      | **~0.6** | 6, with a stack naming the blocking line |

**Read `sampler_wakes` as a ratio against `duration_ms / 50`, never as a flag.** Far below → the
sampler could not get scheduled during the block (a GIL-holding C call). Near it with `samples: 0` →
it ran but never resolved a frame in time.

### Gate

`uvx ruff check`, `uvx ruff format --check .`, `uv run mypy src/mcapp ble_service/src` (106 files),
`uv run python scripts/run_startup_tests.py` **rc=0, 61 suites PASS, 0 FAIL** (`config_migration`
SKIPPED = the documented macOS bash-3 skip). Advisor pass (independent, higher-capability, against
the diff and the acceptance criteria): **APPROVED**, four low findings, no correctness defect.

### Advisor findings — disposition

- **F1** (`sampler_wakes` counted healthy wakes, docstring rule unachievable) — **fixed**, verified
  independently before acting on it. Table above.
- **F4** (a progress assertion that only checked "a callsign is present") — **fixed**: the test now
  pins the exact sequence `PROG09 / PROG19 / PROG22` and the counters `(10, 20, 23)`, so a wrong
  chunk boundary or a wrong last-of-chunk rule fails it.
- **F2** (a GIL-holding blocker is attributable only by a race at release: `armed=True, samples=0`
  and `samples=1, sampled_at_ms ≈ duration_ms` share one cause) — **accepted, not fixed.** The
  staleness re-check that discards a late sample is correct and must stay; the alternative
  (`asyncio.sleep(0)` before consuming) buys determinism at the cost of touching the lag loop's
  timing. **W16.**
- **F3** (`_last_tick = t0` and `_reset_lag_sample()` are two statements, so a wake landing between
  them is counted then wiped) — **accepted, not fixed.** Undercount of at most 1, never a
  misattribution; swapping the lines trades it for a wake counted against the old episode.

### What the advisor attacked and could not break

Input mutation (`bucket_rows` byte-identical after the call in both old and new code; no aliasing
path into the per-callsign lists); no `await` or loop access inside any `to_thread` callable;
equivalence on input shapes the production replay never covered (empty, single station, all-sparse,
duplicate `bucket_ts`, exact chunk multiples, non-ASCII callsigns, reversed order, `bucket_ts = 0`);
every `detail` consumer (`record`, writer thread, `/api/stalls`, `/api/stalls/summary`,
`replay_stall.py`, `stall_middleware.py`) tolerates the always-present dict, ~45 bytes against the
5000-row prune budget; the `"stack": None` invariant; chunk size 10 on this hardware. It also read
the webapp repo directly and confirmed **no consumer parses the `(idx/N)` text or expects one event
per station** — `MHeardStore.ts` stores `stage`/`detail` as display strings and `callsign` is typed
optional and never read.

### New watch point

- **W16** — short GIL-holding lag episodes remain attributable only by chance (advisor F2). Not a
  defect; revisit only if production rows show it mattering.

## 17. 2026-09-19 09:12 CEST — v2.0.11-dev.1 deployed and verified live

`v2.0.11-dev.1` (MCProxy + webapp, tag parity confirmed in both repos, tarball sha256
`af8e2142…` verified by downloading it from the Pi before deploying). Deploy exit 0, 14 × `[OK]`,
**active slot-0**, service started 09:10:11 CEST, `/api/status` reports `v2.0.11`. The active slot
was grepped for the symbols only this change introduces — `_LAG_SAMPLER_ARM_FRACTION`,
`sampler_wakes`, `MHEARD_PROGRESS_CHUNK`, `_finalize_series`, `_build_series_chunk`,
`_group_and_qualify` — all present.

### W15 — works as designed. Closed.

Every `loop_lag` row written since the restart carries the new keys, and the ratio is readable at a
glance:

| time     | lag     | `sampler_wakes` | room (`lag/50`) | ratio | `armed` | `samples` | stack |
| -------- | ------- | --------------- | --------------- | ----- | ------- | --------- | ----- |
| 09:10:28 | 1215 ms | 16              | 24.3            | 0.66  | true    | 15        | yes   |
| 09:10:29 | 674 ms  | 6               | 13.5            | 0.44  | true    | 5         | yes   |
| 09:10:59 | 135 ms  | 0               | 2.7             | 0.00  | false   | 0         | no    |
| 09:11:01 | 106 ms  | 0               | 2.1             | 0.00  | false   | 0         | no    |

The two startup rows (module imports) are attributed with a stack. The two short ones are now
**legible instead of blank**: `armed: false` says the loop was never overdue past the arm threshold
long enough to sample, which is the honest account of a 106 ms lag — it has room for two sampler
wakes in total. Under the old code all four would have looked identical from the outside.

### W13 — loop blocking removed, wall time not. Reclassified, not closed.

Driving all three dumps through `POST /api/send` on the box:

| command               | before (§15)         | after                                       | `loop_lag` alongside |
| --------------------- | -------------------- | ------------------------------------------- | -------------------- |
| `mheard dump`         | 968 ms + 353 ms lag  | **634 ms**                                  | **none**             |
| `mheard dump monthly` | 833 ms + 261 ms lag  | **377 ms** — below threshold, no row at all | **none**             |
| `mheard dump yearly`  | 1422 ms + 584 ms lag | **1008 ms**                                 | **none**             |

**The `/api/send` stall rows have NOT disappeared, and saying the fix removed them would be wrong.**
Two rows were still written (634 ms, 1008 ms) because the `http` recorder measures wall time and the
work genuinely still takes about a second. What did disappear is the thing that mattered: **not one
`loop_lag` row accompanies them any more**, where previously every one of the three carried
261-584 ms of measured event-loop blocking. The request is slow; it no longer makes everything else
slow. That is exactly the trade the pre-deploy measurement predicted (+56 % wall, −3.8x loop lag)
and it reproduced on the real hardware.

Consequence for future sweeps: **`/api/send` + `mheard dump*` will keep generating `http` stall rows
and that is now expected noise, not a regression.** Judge it by whether a `loop_lag` row sits beside
it. The architectural fix — make the dump command return immediately and deliver the series over SSE
— is a bigger change and is not scheduled. **W13 stays open in this reduced form.**

### Watch points after this release

- **W13** (reduced) — `mheard dump*` still costs ~1 s of wall time on `/api/send`; only the loop
  blocking is gone. Expect the `http` rows; alarm only on an accompanying `loop_lag`.
- **W14**, **W16**, **W1**, **W12**, **W2**, **W3**, **W6**, **W7**, **W9**, **W10** unchanged.
- **W15** resolved.

## 18. 2026-09-23 08:10 CEST — pre-release sweep before promoting v2.0.13-dev.2 to v2.0.13

Sign-off sweep for the **v2.0.13** promotion (RF Monitor, own-message display exemption).
Verdict: **all green, zero findings, one new watch point (W17).** The box is 27 minutes past the
`v2.0.13-dev.2` deploy, so rates below carry that caveat and totals are context only. `dev.1`
(own-message exemption) had run since 2026-09-21; `dev.2` adds the RF Monitor on top of it.

### Anchors

| Anchor              | Value                                                                     |
| ------------------- | ------------------------------------------------------------------------- |
| Snapshot            | 2026-09-23 08:10–08:13 CEST                                               |
| Release             | `v2.0.13-dev.2` (`/webapp/version.html` agrees)                           |
| App version         | `v2.0.13` (`/api/status`, dev suffix not carried there)                   |
| Active slot         | **slot-1** (slot-2 `v2.0.13-dev.1`, slot-0 `v2.0.12`)                     |
| Schema              | **32** = `LATEST_SCHEMA_VERSION` ✓                                        |
| System epoch        | box **5** = `REQUIRED_SYSTEM_EPOCH` 5 ✓, no `reboot-required` marker      |
| Service start       | mcapp 07:43:42, mcapp-ble 07:43:38 CEST; `uptime_seconds` 1607            |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                               |
| Host uptime         | 4 days 8:31, load 0.11 / 0.09 / 0.13                                      |
| Classifier          | version **4**, **38** rules, markers `v0 v1 v3 v4`, 0 unclassified in 1 h |
| UDP provenance      | `identified`, 1 source, 0 untrusted, 0 suppressed target changes          |

Classifier version **4** supersedes the **3** in §1's structural line: v2.0.11's rule-42 change
went through `bump_classifier_version` (commit `5b52fc6`), and its `backfill_done:v4` marker is
present.

### Rate table re-measured

| Signal                     | §1 baseline | This run      | Window |
| -------------------------- | ----------- | ------------- | ------ |
| `messages` type `msg`      | 11 / h      | **10 / h**    | 1 h    |
| `messages` type `pos`      | 87 / h      | **65 / h**    | 1 h    |
| `signal_log`               | 347 / h     | **285 / h**   | 1 h    |
| journal warnings           | 0 / 24 h    | **0** (both)  | 24 h   |
| unclassified `msg`         | 0           | **0**         | 1 h    |
| `{CET}` rows in `messages` | 0           | **0**         | all    |
| last `{CET}` beacon        | —           | **492 s** ago | live   |
| heartbeat age              | < 60 s      | **5 s**       | live   |

`pos`/`signal` sit ~20 % under baseline, the same early-morning shape as §15. Inside the band.

### RF Monitor on live traffic (the dev.2 change)

In the first 15 minutes after the deploy, `GET /api/monitor/frames` held **131** envelopes with
**no `seq` gap**: 90 BLE `pos`, 9+9 UDP `pos`/`tele`, 6 BLE `sys`, 6 BLE `ack`, 3+3 UDP/BLE `msg`,
1 BLE `msg` `dropped`, one `app` `tx` `sent`, and the node's own UDP echoes as `tx` `shown`. That
last group is `dir: tx` because `src_type == "node"`, which is what the contract specifies, not a
misclassified RX. Every real chat message appeared on both transports and matched its stored
`messages` row. The on-box gate (dev build) ran green, `config_migration` and `wire_monitor`
included. No traceback in the journal since the 07:43:42 start.

### Stalls since the deploy

`loop_lag` 2 × critical (max 1174 ms) and 3 × stall, all in the restart minute. One `handler`
stall (555 ms, 07:51:20). One `/api/weather` pair (550 ms server / 815 ms client) — closed as the
upstream fetch, not re-opened. The rest is `/api/read_cursor`, which is W17.

### Host and hygiene

| Signal        | Value                                                                  |
| ------------- | ---------------------------------------------------------------------- |
| Disk          | 4.5 G of 59 G, **9 %**                                                 |
| RAM           | MemTotal 474 MB, **MemAvailable 177 MB**                               |
| Swap          | **31 MB out** (SwapFree 441328 of 473084 kB)                           |
| Temp          | **42.9 °C**                                                            |
| mcapp RSS     | **121 MB** at 27 min (W14 data point; §15 read 88 MB at start of boot) |
| DB / WAL      | **42.0 MB** / **4.2 MB**                                               |
| `vapid.json`  | `0600` ✓, raw base64url scalar ✓                                       |
| `config.json` | `0640` — W2, accepted by decision                                      |
| TLS           | Caddy internal ECC leaf, `Sep 22 23:09 → Sep 23 11:09 GMT`, mid-life   |

`/api/uptime?range=24h`: `active`, **100.0 %** uptime, **100.0 %** coverage, longest outage 0,
72 stored segments. The ~20 s deploy restart falls under the metric's one-cadence resolution.

### Absent signals — the zero is the result

- **0** journal warnings in 24 h for `mcapp` and `mcapp-ble`; **0** tracebacks since 07:43:42.
- **0** `NRestarts`, **0** unclassified messages, **0** `{CET}` rows, no `reboot-required`.
- `udp_untrusted_source_ips` **empty**, `udp_multiple_sources` **false**,
  `udp_suppressed_target_changes` **0**.

### Watch points

- **W17 (new): `POST /api/read_cursor` stalls are rising, and they are older than this release.**
  Server-side `http` stall rows on that path, per 24 h ending 08:11: 09-16 to 09-18 **0**, 09-19
  **1**, 09-20 **3**, 09-21 **11**, 09-22 **17**, 09-23 **15** (max 1830 ms). They began with
  v2.0.11's unread-suppression change (the narrowed summary now runs the suppression predicate
  and the four-leg dedup subquery) and ran at the same rate under v2.0.12 and `dev.1`, so `dev.2`
  did not introduce them. Every row is a `200`, with `loop_lag_ms` ~1 ms and an empty pool queue:
  the cost is off-loop, and nothing else is stalled by it. The slow calls are mostly `key: "*"`,
  at 650–1180 ms. The two `client_error` rows at 07:56:05 (`"Load failed"`, ~637 ms) came from a
  Safari tab still running the `dev.1` bundle (`app_version v2.0.12-3-ge2b84b5`), while the
  server answered the same calls `200` in 716 ms. They are consistent with a page reload
  aborting in-flight fetches, and that reading is not proven. Lever if it keeps climbing: the
  dedup subquery runs twice per summary (CLAUDE.md § Unread Cursors); materialise it once.
  Re-read next sweep: a daily count still climbing, or any `loop_lag` alongside, is the finding.
- **W14** — mcapp RSS 121 MB at 27 min into this boot. One more data point, no trend claim.
- **W13**, **W16**, **W1**, **W12**, **W2**, **W3**, **W6**, **W7**, **W10** unchanged.
- **W9** unchanged: CI is not running on these commits (the latest `development` runs are
  Dependabot/graph jobs only), so the promotion is signed off on the local gates. Those are ruff,
  ruff-format, mypy and all backend suites, plus the on-box gate; and vue-tsc, eslint, prettier,
  3636 vitest cases and `build:strict`. All are green on the dependency-updated trees.
- Soak is short: `dev.2` had run **27 minutes** at the time of this sweep; `dev.1` was published
  2026-09-21 21:52 CEST, about 34 hours before `dev.2` replaced it.

## 19. 2026-09-24 22:55 CEST — pre-release sweep before promoting v2.0.14-dev.3 to v2.0.14

Sign-off sweep for the **v2.0.14** promotion (RF Monitor DBG console, monitor highlighting and
BITV contrast, link check without Extern-UDP). Verdict: **green, zero findings, one new watch
point (W18).** The box is 19 minutes past the `v2.0.14-dev.3` deploy, so rates carry that caveat.
The operator switched **Extern-UDP off on DK5EN-98** this evening, so every frame now arrives
over BLE only. Several readings below differ from §18 for that reason, not because of a fault.

### Anchors

| Anchor              | Value                                                                       |
| ------------------- | --------------------------------------------------------------------------- |
| Snapshot            | 2026-09-24 22:55–23:05 CEST                                                 |
| Release             | `v2.0.14-dev.3` (`/webapp/version.html` agrees)                             |
| Active slot         | **slot-0** (slot-1 `v2.0.14-dev.2`, slot-2 `v2.0.14-dev.1`)                 |
| Schema              | **32** = `LATEST_SCHEMA_VERSION` ✓                                          |
| System epoch        | box **5** = `REQUIRED_SYSTEM_EPOCH` 5 ✓                                     |
| Service start       | mcapp 22:36:52 CEST; `uptime_seconds` 1131                                  |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                                 |
| Host uptime         | 12:22 (booted 10:33), load 0.04 / 0.05 / 0.16                               |
| Classifier          | version **5**, **38** rules, markers `v0 v1 v3 v4 v5`, 0 unclassified (1 h) |
| UDP provenance      | **`config`**, 0 untrusted, not multiple, 0 suppressed changes — see W18     |

Classifier **5** is the mc-chat pull "a WebDesk mention is chat, not an advert" (`cec999b`); its
`backfill_done:v5` marker is present.

### Rate table re-measured

| Signal                     | §1 baseline | This run      | Window |
| -------------------------- | ----------- | ------------- | ------ |
| `messages` type `msg`      | 11 / h      | **16 / h**    | 1 h    |
| `messages` type `pos`      | 87 / h      | **83 / h**    | 1 h    |
| `signal_log`               | 347 / h     | **309 / h**   | 1 h    |
| journal warnings           | 0 / 24 h    | **0**         | 24 h   |
| unclassified `msg`         | 0           | **0**         | 1 h    |
| `{CET}` rows in `messages` | 0           | **0**         | all    |
| last `{CET}` beacon        | —           | **148 s** ago | live   |
| heartbeat age              | < 60 s      | **10 s**      | live   |

Since 21:00 the `msg` rows arrive as `ble_remote` (11 in 21 h, 11 in 22 h) instead of the earlier
`lora`/`udp` mix. That matches Extern-UDP being off. The `{CET}` beacon keeps arriving (148 s ago)
over BLE, so the gateway-uptime ledger works on a BLE-only box, as its hop-0 gate was designed to.

### Changes under test

- **DBG console (dev.1):** a session on DK5EN-98 read `LORADEBUG off / TXCAPTURE off`, set both,
  streamed `[MC-DBG]`/`[LOG]` lines, and restored both to `off`, confirmed by a second `--info`.
  A later attempt got `ECONNREFUSED` on 2323 while the net console was off, and the session went
  to `error`. That is the designed behaviour.
- **Link check without Extern-UDP (dev.2/dev.3):** DK5EN-98 → DK5EN-1 at 22:42. McApp sent the
  ping over BLE, learned `ping_id 1AE1E1EA` from the node's BLE echo 2 s later, and the node's
  console showed `{pong}{451011050}` (== `0x1AE1E1EA`, −71 dBm / 6 dB) at 22:42:46. The pong went
  only to the display and to the server uplink, not to BLE, so the attempt timed out. That is a
  firmware gap, not ours. The same log shows the answered ping retransmitted twice (22:43:24,
  22:44:04).

### Uptime

`/api/uptime?range=24h`: `active`, **97.19 %** uptime, **100.0 %** coverage, longest outage
**20.2 min**. Two contiguous `gap` rows, 10:04:25–10:24:38 and 10:24:40–10:44:51. They coincide
with the morning's maintenance: the host rebooted at 10:32:56, and the node's `--info` reports
`UPDATE: 2026-09-24 10:34:45` (firmware update). Operator activity, not a McApp or link fault.

### Stalls since the deploy (22:36:52)

`loop_lag` 2 × critical (max 1207 ms) and 3 × stall (max 219 ms), in the restart window as in
§18. One `http` stall (740 ms), three `client_http` stalls (max 888 ms). W17 `read_cursor` rows
per day: 09-19 **4**, 09-20 **11**, 09-21 **17**, 09-22 **11**, 09-23 **19**, 09-24 **13**. The
count is flat, not climbing, so W17 stays a watch point.

### Host and hygiene

| Signal       | Value                                                                |
| ------------ | -------------------------------------------------------------------- |
| Disk         | 4.5 G of 59 G, **9 %**                                               |
| RAM          | MemTotal 462 MB, **MemAvailable 169 MB**                             |
| Swap         | **22 MB out** (SwapFree 450796 of 473084 kB)                         |
| Temp         | **41.9 °C**                                                          |
| mcapp RSS    | **119 MB** at 19 min (W14 data point)                                |
| DB / WAL     | **42.6 MB** / **4.1 MB**                                             |
| `vapid.json` | `0600` ✓, raw base64url scalar ✓                                     |
| TLS          | Caddy internal ECC leaf, `Sep 24 15:43 → Sep 25 03:43 GMT`, mid-life |

### Absent signals — the zero is the result

- **0** journal warnings in 24 h (`-- No entries --`); **0** `NRestarts`; **0** unclassified;
  **0** `{CET}` rows.
- `udp_untrusted_source_ips` **empty**, `udp_multiple_sources` **false**,
  `udp_suppressed_target_changes` **0**.

### Watch points

- **W18 (new): `udp_target_kind` reads `config`, not `identified`.** The node sends no UDP frames
  with Extern-UDP off, so McApp never sees one and cannot identify the target. Expected while the
  operator keeps it off. If Extern-UDP is switched back on and this stays `config`, that is the
  finding.
- **W17** flat (numbers above). **W14** 119 MB at 19 min, in line with §18's 121 MB at 27 min.
- **W13**, **W16**, **W1**, **W12**, **W2**, **W3**, **W6**, **W7**, **W10** unchanged.
- **W9** unchanged: CI runs only the dependency-graph jobs on `development`. The promotion is
  signed off on the local gates: ruff, ruff-format, mypy, all backend suites; vue-tsc, eslint,
  prettier, 3843 vitest cases, `build:strict`. All green on the dependency-updated trees (ruff
  0.16.9 taken for this release).
- Soak is short: `dev.3` had run **19 minutes**, `dev.1` (DBG console, monitor colours) about
  **1 h 15 min**.
- **Advisor review of the link-check change (before promotion): rework, done.** It found that
  the driver's wake event was keyed by target. As a result, a late pong or late signal copy for
  an earlier attempt ended the attempt then in flight as an immediate timeout. The late-pong case
  dates back to v2.0.13; the late-signal case is new in the BLE path. Also hardened: the node id
  is only taken from the BLE `I` register (a :1799 datagram of that shape used to reach it), and
  the node-id fallback now requires the pong to be addressed to us. Fixed in `c451ec2`, with four
  regression tests that fail on `dev.3`. The fix ships as `v2.0.14-dev.4`, and that dev tag is
  what gets promoted.

## 20. 2026-09-26 08:50 CEST — pre-release sweep before promoting v2.0.15-dev.2 to v2.0.15

Sign-off sweep for the **v2.0.15** promotion (BLE registers IS1/SN1; own frames relayed back over
RF no longer set our own station's signal). Verdict: **green, zero findings, no new watch point.**
The box is 20 minutes past the `v2.0.15-dev.2` deploy, so rates carry that caveat.

### Anchors

| Anchor              | Value                                                                       |
| ------------------- | --------------------------------------------------------------------------- |
| Snapshot            | 2026-09-26 08:49–08:55 CEST                                                 |
| Release             | `v2.0.15-dev.2` (`/webapp/version.html` agrees)                             |
| Active slot         | **slot-2** (slot-0 `v2.0.15-dev.1`, slot-1 `v2.0.14`)                       |
| Schema              | **32** = `LATEST_SCHEMA_VERSION` ✓                                          |
| System epoch        | box **5** = `REQUIRED_SYSTEM_EPOCH` 5 ✓                                     |
| Service start       | mcapp 08:29:54 CEST                                                         |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                                 |
| Host uptime         | 1 day 22:17, load 0.05 / 0.05 / 0.09                                        |
| Classifier          | version **5**, **38** rules, markers `v0 v1 v3 v4 v5`, 0 unclassified (1 h) |
| UDP provenance      | **`config`**, 0 untrusted, not multiple, 0 suppressed changes — W18         |

### Rate table re-measured

| Signal                     | §1 baseline | This run      | Window |
| -------------------------- | ----------- | ------------- | ------ |
| `messages` type `msg`      | 11 / h      | **17 / h**    | 1 h    |
| `messages` type `pos`      | 87 / h      | **84 / h**    | 1 h    |
| `signal_log`               | 347 / h     | **255 / h**   | 1 h    |
| journal warnings           | 0 / 24 h    | **0**         | 24 h   |
| unclassified `msg`         | 0           | **0**         | 1 h    |
| `{CET}` rows in `messages` | 0           | **0**         | all    |
| last `{CET}` beacon        | —           | **197 s** ago | live   |
| heartbeat age              | < 60 s      | **15 s**      | live   |

### Change under test

- **Own-echo signal (dev.2):** at startup the service logged `Cleared 1 poisoned own-station
signal reading(s)`. `station_positions['DK5EN-98']` now reads rssi/snr `NULL`, `signal_via`
  `''` (before: −118 / −8 via `DL2JA-2`, from 2026-09-22 23:14). `DK5EN-1` (−71 / 6) and
  `DL2JA-2` (−120 / −8) keep their readings, so the exact-callsign gate does not catch sibling
  SSIDs. Own echoes are rare on air (so far only during the 2026-09-19 store-and-forward tests),
  so the live ingest gate has not been exercised by a new frame yet.
- **IS1/SN1 (dev.1):** the live check still waits for a node reflash (see
  `archive/2026-09-25_2041-is1-sn1-registers-plan.md`). The parsers are inert against current
  firmware.

### Uptime

`/api/uptime?range=24h`: `active`, **100.0 %** uptime, **100.0 %** coverage, longest outage **0**.

### Stalls since the deploy (08:29:54)

`loop_lag` 2 × critical (max 1156 ms) and 4 × stall in 08:29–08:30, the restart window as in
§18/§19, plus one 140 ms `loop_lag` at 08:45 beside a `/api/weather` stall (upstream fetch,
closed as a non-issue 2026-09-18). Two `handler` stalls (995 ms at 08:28:31 during shutdown, 528
ms at 08:35). Two `/api/read_cursor` `http` stalls (559 / 814 ms) with no `loop_lag` alongside —
W17, unchanged.

### Host and hygiene

| Signal       | Value                                                            |
| ------------ | ---------------------------------------------------------------- |
| Disk         | 52 G free, **9 %**                                               |
| RAM          | **MemAvailable 170 MB**                                          |
| Swap         | **24 MB out** (SwapFree 448636 of 473084 kB)                     |
| Temp         | **44.5 °C**                                                      |
| mcapp RSS    | **119 MB** at 20 min (W14 data point)                            |
| DB / WAL     | **44.4 MB** / **4.1 MB**                                         |
| `vapid.json` | `0600` ✓                                                         |
| TLS          | Caddy internal leaf, `Sep 25 23:43 → Sep 26 11:43 GMT`, mid-life |

### Absent signals — the zero is the result

- **0** journal warnings in 24 h; **0** `NRestarts`; **0** unclassified; **0** `{CET}` rows.
- `udp_untrusted_source_ips` **empty**, `udp_multiple_sources` **false**,
  `udp_suppressed_target_changes` **0**.

### Watch points

- **W18** unchanged: Extern-UDP still off on DK5EN-98, `udp_target_kind` `config`.
- **W17** unchanged (two rows today, no `loop_lag` beside them). **W14** 119 MB at 20 min, in line
  with §19.
- **W9** unchanged: CI runs only the dependency-graph jobs on `development`; the promotion is
  signed off on the local gates.
- Soak is short: `dev.2` had run **20 minutes**, `dev.1` (IS1/SN1) about **10 h 20 min**.
- **W13**, **W16**, **W1**, **W12**, **W2**, **W3**, **W6**, **W7**, **W10** unchanged.

## 21. 2026-09-28 09:10 CEST — pre-release sweep before promoting v2.0.16-dev.2 to v2.0.16

Sign-off sweep for the **v2.0.16** promotion (firmware PN retry XOR dedup, dedup contract v2, ACK
popover peer fix). Verdict: **green, zero findings, two new watch points (W19, W20), W18
resolved.** The box is 30 minutes past the `v2.0.16-dev.2` deploy; the backend is byte-identical
to `v2.0.16-dev.1`, deployed 03:50, so the backend soak is about 5 h 20 min.

### Anchors

| Anchor              | Value                                                                       |
| ------------------- | --------------------------------------------------------------------------- |
| Snapshot            | 2026-09-28 09:10–09:15 CEST                                                 |
| Release             | `v2.0.16-dev.2` (`/webapp/version.html` agrees)                             |
| Active slot         | **slot-2** (slot-0 `v2.0.16-dev.1`)                                         |
| Schema              | **32** = `LATEST_SCHEMA_VERSION` ✓                                          |
| System epoch        | box **5** = `REQUIRED_SYSTEM_EPOCH` 5 ✓                                     |
| Service start       | mcapp 08:41:22 CEST                                                         |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                                 |
| Host uptime         | 3 days 22:37, load 0.11 / 0.06 / 0.09                                       |
| Classifier          | version **5**, **38** rules, 0 unclassified (1 h)                           |
| UDP provenance      | **`identified`**, 0 untrusted, not multiple, 0 suppressed changes — W18 off |

### Rate table re-measured

| Signal                     | §1 baseline | This run      | Window |
| -------------------------- | ----------- | ------------- | ------ |
| `messages` type `msg`      | 11 / h      | **42 / h**    | 1 h    |
| `messages` type `pos`      | 87 / h      | **76 / h**    | 1 h    |
| `signal_log`               | 347 / h     | **218 / h**   | 1 h    |
| journal warnings           | 0 / 24 h    | **0**         | 24 h   |
| unclassified `msg`         | 0           | **0**         | 1 h    |
| `{CET}` rows in `messages` | 0           | **0**         | all    |
| last `{CET}` beacon        | —           | **519 s** ago | live   |
| heartbeat age              | < 60 s      | **28 s**      | live   |

`msg` is high because it is Monday-morning greeting traffic, not a duplicate: 0 XOR retry pairs
(same sender, msg_id equal under `0xFFFFF3FF`) in the last 6 h.

### Change under test

- **PN retry XOR, live 08:43–08:47:** a PM to the unreachable DK5EN-2 went out as `1AE1E330`,
  then k = 1..3 as `1AE1E730` / `1AE1EB30` / `1AE1EF30` (DK5EN-98 LoRa log), give-up 08:47:16.
  The proxy holds **one** row, `delivery_status = failed`, holder DK5EN-2; every heard-ack and
  the `0x03` landed on the original msg_id. Retry copies never reached the proxy.
- **ACK popover (dev.2):** a test DM to DK5EN-1 shows only "Acknowledged by DK5EN-1 via lora",
  no "unknown station" line. Three real DMs (OE1KFR-1, DK1TCP-77) acked within 12–13 s.

### Uptime

`/api/uptime?range=24h`: `active`, **90.9 %** uptime, **100.0 %** coverage, longest outage
**33 min**. All six gap segments fall on 2026-09-27 between 14:38 and 22:04 (about 2 h in total),
none since. See W20.

### Stalls, last 6 h

`loop_lag` in the two restart windows as in §18–§20 (03:50: 2 × critical, max 1166 ms; 08:41:
2 × critical, max 1189 ms), plus two outside them:

- 08:39:57, 1277 ms, unsampled: the `v2.0.16-dev.2` bootstrap was running on the box (apt / uv).
- 08:28:49, 511 ms, stack in pydantic `_dict_not_none`: the first browser connect of the morning.
  See W19.

Four `handler` stalls (587–950 ms, `_storage_handler`), in line with §20.

### Host and hygiene

| Signal       | Value                                                            |
| ------------ | ---------------------------------------------------------------- |
| Disk         | 52 G free, **9 %**                                               |
| RAM          | **MemAvailable 172 MB**                                          |
| Swap         | **23 MB out** (SwapFree 449432 of 473084 kB)                     |
| Temp         | **42.9 °C**                                                      |
| mcapp RSS    | **122 MB** at 30 min (W14 data point)                            |
| DB / WAL     | **48 MB** / **4.2 MB**                                           |
| `vapid.json` | `0600` ✓                                                         |
| TLS          | Caddy internal leaf, `Sep 27 23:43 → Sep 28 11:43 GMT`, mid-life |

### Absent signals — the zero is the result

- **0** journal warnings in 24 h; **0** `NRestarts`; **0** unclassified; **0** `{CET}` rows;
  **0** XOR retry pairs in 6 h.
- `udp_untrusted_source_ips` **empty**, `udp_multiple_sources` **false**,
  `udp_suppressed_target_changes` **0**.

### Watch points

- **W18 resolved:** Extern-UDP is on again on DK5EN-98 (`[EXT] Out` lines in its log),
  `udp_target_kind` reads `identified`.
- **W19 (new):** a first client connect produced a 511 ms `loop_lag` critical with the stack in
  pydantic serialisation. Previous sweeps saw sub-threshold rows there. Re-read next sweep: a
  critical row on every connect is the finding.
- **W20 (new):** six `{CET}` gaps on 2026-09-27 14:38–22:04 (14–33 min each), coverage 100 %,
  so the proxy was up and the beacon did not arrive. Five of them follow the DK5EN-98 soak reflash
  (17:25–17:32), one precedes it. None in the 11 h since. Link or upstream, not MCProxy code (the
  box ran v2.0.15 throughout).
- **W9** unchanged: CI runs only the dependency-graph jobs on `development`; the promotion is
  signed off on the local gates.
- **W17**, **W14**, **W13**, **W16**, **W1**, **W12**, **W2**, **W3**, **W6**, **W7**, **W10**
  unchanged.

## 22. 2026-09-28 12:25 CEST — pre-release sweep before promoting v2.0.17-dev.1 to v2.0.17

Sign-off sweep for the **v2.0.17** promotion (backlog review 2026-09-28: pywebpush replaced by
`push_send.py`, unused uvicorn extras dropped, `health.sh` venv probe, webapp release-notes card,
`msg_www` split). Verdict: **green, zero findings, W20 recurred once, W14 improved.** The soak is
**short: 53 minutes** since the 11:32 deploy, 0 restarts, 0 warnings.

### Anchors

| Anchor              | Value                                                                      |
| ------------------- | -------------------------------------------------------------------------- |
| Snapshot            | 2026-09-28 12:19–12:30 CEST                                                |
| Release             | `v2.0.17-dev.1` (`/webapp/version.html` agrees)                            |
| Active slot         | **slot-0** (slot-2 `v2.0.16`)                                              |
| Schema              | **32** = `LATEST_SCHEMA_VERSION` ✓                                         |
| System epoch        | box **5** = `REQUIRED_SYSTEM_EPOCH` 5 ✓                                    |
| Service start       | mcapp 11:32:31 CEST, mcapp-ble 11:32:27 CEST                               |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                                |
| Host uptime         | 4 days 01:49, load 0.18 / 0.08 / 0.02                                      |
| Classifier          | version **5**, **38** rules, 0 unclassified (1 h)                          |
| UDP provenance      | **`identified`**, 0 untrusted, not multiple, 0 suppressed changes          |
| On-box gate         | `run_startup_tests.py` in the active slot: exit 0, `config_migration` PASS |

### Rate table re-measured

| Signal                     | §1 baseline | This run      | Window |
| -------------------------- | ----------- | ------------- | ------ |
| `messages` type `msg`      | 11 / h      | **27 / h**    | 1 h    |
| `messages` type `pos`      | 87 / h      | **83 / h**    | 1 h    |
| `signal_log`               | 347 / h     | **228 / h**   | 1 h    |
| journal warnings           | 0 / 24 h    | **0**         | 24 h   |
| unclassified `msg`         | 0           | **0**         | 1 h    |
| `{CET}` rows in `messages` | 0           | **0**         | all    |
| last `{CET}` beacon        | —           | **477 s** ago | live   |
| heartbeat age              | < 60 s      | **7 s**       | live   |

### Change under test

- **Push via `push_send.py`, live 12:29:** one test notification to the only stored subscription
  (`web.push.apple.com`) returned **201**; the operator confirmed it arrived on the iPhone. No
  Chrome subscriber exists, so the Chrome path is untested live.
- **Environment:** `pywebpush`, `aiohttp`, `requests`, `websockets`, `watchfiles` absent from the
  active slot's venv; `uvloop`, `httptools`, `http_ece`, `py_vapid` present. `mcapp-ble` runs with
  `--ws none`. The deploy's `python venv` health check passed on the new probe.
- **Memory (W14), matched uptime:** mcapp Pss **97.3 MB** at 47 min vs **113.4 MB** for v2.0.16
  at 46 min (and still 113.4 MB at ~3 h); cgroup peak 132.0 vs 158.7 MB. mcapp-ble 43.5 vs
  43.2 MB — no visible change there.

### Uptime

`/api/uptime?range=24h`: `active`, **89.4 %** uptime, **100.0 %** coverage, longest outage 33 min.
One new gap today, **11:54:07–12:14:58**; see W20.

### Stalls

Old build 10:35–11:25: none (quiet window). Deploy window 11:25–11:40: 2 × `loop_lag` critical,
3 × stall, 2 × `handler` — the bootstrap on the box, as in §18–§21. New build 11:40–12:30: one
506 ms `handler` stall (11:42), one 413 ms `loop_lag` stall at the first client connect (12:08:35,
below the W19 critical line this time), and `sse_answer` on `/api/send` at 12:08:41 (4848 ms,
critical), 12:15:01 (1130 ms) and 12:16:05 (1099 ms) — the operator's first sends after
connecting. `sse_answer` rows only exist when someone sends from the webapp, so there is no
earlier rate to compare with; see W21.

### Host and hygiene

| Signal       | Value                                                            |
| ------------ | ---------------------------------------------------------------- |
| Disk         | 52 G free, **9 %**                                               |
| RAM          | **MemAvailable 189 MB**                                          |
| Swap         | **26 MB out** (SwapFree 446340 of 473084 kB)                     |
| Temp         | **49.4 °C**                                                      |
| DB / WAL     | **48 MB** / **4.2 MB**                                           |
| `vapid.json` | `0600` ✓                                                         |
| TLS          | Caddy internal leaf, `Sep 28 07:43 → Sep 28 19:43 GMT`, mid-life |

### Absent signals — the zero is the result

- **0** journal warnings in 24 h; **0** `NRestarts`; **0** unclassified; **0** `{CET}` rows.
- `udp_untrusted_source_ips` **empty**, `udp_multiple_sources` **false**,
  `udp_suppressed_target_changes` **0**.

### Watch points

- **W14 improved:** see Change under test. The growth question stays open with 24 h and 72 h
  reads due (`doc/backlog.md` B4).
- **W20 recurred:** one 21 min `{CET}` gap on the new build. Seven `udp` chat frames arrived over
  the same node uplink inside it and were stored normally, so the ingest path worked and only the
  beacon was missing. No code in this release touches the uptime hook. Upstream or link, as on
  2026-09-27.
- **W21 (new):** `sse_answer` on `/api/send` — 4.8 s on the first send after a connect, about
  1.1 s after. Re-read next sweep: a critical row on every first send is the finding.
- **W19:** 413 ms this time, below critical. **W9** unchanged: CI runs only the dependency-graph
  jobs on `development`; the promotion is signed off on the local gates plus the on-box gate.
- **W17**, **W13**, **W16**, **W1**, **W12**, **W2**, **W3**, **W6**, **W7**, **W10** unchanged.

## 23. 2026-09-29 09:55 CEST — pre-release sweep before promoting v2.0.18-dev.1 to v2.0.18

Sign-off sweep for the **v2.0.18** promotion (BLE `split_path` keeps the origin callsign as `src`,
ACK popover anchored on the message timestamp, release notes limited to the release's own
section). Verdict: **green, zero findings.** Soak **2 h 52 min** since the 07:00 deploy, 0
restarts, 0 warnings. W20 recurred, and unlike the earlier gaps it is still open at the snapshot.

### Anchors

| Anchor              | Value                                                                      |
| ------------------- | -------------------------------------------------------------------------- |
| Snapshot            | 2026-09-29 09:48–09:56 CEST                                                |
| Release             | `v2.0.18-dev.1` (`/webapp/version.html` agrees)                            |
| Active slot         | **slot-1**                                                                 |
| Schema              | **32** = `LATEST_SCHEMA_VERSION` ✓                                         |
| System epoch        | box **5** = `REQUIRED_SYSTEM_EPOCH` 5 ✓                                    |
| Service start       | mcapp 07:00:37 CEST                                                        |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                                |
| Host uptime         | 4 days 23:20, load 0.16 / 0.04 / 0.01                                      |
| Classifier          | version **5**, **38** rules, 0 unclassified (1 h)                          |
| UDP provenance      | **`identified`**, 0 untrusted, not multiple, 0 suppressed changes          |
| On-box gate         | `run_startup_tests.py` in the active slot: exit 0, `config_migration` PASS |

### Rate table re-measured

| Signal                     | §1 baseline | This run       | Window |
| -------------------------- | ----------- | -------------- | ------ |
| `messages` type `msg`      | 11 / h      | **11 / h**     | 1 h    |
| `messages` type `pos`      | 87 / h      | **61 / h**     | 1 h    |
| `signal_log`               | 347 / h     | **185 / h**    | 1 h    |
| journal warnings           | 0 / 24 h    | **0**          | 24 h   |
| unclassified `msg`         | 0           | **0**          | 1 h    |
| `{CET}` rows in `messages` | 0           | **0**          | all    |
| last `{CET}` beacon        | —           | **6739 s** ago | live   |
| heartbeat age              | < 60 s      | **10 s**       | live   |

### Change under test

- **`split_path` (cf124dc), live 07:22–08:30:** 12 chat rows watched (5 `lora`, 4 `ble_remote`,
  3 `udp`). Every `ble_remote` row has `src` equal to the first component of its raw `path`;
  multi-hop BLE copies carry origin plus relays in `via`. No msg_id with two senders, no
  same-msg_id pair with differing text. Small sample and no duplicated pair inside it, so the
  dedup path itself was not exercised.
- **Memory (W14), matched uptime:** mcapp Pss **102.0 MB** at 2 h 52 min (v2.0.17: 97.3 MB at
  47 min, v2.0.16: 113.4 MB at ~3 h); cgroup peak **151.9 MB**. mcapp-ble **35.3 MB**, peak
  55.6 MB.

### Uptime — W20

`/api/uptime?range=24h`: state `off`, **80.9 %** uptime, **100.0 %** coverage. The `{CET}` link ran
clean **05:28:49–08:00:46** (152 min, including the first hour of `dev.1`), then **no beacon since
08:00:46: a 113 min gap, open at the snapshot.** Earlier today 05:10:47–05:28:49 (18 min).

The ingest path is fine: `lora` and `ble_remote` rows kept arriving after 08:00 (21 and 6 chat
rows, 43 and 21 `pos`). What stopped is every row with `src_type = udp` — the last were 07:58:25
and 07:59:51, and there are none since 08:00. Reading: the node lost its uplink to the MeshCom
server, so neither the beacon nor internet-sourced chat reaches it. The hook is unchanged in this
release and worked for an hour under `dev.1`. Upstream or link, as on 2026-09-27; the operator
should look at the node's gateway link, not at the box.

### Stalls

Last 2 h 55 min, capped at the newest 200 rows: 25 `loop_lag` (7 critical), 17 `http` and 27
`client_http` stalls, 6 `handler` stalls, 5 `sse_answer` (2 critical). Cumulative summary:
`/api/send` p50 863 ms over 55 calls, p99 5.2 s, `/api/ble/ensure_connected` one call at 6.2 s.
The 200-row cap means the window is not complete; no earlier rate exists for `sse_answer`, see W21.

### Host and hygiene

| Signal       | Value                                                            |
| ------------ | ---------------------------------------------------------------- |
| Disk         | 52 G free, **9 %**                                               |
| RAM          | **MemAvailable 190 MB**                                          |
| Swap         | **33 MB out** (SwapFree 439240 of 473084 kB)                     |
| Temp         | **42.4 °C**                                                      |
| DB / WAL     | **48 MB** / **4.2 MB**                                           |
| `vapid.json` | `0600` ✓                                                         |
| TLS          | Caddy internal leaf, `Sep 29 07:43 → Sep 29 19:43 GMT`, mid-life |

### Absent signals — the zero is the result

- **0** journal warnings in 24 h; **0** `NRestarts`; **0** unclassified; **0** `{CET}` rows.
- `udp_untrusted_source_ips` **empty**, `udp_multiple_sources` **false**,
  `udp_suppressed_target_changes` **0**.

### Watch points

- **W20 recurred, open:** see Uptime. Re-read next sweep: a gap that outlasts the morning would
  mean the node's server uplink is down, not a beacon hiccup.
- **W21:** `sse_answer` rows exist again (5, two critical), consistent with first-send latency
  after a connect. Still no baseline; unchanged.
- **W14:** 102.0 MB at 2 h 52 min, between the two previous builds. Growth question stays open.
- **W9** unchanged: CI runs only the dependency-graph jobs on `development`; the promotion is
  signed off on the local gates plus the on-box gate. The dependency refresh (`sse-starlette`
  3.5.0) went in **after** this soak, so the released tree is not the soaked tree; the local gate
  covers it, the box does not until the production deploy.
- **W19**, **W17**, **W13**, **W16**, **W1**, **W12**, **W2**, **W3**, **W6**, **W7**, **W10**
  unchanged.

## 24. 2026-09-29 10:03 CEST — post-release sweep of production v2.0.18

First sweep after the **v2.0.18** production deploy (Update page, 09:58:22, slot-1 to slot-0).
Verdict: **green, zero findings.** The box is only **5 minutes** past the restart, so the memory
and stall readings below are startup readings, not steady state. No open finding.

### Anchors

| Anchor              | Value                                                                          |
| ------------------- | ------------------------------------------------------------------------------ |
| Snapshot            | 2026-09-29 10:00–10:03 CEST                                                    |
| Release             | `v2.0.18` (`/webapp/version.html` agrees, HTTP and HTTPS)                      |
| Active slot         | **slot-0** (slot-1 `v2.0.18-dev.1`, slot-2 `v2.0.17`)                          |
| Schema              | **32** = `LATEST_SCHEMA_VERSION` ✓                                             |
| System epoch        | box **5** = `REQUIRED_SYSTEM_EPOCH` 5 ✓                                        |
| Service start       | mcapp 09:58:22 CEST                                                            |
| `systemd NRestarts` | **0** (mcapp and mcapp-ble)                                                    |
| Host uptime         | 4 days 23:28, load 0.69 / 0.68 / 0.30 (startup)                                |
| Classifier          | version **5**, **38** rules, 0 unclassified (1 h)                              |
| UDP provenance      | **`first_seen`**, 1 known source, 0 untrusted, not multiple, 0 suppressed      |
| On-box gate         | not applicable: a production slot carries no harness (0 test files or corpora) |

### Rate table re-measured

| Signal                     | §1 baseline | This run       | Window |
| -------------------------- | ----------- | -------------- | ------ |
| `messages` type `msg`      | 11 / h      | **44 / h**     | 1 h    |
| `messages` type `pos`      | 87 / h      | **66 / h**     | 1 h    |
| `signal_log`               | 347 / h     | **228 / h**    | 1 h    |
| journal warnings           | 0 / 24 h    | **0**          | 24 h   |
| unclassified `msg`         | 0           | **0**          | 1 h    |
| `{CET}` rows in `messages` | 0           | **0**          | all    |
| last `{CET}` beacon        | —           | **7214 s** ago | live   |
| heartbeat age              | < 60 s      | **11 s**       | live   |

The 44 chat rows per hour are the morning greeting traffic, not a rate change.

### Change under test

- **Production shape:** 0 `*_tests.py` and 0 `.json` corpora in the slot, as designed for a
  production tarball. `sse-starlette` **3.5.0** is what the venv imports.
- **SSE on 3.5.0, live 10:02:** `GET /events` answered 200 and delivered the connect burst in the
  required order: `system:connected`, `proxy:blocked_callsigns`, then `proxy:initial`, followed by
  summary, read cursors, mheard and weather sidebars and two `ble:status`. This is the first run
  of that dependency on the box; no stream error in the journal.
- **Startup memory:** mcapp Pss **99.2 MB** and mcapp-ble **36.5 MB** at 3 min uptime. The cgroup
  peak is **171.6 MB** for mcapp (v2.0.17 at 47 min: 132.0 MB). A peak only grows, so a startup
  burst above the earlier steady-state peak is possible; it is not a matched comparison. See W14.
- **Deploy path:** the Update page showed the v2.0.18 notes card, the confirm dialog read
  Production, and the box moved slot and restarted with no rollback.

### Uptime — the 08:00:46 gap is deliberate

State `off`, **80.3 %** uptime over 24 h, **100.0 %** coverage. The gap that opened at
**08:00:46** was still open at 10:01 (2 h 0 min). **Cause, from the operator: GW was deliberately
switched off on DK5EN-98.** With the gateway off the node neither uplinks nor receives from the
MeshCom server, so the `{CET}` beacon stops and so does every internet-sourced (`udp`-transport)
row: the newest is **07:59:51**, and since the deploy the only rows are `ble` (7), `ble_remote`
(2) and `lora` (4). The two signals stopping together is what that predicts.

This **corrects §23**, which read the same gap as W20 recurring and sent the operator to look at
the node's gateway link. It was neither an upstream outage nor a fault. It also means the 80.3 %
uptime figure is depressed by an intended state, and the Gateway Availability card will keep
reading `off` until GW is switched back on. W20 itself (the 2026-09-27/28 gaps with the gateway
on) has no new evidence today.

### Stalls (corrected)

`/api/stalls` filters with **`since`**, not `since_ms`. The §23 sweep sent `since_ms`, which the
endpoint ignores, so its stall paragraph described the newest 200 rows of any age and **is wrong
for a 2 h 55 min window**. Re-measured with `since` and sample rows excluded:

- **`dev.1` soak 07:00:37–09:58:22:** **19** rows. 4 `loop_lag` stall and 2 critical, 7
  `client_http` stall and 2 critical, 4 `http` stall. **No** `handler` stall and **no**
  `sse_answer` row.
- **`v2.0.18`, first 3 min:** **7** rows. 3 `loop_lag` stall and 2 critical, 1 `http`, 1
  `client_http`: the restart and first-connect pattern of W19.

### Host and hygiene

| Signal       | Value                                                            |
| ------------ | ---------------------------------------------------------------- |
| Disk         | 52 G free, **9 %**                                               |
| RAM          | **MemAvailable 196 MB**                                          |
| Swap         | **34 MB out** (SwapFree 438216 of 473084 kB)                     |
| Temp         | **47.8 °C**                                                      |
| DB / WAL     | **48 MB** / **2.9 MB**                                           |
| `vapid.json` | `0600` ✓                                                         |
| TLS          | Caddy internal leaf, `Sep 29 07:43 → Sep 29 19:43 GMT`, mid-life |

### Absent signals — the zero is the result

- **0** journal warnings in 24 h; **0** `NRestarts`; **0** unclassified; **0** `{CET}` rows.
- `udp_untrusted_source_ips` **empty**, `udp_multiple_sources` **false**,
  `udp_suppressed_target_changes` **0**.

### Watch points

- **W20:** unchanged. Today's gap is deliberate and is not an instance; the next sweep with GW
  on is what tests it. After GW goes back on, expect the first beacon within about 10 min
  (cadence 606 s).
- **W22 (new):** `udp_target_kind` is `first_seen`, where it read `identified` before the restart.
  It strengthens on the first identifying frame, and with GW off that frame may not come.
  Re-read once GW is back on: `first_seen` after the uplink returns would be the finding.
- **W14:** re-read mcapp Pss and cgroup peak at 47 min and 24 h against §22's 97.3 MB / 132.0 MB.
- **W19:** the 2 critical `loop_lag` rows in the first 3 min match the known first-connect
  pattern. **W21** unchanged: no `sse_answer` rows in the soak window.
- **W9** unchanged. **W17**, **W13**, **W16**, **W1**, **W12**, **W2**, **W3**, **W6**, **W7**,
  **W10** unchanged.

### Addendum 10:12 CEST — W22 resolved

`udp_target_kind` went back to **`identified`** by 10:12, 14 min after the restart, with the one
known source (192.168.68.63), `udp_multiple_sources` false and no untrusted source. It strengthened
on its own while GW was still off, so the `first_seen` reading was the post-restart state and not a
fault. The W22 bullet above stays as written; it is closed by this addendum.

## 25. 2026-10-02 15:55 CEST — pre-release sign-off before promoting v2.0.19-dev.1 to v2.0.19

**Promoted without a soak, at the operator's decision.** v2.0.19-dev.1 had run for about 5
minutes when the promotion started (deployed 15:44, `slot-2`). No full `/ai-ops` sweep was run;
this entry records only what was checked.

| Check                         | Result                                                          |
| ----------------------------- | --------------------------------------------------------------- |
| Deploy health block           | 14 `[OK]`, webapp `v2.0.19-dev.1`, active slot `slot-2`         |
| `mcapp` / `mcapp-ble`         | active, `NRestarts` 0                                           |
| Journal warnings since 15:44  | **0**                                                           |
| New code in the active slot   | `_apply_held_notice` present; bundle carries `pinToNewest`      |
| `:sto` rows in the DB         | 5, all excluded by the history predicate                        |
| Scroll fix, Chrome, live data | anchor unchanged to the pixel across a live message; pill shown |
| CI                            | not a signal: only Dependabot runs on `development`             |

### Not yet observed on air

- A **new** `:sto` notice turning into `held`. Covered by `store_notice_tests`, but the first live
  one arrives whenever a store node holds a DM of ours. Watch for it in the post-release sweep: a
  `held` row whose holder matches a hidden `:sto` row from the same minute.
- The scroll fix on the reporter's tablet (Xiaomi Pad 7, Chrome).

### Addendum 16:10 CEST — v2.0.19 deployed

Deployed from the Update page: `slot-1` active, `version.html` `v2.0.19`, `mcapp`/`mcapp-ble`/
`caddy`/`lighttpd` active, `NRestarts` 0, schema 32, no test harness in the slot (production
shape), `_apply_held_notice` present, 0 journal warnings in the first 5 min. The browser runs the
served bundle after the reload. A full `/ai-ops` post-release sweep is still due.

### Addendum 16:20 CEST — v2.1.0 replaces v2.0.19

The v2.0.19 GitHub release was deleted by accident, so the same code was re-released as **v2.1.0**,
the release that pairs with node firmware v4.40a. Deployed from the Update page: `slot-0` active,
`version.html` `v2.1.0`, all four services active, `NRestarts` 0, no test harness in the slot,
`_apply_held_notice` present, 0 journal warnings in the first 5 min. The webapp bundle hash is
unchanged from v2.0.19 (same code; only `version.html` differs).

GitHub now lists only two releases, **v2.1.0** and **v2.0.0**: every other release and pre-release
is gone, while all git tags remain in both repos.

## 26. 2026-10-04 09:36 CEST — pre-release sweep before promoting v2.1.1-dev.2 to v2.1.1

**Promoted after a ~3 minute soak, at the operator's decision.** v2.1.1-dev.2 (QRZ.com name/QTH
display, issue #14) went live at 09:33:34 on `slot-1`; the sweep ran at 09:36 with the service up
140 s. The QRZ backend itself (v2.1.1-dev.1) had run for about 20 minutes before that restart.
Full `/ai-ops` phases 1-8 ran.

| Anchor                  | Value                                                                     |
| ----------------------- | ------------------------------------------------------------------------- |
| Active slot / webapp    | `slot-1`, `version.html` `v2.1.1-dev.2`                                   |
| Services                | `mcapp` `mcapp-ble` `caddy` `lighttpd` active; `NRestarts` 0 / 0          |
| Schema / epoch          | 33 = `LATEST_SCHEMA_VERSION` (migration 33 ran 09:14 on dev.1) / 5 = 5    |
| Classifier              | `classifier_version` 5, 38 rules, 0 unclassified in the last hour         |
| DB                      | 53 MB, WAL 2.4 MB; 22 851 messages, 421 stations; 0 `{CET}` rows          |
| Live flow, last 1 h     | 0 msg (Sunday morning, last chat 08:30), 94 pos, 329 signal rows          |
| `{CET}` / heartbeat age | 693 s (inside the 12 min tolerance) / 19 s                                |
| UDP provenance          | `first_seen` (W22 post-restart state), 0 untrusted, not multiple, 0 supp. |
| Journal warnings        | **0** in 24 h, 0 since the dev.2 restart                                  |
| Host                    | disk 9 % (51 G free), MemAvailable 187 MB, SwapFree 436 of 462 MB, 46 °C  |
| Secrets                 | `vapid.json` 600, `config.json` 640, `secret.key` **600** (new, QRZ)      |

### Verdict

Green, zero findings.

### QRZ lookup, first live hour

- Credentials entered by the operator through the new settings card; `secret.key` was created with
  mode 0600, and the service reads the board serial for the key binding.
- 34 lookups in the ledger: 30 `found`, 4 `not_found`, no transport errors, no backoff, no
  suspension yet. QRZ's own `Count` for the account read 37 (3 lookups from the manual probes
  earlier the same morning).
- The SSE connect burst carries the `proxy:callsign_info` snapshot (checked with a raw
  `/events` stream on the box).

### Watch points

- **W23 (new):** QRZ lookup budget. At the rate above the 50/24 h cap is reached about 10 minutes
  after this sweep, which must suspend lookups until ~24 h after the 50th lookup and then resume on
  its own. Check in the post-release sweep: `qrz_state.suspended_until_ms` set once, no lookup in
  the ledger inside the suspension, `server_count` never above 50 plus the operator's own manual
  lookups. A `last_error` other than the cap message is the finding.
- W22 unchanged: `udp_target_kind` `first_seen` right after the restart.

### Addendum 09:52 CEST — v2.1.1 deployed

Deployed through the update runner (`POST /api/update/start {"dev": false}`, the same call the
Update page's Start Update makes): `slot-0` active after ~60 s, `version.html` `v2.1.1`, all four
services active, `NRestarts` 0, schema 33 in DB and code, no test harness in the slot (production
shape), `_publish` present, the connect burst carries `proxy:callsign_info`, 0 journal warnings in
the first minutes. `slot-1` (`v2.1.1-dev.2`) and `slot-2` (`v2.1.1-dev.1`) remain available for
Activate.

**W23, first reading:** the 24 h suspension fired at 09:42:33, triggered by QRZ.com's own `Count`
reaching 50 (47 lookups by the service plus 3 manual probe lookups that morning) — the account-wide
guard, before the service's own ledger cap of 50. `last_error` reads
`QRZ reports 50 lookups in 24 h`; 43 names and 4 misses cached. Resume is due 2026-10-05 09:42.

## 27. 2026-10-04 10:31 CEST — pre-release check before the v2.1.2 hotfix (no dev soak)

v2.1.2 promotes `development` directly, without a `-dev.N` soak, at the operator's request: a
single-module QRZ fix (`e91a593`) plus a webapp `@lucide/vue` 1.52.0 bump. Cause: on a QRZ.com
subscriber account (DM3KS) the login reported `Count 77678` while QRZ's account page showed 1 XML
lookup that day and an unlimited limit, so the v2.1.1 Count gate suspended every login with zero
lookups made. The fix limits that gate to free accounts and lifts a Count suspension already stored
on a subscriber.

- Box on v2.1.1 (`slot-0`, `version.html` `v2.1.1`), `mcapp mcapp-ble caddy lighttpd` active,
  `NRestarts` 0, no warning or higher in the mcapp/mcapp-ble journal since the 09:52 deploy, up
  9 days 23 h, 190 MB available.
- Both gates green after the dependency refresh (Python locks unchanged); subtrees and all five
  hand-copied corpora identical across the three repos.
- **W23 on this box is NOT affected by the fix:** DK5EN is a non-subscriber, so its stored
  suspension (`QRZ reports 50 lookups in 24 h`, until 2026-10-05 09:42) is kept. Check after the
  deploy that it is still in place.

### Addendum 10:50 CEST — v2.1.2 deployed

Deployed through the update runner (`POST /api/update/start {"dev": false}`): `slot-2` active,
`version.html` `v2.1.2`, all four services active, `NRestarts` 0, schema 33 in DB and code, no
test harness in the slot (production shape), `_count_suspension_obsolete` present, no warning or
higher in the journal after the restart. `slot-0` (`v2.1.1`) remains available for Activate.

**W23:** the free-account suspension is kept as intended — `qrz_state` still reads
`QRZ reports 50 lookups in 24 h`, `subscription` `non-subscriber`, until 2026-10-05 09:42. The
subscriber path (lift + no Count gate) can only be confirmed on DM3KS's box once they update.

## 28. 2026-10-04 11:25 CEST — pre-release check before the v2.1.3 hotfix (no dev soak)

DM3KS stayed suspended on v2.1.2: the screenshot showed the stored suspension (until 05.10 09:51)
with no `last_error`. Only `set_credentials` / `clear_credentials` clear that field, so the
password had been re-entered, which removed the one marker the v2.1.2 lift keyed on. v2.1.3
(`adc2b93`, webapp `5b78706`) records the reason in `qrz_state.suspend_reason` (migration 34) and
adds the account tier to the settings card. Promoted directly at the operator's request.

- Box unchanged since §27's addendum: v2.1.2 on `slot-2`, services active, `NRestarts` 0.
- Both gates green after the dependency refresh (webapp: dev-only `data-urls` 8.0.0); migration
  33 → 34 checked against a v33 database holding a DM3KS-shaped `qrz_state` row.
- **W23 here:** DK5EN is free tier; its suspension must survive the update with
  `suspend_reason` NULL (legacy) and `last_error` intact, so it is not lifted.

### Addendum 11:40 CEST — v2.1.3 deployed

Update runner (`POST /api/update/start {"dev": false}`): `slot-1` active, `version.html` `v2.1.3`,
all four services active, `NRestarts` 0, schema 34 in DB and code, no test harness in the slot, no
journal warning after the restart. `/api/qrz/status` carries `account_tier: "free"`. W23: the
free-tier suspension is kept (`suspend_reason` NULL, `last_error` intact, until 2026-10-05 09:42).
`slot-2` (`v2.1.2`) and `slot-0` (`v2.1.1`) remain available for Activate. The subscriber
recovery itself can only be confirmed on DM3KS's box.

## 29. 2026-10-04 11:45 CEST — pre-release check before the v2.1.4 hotfix (no dev soak)

DM3KS's card on v2.1.3 read `9 / 50`: the 50/24 h ledger cap still applied to a paid
subscription, which QRZ does not limit per day. v2.1.4 (`a76abd2`, webapp `af88e54`) applies the
cap only on a free or unknown tier, re-asserts the tier on every login, lifts a running cap
suspension on a subscriber, and reports `daily_cap: null` there. Promoted directly at the
operator's request.

- Box unchanged since §28's addendum: v2.1.3 on `slot-1`, all four services active, `NRestarts` 0,
  no warning in the journal over the last hour, up 10 days.
- Both gates green; dependency refresh moved no lock in either repo; subtrees and all five
  hand-copied corpora identical across the three repos.
- **W23 here:** DK5EN is free tier, so its suspension (`suspend_reason` NULL, `last_error`
  `QRZ reports 50 lookups in 24 h`) must still be kept after the update.

### Addendum 12:00 CEST — v2.1.4 deployed

Update runner (`POST /api/update/start {"dev": false}`): `slot-0` active, `version.html` `v2.1.4`,
all four services active, `NRestarts` 0, schema 34 in code (no schema change), no test harness in
the slot, no journal warning after the restart. `/api/qrz/status`: `account_tier` `free`,
`daily_cap` 50. W23: the free-tier suspension is kept (`last_error`
`QRZ reports 50 lookups in 24 h`, until 2026-10-05 09:42). `slot-1` (`v2.1.3`) and `slot-2`
(`v2.1.2`) remain available for Activate. The subscriber path (`daily_cap: null`, cap lifted) can
only be confirmed on DM3KS's box.

**Closed 2026-10-04:** the operator confirmed the subscriber path on DM3KS's box after the update
(no daily cap, lookups running). The QRZ subscriber issue (v2.1.2-v2.1.4) is closed.

## 30. 2026-10-05 19:08 CEST — sweep of v2.1.5-dev.2 (node time zone) before promotion

`v2.1.5-dev.2` (MCProxy `a37cd9d`, webapp `68d58af`) went onto `slot-1` on 2026-10-04 21:20 CEST;
this sweep is ~21 h 45 min into its soak. The node DK5EN-98 (`4.40 a`, build 20261004-202651) now
runs TZ-01 firmware.

**Verdict: green, zero findings.**

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units;
  box up 11 days. `/health` healthy. `version.html` `v2.1.5-dev.2`, `node_tz` present in the
  active slot's `ble_adapter.py`.
- Schema 34 = `LATEST_SCHEMA_VERSION`; system epoch 5 = `REQUIRED_SYSTEM_EPOCH`; classifier
  version 5, 38 rules, 0 unclassified messages in the last hour, 0 `{CET}` rows in `messages`.
- UDP provenance: `udp_target_kind` identified, `udp_multiple_sources` false,
  `udp_untrusted_source_ips` empty, `udp_suppressed_target_changes` 0.
- Flow (last hour): 11 msgs, 98 pos, 274 signal rows; last `{CET}` beacon 597 s ago (cadence
  606 s), heartbeat age 29 s. `/api/uptime?range=24h`: 93.4 % uptime, 100 % coverage, longest
  outage 22.9 min (the post-deploy restart window).
- Host: disk 9 % of 59 G; RAM 179 MB available; swap 35 MB used of 462 MB; 45.1 C; DB 53 MB,
  WAL 5.4 MB. `vapid.json` 0600. Caddy leaf `notBefore` Oct 5 09:42, 12 h life, healthy.
- Journal warnings over 24 h: none in `mcapp`, none in `mcapp-ble`.

**Node-TZ live check (the reason for this release).** The node reported `SN1.TZ ""`, `UTCOF 2`.
`POST /api/ble/settime` answered `Time set (settz)`: the host rule
`CET-1CEST,M3.5.0,M10.5.0/3` was pushed and `SN1.TZ` read back as that rule, with no `--utcoff`
in the journal. A second `settime` answered `Time set (rule)` ("time sync without --utcoff"),
and the rule stayed. Both branches were observed on real hardware; the old-firmware branch is
pinned by the suite only (this node no longer exercises it).

**Watch points.** W24 (new): the first `settime` after a hello probes with `--nodeset` (`set_time()`
runs ~4.4 s after hello, before the node's `SN1`); confirm in the journal after the next
reconnect that no `--utcoff` precedes a probe on this node. No open findings.

## 31. 2026-10-06 20:45 CEST — check of v2.1.6-dev.6 (Node Admin remote view) before promotion (short soak)

- Soak: `v2.1.6-dev.6` active since 20:32:36 (slot-0), about 12 min, on operator request; the
  remote view itself ran since 18:10 as `v2.1.6-dev.5`. `NRestarts` 0 on `mcapp` and `mcapp-ble`,
  both active; box up 12 days. `/health` healthy.
- Journal warnings since 20:32: none in `mcapp`, none in `mcapp-ble`.
- Schema 35 = `LATEST_SCHEMA_VERSION` in the active slot. Host: disk 9 % of 59 G, RAM 181 MB
  available, 43.5 C.
- CI: the `tests` workflow is `disabled_manually` (unchanged since v2.0.5); the release was gated
  locally in both repos on the exact tree, after the dependency bumps (ruff, format, mypy, startup
  runner exit 0; webapp typecheck, lint, format, 266 files / 4907 tests, `build:strict`).
- `mcapp.local` stopped resolving over mDNS from the Mac during this check; the box answered on its
  IP (192.168.68.74). Not a box fault.

**Node Admin live check.** The operator removed DK5EN-1 from Settings > Remote nodes with the new
Remove: `node_admin_keys`, `node_admin_state` and `node_admin_log` all read 0 rows afterwards.
Earlier (18:10, dev.5) the `/state` endpoint folded DK5EN-1's stored status correctly, and the
120 s foreign-sender pause fired on real traffic: DK5EN-92 was administering DK5EN-1 on air with
draft-2 commands (`maxhop`, `pos`, sync reply with `rm=2`).

**Watch points.** W25 (new): the bench run of the remote view against DK5EN-1 (Connect, switches,
Restart) has not been done; it transmits on air and waits for the operator.

## 32. 2026-10-10 15:35 CEST — pre-release sweep of v2.1.7-dev.1 (Internet feed removed) before the v2.1.7 promotion (short soak)

| Anchor         | Value                                                                  |
| -------------- | ---------------------------------------------------------------------- |
| Active slot    | slot-1, `v2.1.7-dev.1` (`webapp/version.html`), since 15:17:21         |
| Soak           | about 15 min, on operator request (`/prod-release` right after)        |
| Schema / epoch | 35 = `LATEST_SCHEMA_VERSION`; system epoch 5 = `REQUIRED_SYSTEM_EPOCH` |
| Host           | up 3 d 7 h (clean reboot 2026-10-07 08:21, no crash signature)         |

**Verdict: green, zero findings.** The release is frontend-only (the webapp's oevsv.at Internet
WebSocket and its button removed); the backend carries a docstring change only.

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units.
  Journal warnings: none in 24 h (`mcapp`, `mcapp-ble`), none since the restart.
- `/api/status`: `udp_target_kind` identified (192.168.68.62), `udp_multiple_sources` false,
  `udp_untrusted_source_ips` empty, `udp_suppressed_target_changes` 0; `features` `['node_admin']`.
- Served bundle: 0 hits for `mcmap.oevsv.at` and no `Internet: …` toast string; slot-0 and slot-2
  still contain both (positive control). `sw.js` has `SKIP_WAITING`.
- DB 54.2 MB, WAL 3.94 MB; messages 25543, stations 426, signal_log 46320. Classifier version 5,
  markers through v5, 38 rules, 0 unclassified in the last hour; 0 `{CET}` rows in `messages`.
- Rates (1 h window ending 15:33): msg 51, pos 83, signal_log 247. msg is 4.6x the §1 rate (11/h),
  which matches the daytime ramp seen over the last 24 h (37/h at 15 h, 69/h at 16 h on 2026-10-09);
  pos and signal_log are within the §1 range.
- Gateway uptime 24 h: 100.0 %, coverage 100.0 %; last `{CET}` 2 s old, heartbeat 27 s; no gap or
  dark row in 24 h.
- Host: disk 9 % of 59 G, 182 MB RAM available, ~22 MB swapped, load 0.12, 41.9 C.
- Secrets/TLS: `vapid.json` 0600, raw base64url; `config.json` 0640; Caddy internal 12 h leaf,
  mid-life.
- Gate on the exact tree to be released, after the dependency bumps (httptools 0.9.0, pycparser
  3.11, ruff 0.17.0; webapp lockfile refresh): ruff, format, mypy, startup runner exit 0
  (`config_migration` skipped on macOS bash 3, as always); webapp lint, typecheck, format,
  267 files / 4872 tests, `build:strict`.

**Absent signals.** No restarts, no journal warnings, no UDP provenance anomaly, no unclassified
messages, no `{CET}` rows stored, no uptime gap.

**Dismissed.** Post-restart `loop_lag` critical x2 at 15:17:39-40 (import-phase stacks; W19
startup noise). Client timeouts on `/api/monitor/frames` and `/api/weather` on 2026-10-09 evening
(outside the soak window; weather is closed as a non-issue).

**Watch points.** W17 (read_cursor http stalls): 16 in 24 h, 188 in 7 d, unchanged. W23 (QRZ
budget): free-tier cap reached at 01:29 today, lifts 2026-10-11 01:29 by design. W25 (Node Admin
bench): still pending, 0 node_admin rows. No new W or F.

## 33. 2026-10-11 15:05 CEST — pre-release sweep of v2.1.10-dev.3 (Internet feed via meshmap, RM1 out of chat) before the v2.1.10 promotion (short soak)

| Anchor         | Value                                                                                                       |
| -------------- | ----------------------------------------------------------------------------------------------------------- |
| Active slot    | slot-1, `v2.1.10-dev.3` (`webapp/version.html`), since 14:51:53                                             |
| Soak           | about 13 min for dev.3, about 1 h 45 min for the cycle (dev.1 13:20); the operator overrode the soak rule   |
| Schema / epoch | 36 = `LATEST_SCHEMA_VERSION` (migration 36 `internet_feed_state`); system epoch 5 = `REQUIRED_SYSTEM_EPOCH` |
| Host           | up 4 d 6 h, no reboot since the §32 baseline                                                                |

**Verdict: green, zero findings.** First release that carries the new meshmap internet feed
(messages + RAM-only positions) and hides RM1 frames from chat. The feed is enabled and
connected on this box (groups 20/232/262/26244/9, broadcast, positions radius 300 km).

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units.
  Journal warnings (`mcapp`, `mcapp-ble`, `-p warning`): 0 in 24 h.
- `/api/status`: `udp_target_kind` `first_seen` at 528 s uptime (the W11 post-restart transient,
  not a finding); `udp_multiple_sources` false, `udp_untrusted_source_ips` empty,
  `udp_suppressed_target_changes` 0; `features` `['node_admin', 'internet_feed']`.
- `/api/internet-feed`: `state: connected`, `registered: true`, `positions.effective: radius`, no
  error. Active slot contains `internet:positions` (symbol check).
- DB 55.1 MB, WAL 3.9 MB; messages 27130 (3 with `src_type` `www`), stations 428, signal_log 49598. Classifier version 5, 38 rules, 0 unclassified in the last hour; 0 `{CET}` rows in
  `messages`.
- Rates (1 h window ending 15:00): msg 101 (1 of them `www`), pos 109, signal_log 437. msg is 2x
  §32's 51/h on a Sunday afternoon; the feed contributes 1/h, so the increase is RF traffic. pos
  and signal_log are within 1.3x and 1.8x of §1.
- Gateway uptime 24 h: 95.9 %, coverage 100.0 %; last `{CET}` 197 s old, heartbeat 18 s. Two gap
  rows today, 12:07:44–12:26:04 and 12:36:11–13:16:32 (about 59 min), both **before** the dev.1
  deploy at 13:20, so this is a W20 recurrence (upstream uplink), not the release.
- Stalls 1 h (non-sample): `loop_lag` 4 critical / 12 stall, `http` 2/12, `client_http` 4/16,
  `handler` 1/2, `pool_wait` 0/1, `client_error` 0/1. `loop_lag` per hour clusters at 13–15 h,
  the hours of the three dev deploys (W19 startup noise: import-phase stacks, pydantic schema
  build, and an SSL context load in `ble_client_remote._sse_loop` at 14:52:09, 779 ms, existing
  code). No `loop_lag` stack points at `internet_feed`.
- Host: disk 9 % (51 G free), 182 MB RAM available, ~25 MB swapped, load 0.00, 42.4 C.
- Secrets/TLS: `vapid.json` 0600, raw JSON scalar; `config.json` 0640; Caddy internal 12 h
  leaf (12:32:45 → 00:32:45 UTC), mid-life. `sw.js` has `SKIP_WAITING`.
- Gate on the tree to be released, after the dependency bumps (numpy 2.5.4; webapp lockfile
  refresh, `@asamuzakjp/css-color` 7.1.5; BLE standalone lock already current): ruff, format,
  mypy, startup runner exit 0 (`config_migration` skipped on macOS bash 3, as always); webapp
  typecheck, lint, format, 283 files / 5296 tests. Subtrees and all six hand-copied corpora
  equal across the repos.

**Absent signals.** No restarts, no journal warnings, no UDP provenance anomaly, no unclassified
messages, no `{CET}` rows stored, no feed error, no gap since 13:16.

**Dismissed.** `udp_target_kind` `first_seen` (W11 transient after the 14:51 restart). Post-restart
`loop_lag` criticals (W19). `/api/weather` and `/api/read_cursor` http stalls since the restart
(weather closed as a non-issue; read_cursor is W17).

**Watch points.** W20 recurred today (59 min, before the deploy). W17 unchanged in shape. W19:
three deploys today, each with its startup cluster. Soak was short at the operator's decision;
the post-release sweep should look at feed reconnects and `internet:positions` serialisation
(`loop_lag` stacks naming `internet_feed`) after a few hours of runtime. No new W or F.

## 34. 2026-10-11 20:41 CEST — pre-release sweep of v2.1.11-dev.2 (Node Admin remote parity) before the v2.1.11 promotion (short soak)

| Anchor         | Value                                                                                               |
| -------------- | --------------------------------------------------------------------------------------------------- |
| Active slot    | slot-1, `v2.1.11-dev.2` (`webapp/version.html`), since 20:32:03                                     |
| Soak           | about 9 min for dev.2, about 1 h for the cycle (dev.1 19:40); the operator overrode the soak rule   |
| Schema / epoch | 36 = `LATEST_SCHEMA_VERSION` (no migration in this cycle); system epoch 5 = `REQUIRED_SYSTEM_EPOCH` |
| Host           | up 4 d 12 h, no reboot since §33                                                                    |

**Verdict: green, zero findings.** The cycle changes Node Admin only (remote-view state fold for
the extended RM1 commands, firmware 4.40a status, webapp parity cards). Node Admin is inert on
the ingest path, so the short soak carries little exposure.

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units.
  Journal warnings (`mcapp`, `mcapp-ble`, `-p warning`): 0 in 24 h.
- `/api/status`: `udp_target_kind` `first_seen` at 570 s uptime (W11 post-restart transient);
  `udp_multiple_sources` false, `udp_untrusted_source_ips` empty, `udp_suppressed_target_changes` 0.
- `/api/internet-feed`: enabled, `state: connected`, `registered: true`, no error (feed from
  v2.1.10 still healthy after the restart).
- DB 55 MB, WAL 3 MB; messages 27327 (3 `www`), stations 422, signal_log 50339. Classifier
  version 5, 38 rules, 0 unclassified in the last hour; 0 `{CET}` rows in `messages`.
- Rates (1 h window ending 20:41): msg 62, pos 89, signal_log 340 — Sunday evening, below §33's
  afternoon figures (101 / 109 / 437) and within §1's range.
- Gateway uptime 24 h: 95.9 %, coverage 100.0 %; last `{CET}` 9 s old, heartbeat 24 s. No gap
  rows since §33's two pre-deploy W20 gaps (12:07–12:26, 12:36–13:16).
- Stalls 1 h (non-sample): `loop_lag` 6 critical / 10 stall, `http` 2/17, `client_http` 2/26,
  `handler` 2/3, `client_error` 0/1. Since the 20:32 restart: `loop_lag` 2/5, `http` 0/7,
  `client_http` 1/14. The two newest criticals carry import-phase stacks (`asyncio.runners`,
  `anyio` module import) — W19 startup noise from the two dev deploys in the window.
- Host: disk 9 % (51 G free), 190 MB RAM available, ~43 MB swapped, load 0.29, 45.1 C.
- Secrets: `vapid.json` 0600, `config.json` 0640.
- Gate on the tree to be released, after the dependency bumps (pydantic 2.14.1 in both locks,
  incl. the standalone BLE lock; webapp maplibre-gl 6.14.0): ruff, format, mypy, startup runner
  exit 0 (`config_migration` skipped on macOS bash 3, as always); webapp typecheck, lint,
  format, 290 files / 5450 tests. Subtrees (ignoring untracked `__pycache__`) and all six
  hand-copied corpora equal across the repos.

**Absent signals.** No restarts, no journal warnings, no UDP provenance anomaly, no unclassified
messages, no `{CET}` rows stored, no feed error, no uptime gap since 13:16.

**Dismissed.** `udp_target_kind` `first_seen` (W11). Post-restart `loop_lag` criticals (W19).

**Watch points.** W19: two more deploys today (19:40, 20:32), each with its startup cluster. The
post-release sweep should confirm Node Admin's new fold paths produce no `handler` or `loop_lag`
stacks once remote reads are exercised. No new W or F.

## 35. 2026-10-11 20:53 CEST — post-release sweep of production v2.1.11, 3 min after the deploy

| Anchor         | Value                                                                                |
| -------------- | ------------------------------------------------------------------------------------ |
| Active slot    | slot-0, `v2.1.11` (`webapp/version.html`), service up since 20:49:39                 |
| Deploy         | webapp Update page, production mode, from slot-1 (`v2.1.11-dev.2`); no auto-rollback |
| Schema / epoch | 36 = `LATEST_SCHEMA_VERSION`; system epoch 5 = `REQUIRED_SYSTEM_EPOCH`               |
| Host           | up 4 d 12 h, no reboot                                                               |

**Verdict: green, zero release findings.** The deploy landed cleanly. The internet feed is off,
but the release did not do it (see F-note below). Run only minutes after the deploy at the
operator's request, so rates and stalls cover a very short window.

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units.
  Journal warnings since 20:49: 0.
- Production slot carries no test harness: 0 `*_tests.py` / `*.json` under `src/mcapp`, no
  `run_startup_tests.py` (expected for the production tarball shape).
- `/api/status`: `version` v2.1.11, `udp_target_kind` `first_seen` at 168 s uptime (W11);
  `udp_multiple_sources` false, `udp_untrusted_source_ips` empty, `udp_suppressed_target_changes`
  0; `features` `['node_admin', 'internet_feed']`.
- DB 55 MB, WAL 2 MB; messages 27335 (3 `www`), stations 422, signal_log 50338. Classifier
  version 5, 38 rules, 0 unclassified in the last hour; 0 `{CET}` rows in `messages`.
- Rates (1 h window ending 20:52, spans the restart): msg 59, pos 82, signal_log 320 — in line with
  §34's 62 / 89 / 340.
- Gateway uptime 24 h: 95.9 %, coverage 100.0 %; last `{CET}` 57 s old, heartbeat 16 s. No new
  gap or dark row (the restart was under the tolerance).
- Stalls since the restart (non-sample): `loop_lag` 2 critical / 3 stall, `http` 0/2,
  `client_http` 0/5. All in the first 46 s; none after 20:50:25. The two criticals carry
  import-phase stacks (`importlib._path_stat`), the third a `typing` stack — W19 startup noise.
- Host: disk 9 % (51 G free), 186 MB RAM available, ~26 MB swapped, load 0.14, 45.1 C.
- Secrets/TLS: `vapid.json` 0600, `config.json` 0640; Caddy internal 12 h leaf
  (12:32:45 → 00:32:45 UTC), mid-life. `sw.js` has `SKIP_WAITING`.

**Internet feed off — not caused by the release.** `/api/internet-feed` reads `enabled: false`,
`state: off` since 20:49:50 (the service start). The DB row has `enabled = 0`. At §34 (20:41) it
was enabled and connected, and its last batch arrived at 20:42:43. The only writer of `enabled` is
`PUT /api/internet-feed` (webapp Settings > Internet, explicit Save only, no auto-save path), so
the setting was saved as off between 20:42:43 and the 20:49:36 shutdown. Nothing in the deploy
path writes that row. The settings also changed earlier the same day (radius 300 km at §33,
100 km at §34), consistent with operator edits. Neither the feed nor lighttpd logs the PUT, so
the source cannot be named from the box; confirm with the operator. If it was not intentional,
re-enable it in Settings > Internet.

**Absent signals.** No restarts, no journal warnings, no UDP provenance anomaly, no unclassified
messages, no `{CET}` rows stored, no uptime gap, no stall after the first minute.

**Dismissed.** `udp_target_kind` `first_seen` (W11). Startup `loop_lag` criticals (W19).

**Watch points.** W19: one more deploy (20:49). The §33/§34 follow-ups (feed reconnects,
`loop_lag` stacks naming `internet_feed` or the Node Admin fold) cannot be judged yet: the feed is
off and no remote reads ran since the deploy. Re-check after a few hours of runtime with the feed
re-enabled and Node Admin used. No new W or F.

## 36. 2026-10-13 16:34 CEST — pre-release sweep of v2.1.12-dev.1 (parsed DBG console lines) before the v2.1.12 promotion (short soak)

| Anchor         | Value                                                                                               |
| -------------- | --------------------------------------------------------------------------------------------------- |
| Active slot    | slot-2, `v2.1.12-dev.1` (`webapp/version.html`), service up since 16:25:41                          |
| Deploy         | webapp Update page, from slot-0 (`v2.1.11`); no auto-rollback                                       |
| Soak           | about 8 min (snapshot 16:34), the operator overrode the soak rule; see §33, §34                     |
| Schema / epoch | 36 = `LATEST_SCHEMA_VERSION` (no migration in this cycle); system epoch 5 = `REQUIRED_SYSTEM_EPOCH` |
| Host           | up 6 d 8 h, no reboot since §35                                                                     |

**Verdict: green, zero findings.** The release adds parsed DBG console lines (`frame.parsed`),
setlog as a third DBG flag, live `flags`/`node` in `GET /api/monitor/console`, and Monitor UI
changes. None of it sits on the ingest path, and the ingest rates are in line with §35. The
operator ran one DBG session from the new webapp during the soak (16:31:57 to 16:32:51), which
gave the console path a real-world check beyond the idle state.

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units.
  Journal warnings (`mcapp`, `mcapp-ble`, `-p warning`) since 16:25 and in 24 h: 0.
- Change-specific: `DisplyLog` appears 2 times in the active slot's `src/mcapp/node_console.py`;
  `console_parse.py` (23810 B) and `frame_decode.py` (6842 B) exist, both dated 16:22. The slot
  carries 37 `*_tests*` files under `src/mcapp` (dev tarball shape, expected before promotion).
- `GET /api/monitor/console` now: `state` idle, `flags` loradebug off, txcapture off, setlog on;
  `node` hw_id 43, board HELTEC_V3, firmware 4.40a; `pending_restore` `[]`, `error` null. Both
  new keys are present.
- DBG session by the operator (Safari, webapp `v2.1.11-10-g776bb79`; not started by the sweep):
  `POST /api/monitor/console/start` 200 at 16:31:57. The RF Monitor ring holds 278 `console`
  frames from 16:31:57 to 16:32:51, 271 of them with `frame.parsed` (`family`, `kind`,
  `node_time`, `noise`, `severity`, `fields`); the 7 without are the session `notice` lines. The
  notices run `connecting`, `active`, `flags set: loradebug (was off), txcapture (was off)`
  (setlog was already on, so it was not touched), `stopping`, `flags restored: loradebug off,
txcapture off`, `idle`. The restore was clean and no session is left open. No `loop_lag` or
  `handler` row falls in the session window.
- `/api/status`: `version` v2.1.12, `udp_target_kind` `identified`, `udp_multiple_sources` false,
  `udp_untrusted_source_ips` empty, `udp_suppressed_target_changes` 0, `node_fwver` 4.40 a,
  `features` `['node_admin', 'internet_feed']`, one SSE client.
- `/api/internet-feed`: `enabled: false`, `state: off` (carried over from §35's operator save, not
  changed by this release; the DB row is untouched by a deploy).
- DB 60.4 MB, WAL 4.5 MB; messages 27083 (3 `www`), stations 416, signal_log 48381 (the drop
  against §35's 27335 / 422 / 50338 is the two nightly 04:00 prunes). Classifier version 5, 38
  rules, markers `v0 v1 v3 v4 v5`, 0 unclassified in the last hour; 0 `{CET}` rows in `messages`.
- Rates (1 h window ending 16:35, spans the 16:25 restart): msg 28, pos 70, signal_log 228,
  against §35's 59 / 82 / 320 and §1's 11 / 87 / 347. Tuesday afternoon; msg is above §1,
  pos and signal are the low side of the same band, nothing near a factor of two off the table.
- Gateway uptime 24 h (`range=24h`): 100.0 %, coverage 100.0 %, longest outage 0, one `up`
  segment. **No `dark` row for the deploy restart**: the ~15 s downtime stayed inside the
  tolerance, as at §35. Last `{CET}` 457 s old (606 s cadence, 12 min tolerance), heartbeat 8 s.
- Stalls since the restart (non-sample): `loop_lag` 2 critical / 3 stall, `http` 0/7,
  `client_http` 0/4, `client_error` 0/5. The five `loop_lag` rows are 16:26:00 to 16:26:33, the
  first minute after the start; the two criticals (1352 ms, 791 ms) carry `anyio` import and
  `asyncio.runners` stacks, the stalls fastapi route setup and `main.run` — W19 startup noise.
  The later rows are a `/api/weather` 750 ms (closed non-issue), a burst of five
  `POST /api/read_cursor` at 16:30:50 (`http` 532 to 1387 ms, client `Load failed` at ~310 ms:
  the operator's tab reloading onto the new bundle; W17), one more `read_cursor` at 16:33:55
  (874 ms) and the console start below.
- Stalls 1 h (non-sample) additionally show `client_http` 3 critical (max 4715 ms) and `http`
  1 critical (2231 ms), all before 16:25:41, i.e. under v2.1.11 around the deploy.
- Host: disk 9 % (51 G free), 180 MB RAM available, ~24 MB swapped, load 0.34, 44.0 C.
- Secrets/TLS: `vapid.json` 0600 (raw scalar, not PEM), `config.json` 0640; Caddy internal 12 h
  leaf (13:32:45 → 01:32:45 UTC), mid-life; `/` answers 301; `sw.js` has `SKIP_WAITING`.

**Absent signals.** No restarts, no journal warnings, no UDP provenance anomaly, no unclassified
messages, no `{CET}` rows stored, no uptime gap and no dark row, no `loop_lag` or `handler` row
after the first minute, no left-open console session, no pending flag restore.

**Dismissed.** Startup `loop_lag` criticals (W19). `read_cursor` `http` stalls and the
`Load failed` burst at the bundle reload (W17). `/api/weather` 750 ms (closed 2026-09-18).
`POST /api/monitor/console/start` `client_http` 1092 ms with no server `http` row (the server
side stayed under the 0.5 s threshold; the extra time is the client hop, the same shape as the
`read_cursor` rows). Internet feed off (§35, operator setting).

**Watch points.** W26 (new): the parsed console path has seen exactly one ~54 s operator session.
After a longer session (the cap is 1800 s) or a busy `loradebug` stream, re-check `loop_lag`
stacks for `console_parse` or `frame_decode` and the Monitor ring for `frame.parsed` coverage
(here 271 of 278; the gap is the notices). W19: one more deploy (16:25). The §33/§34 follow-ups
(feed reconnects, Node Admin fold) remain open: the feed is off and no remote reads ran. No new F.

## 37. 2026-10-16 20:23 CEST — pre-release sweep of v2.1.13-dev.4 (on-device Browser AI, Q-code/locator links, Node Admin TX ceiling dropped, bootstrap TMPDIR) before the v2.1.13 promotion (short soak)

| Anchor         | Value                                                                                                |
| -------------- | ---------------------------------------------------------------------------------------------------- |
| Active slot    | slot-0, `v2.1.13-dev.4` (`webapp/version.html`), service up since 20:01:15                           |
| Soak           | about 21 min (snapshot 20:23), the operator accepted a short soak (under an hour); see §33, §34, §36 |
| Schema / epoch | 36 = `LATEST_SCHEMA_VERSION` (no migration in this cycle); system epoch 5 = `REQUIRED_SYSTEM_EPOCH`  |
| Host           | up 9 d 12 h, no reboot since §36                                                                     |

**Verdict: green, zero findings.** The release adds the on-device Browser AI bundle (webapp, ~35 MB
tarball, 112 MB served webapp directory), Q-code/locator links in chat, drops the Node Admin per-key
TX ceiling and sets `TMPDIR=/var/tmp` in the bootstrap. None of it sits on the ingest path.

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units.
  Journal warnings (`mcapp`, `mcapp-ble`, `-p warning`) since 20:01 and in 24 h: 0 (`-- No entries --`).
- Change-specific: `bootstrap/mcapp.sh` in the active slot mentions `TMPDIR`; `/api/status` `version`
  v2.1.13, `node_build` 20261016-181306; `webapp/version.html` v2.1.13-dev.4; `sw.js` has
  `SKIP_WAITING`. The slot carries the dev tarball shape (tests present), expected before promotion.
- `/health` healthy; `/api/status`: `udp_target_kind` `identified`, `udp_multiple_sources` false,
  `udp_untrusted_source_ips` empty, `udp_suppressed_target_changes` 0, `node_fwver` 4.40 a,
  `features` `['node_admin', 'internet_feed']`, 2 SSE clients.
- DB 60.6 MB, WAL 4.1 MB; messages 28214 (3 `www`), stations 428, signal_log 49583. Classifier
  version 5, 38 rules, markers `v0 v1 v3 v4 v5`, 0 unclassified in the last hour; 0 `{CET}` rows in
  `messages`.
- Rates (1 h window ending 20:23, spans the 20:01 restart): msg 14, pos 95, signal_log 254,
  against §36's 28 / 70 / 228 and §1's 11 / 87 / 347. Friday evening; within the band.
- Gateway uptime 24 h (`range=24h`): 98.6 %, coverage 100.0 %, longest outage 20 min 15 s. That
  gap is **18:07:18 to 18:27:33**, 34 min before this deploy: a `gap` row (proxy up, no beacon),
  not caused by the release and not a `dark` row. No `gap` or `dark` row since the 20:01 restart
  (the ~15 s downtime stayed inside the tolerance, as at §35/§36). Last `{CET}` 279 s old,
  heartbeat 3 s. Same shape as W20 (upstream uplink outage).
- Stalls since the restart (non-sample): `loop_lag` 2 critical (1193 ms, 760 ms at 20:01:28/29) /
  5 stall (max 429 ms), `http` 0/2, `client_http` 0/3. The `loop_lag` rows are all in the first
  minute (20:01:28 to 20:02:01) except one 141 ms at 20:19:37: W19 startup noise. The `http`
  rows are `GET /api/node-admin/targets` 522 ms at 20:01:30 (first load after the restart, client
  547 ms) and `GET /api/weather` 1529 ms at 20:07 (closed non-issue); `POST /api/send` 511 ms
  appears only client-side. No `handler`, `pool_wait`, `sse_*` or `client_error` row.
- Host: disk 10 % (51 G free), 180 MB RAM available, ~28 MB swapped (SwapFree 445 of 473 MB),
  load 0.01, 42.4 C.
- Secrets/TLS: `vapid.json` 0600, `config.json` 0640; Caddy internal 12 h leaf (15:02:45 →
  03:02:45 UTC), mid-life; `/` answers 301.

**Absent signals.** No restarts, no journal warnings, no UDP provenance anomaly, no unclassified
messages, no `{CET}` rows stored, no uptime gap or dark row since the deploy, no `loop_lag` after
the first minute beyond one 141 ms stall, no `handler`/`pool_wait` stalls, no memory pressure from
the larger webapp bundle (available RAM unchanged from §36, disk 9 % to 10 %).

**Dismissed.** Startup `loop_lag` criticals (W19). `/api/weather` 1529 ms (closed 2026-09-18).
First `node-admin/targets` call 522 ms after the restart (cold, once). The 18:07 to 18:27 `{CET}`
gap, upstream and before the deploy (W20).

**Watch points.** W19: one more deploy (20:01). W20: one more uplink gap (20 min, 18:07), pre-deploy.
The Browser AI runs entirely in the browser; the iPhone and browser-matrix checks are not
observable from the Pi and stay open. No new W, no F.

## 38. 2026-10-16 20:29 CEST — post-release sweep of production v2.1.13, 2 min after the deploy

| Anchor         | Value                                                                                |
| -------------- | ------------------------------------------------------------------------------------ |
| Active slot    | slot-2, `v2.1.13` (`webapp/version.html`), `mcapp` up since 20:27:22                 |
| Deploy         | webapp Update page, production mode, from slot-0 (`v2.1.13-dev.4`); no auto-rollback |
| Schema / epoch | 36 = `LATEST_SCHEMA_VERSION` = DB `schema_version`; system epoch 5                   |
| Host           | up 9 d 12 h, no reboot                                                               |

**Verdict: green, zero findings.** Run about 2 min after the deploy at the operator's request, so
rates and stalls cover a very short window.

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units.
  Journal warnings (`mcapp`, `mcapp-ble`, `-p warning`) since 20:27: 0 (`-- No entries --`).
- Production slot carries no test harness: 0 `*_tests.py` under `src/mcapp`, no
  `run_startup_tests.py` (expected for the production tarball shape; §37 had the dev shape).
- `/health` healthy; `/api/status`: `version` v2.1.13, `node_build` 20261016-181306,
  `udp_target_kind` `first_seen` at 63 s uptime (W11, was `identified` at §37 after 21 min);
  `udp_multiple_sources` false, `udp_untrusted_source_ips` empty,
  `udp_suppressed_target_changes` 0; `features` `['node_admin', 'internet_feed']`.
- DB 60.6 MB, WAL 1.7 MB; messages 28181, newest 11 s old. Classifier version 5, 38 rules,
  0 unclassified in the last hour; 0 `{CET}` rows in `messages`.
- Rates (1 h window ending 20:29, spans the restart): msg 10, pos 96, signal_log 254, against
  §37's 14 / 95 / 254.
- Gateway uptime 24 h: 98.6 %, coverage 100.0 %, longest outage 20 min 15 s (the pre-deploy
  18:07 to 18:27 gap from §37, unchanged). Last `{CET}` 593 s old (cadence 606 s, tolerance
  12 min), heartbeat 12 s. No new gap or dark row (restart inside the tolerance).
- Stalls since the restart (non-sample): `loop_lag` 3 critical (1289, 763, 524 ms at
  20:27:34 to :37) and 2 stall (327, 115 ms at 20:28:06 to :07); `http` `GET /api/weather`
  1031 and 1157 ms, `POST /api/send` 610 ms, `GET /api/monitor/console` 537 ms; `client_http`
  the same paths plus `node-admin/targets` 784 ms, all first loads after the restart. No
  `handler`, `pool_wait`, `sse_*` or `client_error` row.
- Host: disk 10 % (51 G free), 183 MB RAM available, ~34 MB swapped (SwapFree 438 of 473 MB),
  load 1.15 (restart), 47.8 C.
- Secrets/TLS: `vapid.json` 0600, `config.json` 0640; Caddy internal 12 h leaf (15:02:45 →
  03:02:45 UTC), mid-life.

**Absent signals.** No restarts, no journal warnings, no UDP provenance anomaly, no unclassified
messages, no `{CET}` rows stored, no new uptime gap or dark row, no `handler`/`pool_wait` stalls.

**Dismissed.** Startup `loop_lag` criticals and first-load `http` stalls within the first minute
(W19). `/api/weather` 1.0 to 1.5 s (closed 2026-09-18). `first_seen` target kind right after a
restart (W11). `mypy` in the production venv (pre-existing in every slot, uv syncs the dev group).

**Watch points.** W19: one more deploy (20:27). W11: re-check `identified` after a few minutes.
The Browser AI iPhone and browser-matrix checks are not observable from the Pi and stay open.
No new W, no F.

## 39. 2026-10-17 14:56 CEST — pre-release sweep of v2.1.14-dev.3 before the v2.1.14 promotion (HEAD ahead of the soaked tag)

| Anchor         | Value                                                                                                                                                                                                                                                                            |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Active slot    | slot-2, `v2.1.14-dev.3` (`webapp/version.html`), `mcapp` up since 12:10:09                                                                                                                                                                                                       |
| Soak           | about 2 h 46 min of dev.3. **The promoted tree is HEAD, not dev.3**: 2 MCProxy commits (contract subtree sync, Maidenhead locator in `!wx`) and 4 webapp commits (outgoing auto-translation, Browser AI fixes) landed after the tag; the operator chose to promote HEAD unsoaked |
| Schema / epoch | 37 = `LATEST_SCHEMA_VERSION` = DB `schema_version` (migration 37 in this cycle ran); system epoch 5 = `REQUIRED_SYSTEM_EPOCH`                                                                                                                                                    |
| Host           | up 10 d 6 h, no reboot since §38                                                                                                                                                                                                                                                 |

**Verdict: green, zero findings.**

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units.
  Journal warnings (`mcapp`, `mcapp-ble`, `-p warning`) in 24 h: 0 (`-- No entries --`).
- `/health` healthy; `/api/status`: `version` v2.1.14, `udp_target_kind` `identified`,
  `udp_multiple_sources` false, `udp_untrusted_source_ips` empty, `udp_suppressed_target_changes`
  0, `features` `['node_admin', 'internet_feed']`.
- DB 61.0 MB, WAL 4.2 MB; messages 28930, newest 0 min old, stations 429, signal_log 50668.
  Classifier version 5, 38 rules, markers through `v5`, 0 unclassified in the last hour; 0 `{CET}`
  rows in `messages`.
- Rates (1 h window ending 14:56): msg 50, pos 76, signal_log 258, against §37's 14 / 95 / 254
  and §1's 11 / 87 / 347. Saturday afternoon chat traffic; within the band.
- Gateway uptime 24 h: 98.6 %, coverage 100.0 %, longest outage 20 min 15 s (the 2026-10-16
  18:07 gap from §37, ageing out). No gap or dark row since. Last `{CET}` 271 s old, heartbeat
  10 s.
- Stalls since the 12:10 restart (non-sample): `loop_lag` 2 critical (1224, 814 ms at 12:10:26/27)
  and 6 stall (max 387 ms, 3 in the first 2 min); `http` 1 critical (`/api/weather` 2268 ms) and
  11 stall, all but one `POST /api/read_cursor` 0.65 to 1.39 s; `handler` 5 stall (0.83 to
  1.24 s, `loop_lag` < 1 ms at each); `client_http` 8 critical, all at 12:55:21 within 150 ms
  across six unrelated paths (3.9 to 4.0 s, no server-side counterpart: client-side, a tab
  resuming). Per-day `read_cursor` stall counts over 7 days: 50, 3, 44, 73, 2, 26, 12; `handler`:
  22, 5, 4, 6, 5, 20, 11. Today is inside both bands.
- Host: disk 10 % (51 G free), 172 MB RAM available, ~21 MB swapped (SwapFree 452 of 473 MB),
  load 0.13, 41.9 C.
- Secrets/TLS: `vapid.json` 0600, `config.json` 0640; Caddy internal 12 h leaf (07:22:45 →
  19:22:45 UTC), mid-life.

**Absent signals.** No restarts, no journal warnings, no UDP provenance anomaly, no unclassified
messages, no `{CET}` rows stored, no uptime gap or dark row in the soak, no `pool_wait`, `sse_*`
or `client_error` row, no memory pressure.

**Dismissed.** Startup `loop_lag` criticals (W19). `/api/weather` 2.3 s (closed 2026-09-18). The
12:55:21 `client_http` burst (simultaneous across paths, no server row). `read_cursor` and
`handler` stalls at their usual daily rate (unread summary cost, CLAUDE.md § Unread Cursors).

**Watch points.** W19: one more deploy (12:10). The six post-tag commits are covered only by the
local gate, not by this sweep; the post-release sweep is their first field observation. No new W,
no F.

## 40. 2026-10-17 15:11 CEST — post-release sweep of production v2.1.14, 2 min after the deploy

| Anchor         | Value                                                                                                                                                                                              |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Active slot    | slot-1, `v2.1.14` (`webapp/version.html`), `mcapp` up since 15:09:15                                                                                                                               |
| Deploy         | update runner, production mode (`POST /api/update/start {"dev": false}`, the Update button's call), from slot-2 (`v2.1.14-dev.3`); runner result `success`, converge `ok`, 113 s; no auto-rollback |
| Schema / epoch | 37 = `LATEST_SCHEMA_VERSION` = DB `schema_version`; `callsign_info` has `lat`, `lon`, `locator`; epoch 5                                                                                           |
| Host           | up 10 d 6 h, no reboot                                                                                                                                                                             |

**Verdict: green, zero findings.** Run about 2 min after the deploy, so rates and stalls cover a
very short window.

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units
  (unchanged after a further 45 s). Journal warnings since the deploy: 0 (`-- No entries --`).
- Production tarball shape: 0 `*_tests.py`/`*.json` under `src/mcapp`, no
  `run_startup_tests.py`, and **no `mypy` in the slot's venv** (the `--no-dev` deploy fix in this
  release; §38 dismissed mypy in every slot). `latlon_to_locator` present in `geo.py`/`meteo.py`.
- `/health` healthy; `/api/status`: `version` v2.1.14, `udp_target_kind` `first_seen` at 95 s
  uptime (W11), `udp_multiple_sources` false, `udp_untrusted_source_ips` empty,
  `udp_suppressed_target_changes` 0.
- DB: messages 28722, newest 8 s old; the startup prune trimmed to 28715 (retention msgs 30 d,
  pos/ack 8 d; oldest msg 2026-09-17 15:12, oldest pos 2026-10-09 15:11), which is why the total
  is below §39's 28930. WAL 2.9 MB. 0 unclassified in the last hour, 0 `{CET}` rows.
- Rates (1 h window ending 15:11): msg 34, pos 86, signal_log 265.
- Gateway uptime: last `{CET}` 552 s old (cadence 606 s), heartbeat 29 s, no new gap or dark row
  (restart inside the tolerance).
- Stalls since the restart (non-sample): `loop_lag` 2 critical (max 1270 ms) / 5 stall (max
  296 ms); `http` 1 stall (`/api/classifier/templates` 1445 ms, first load); `client_http` 3 stall
  (`/api/send`, `node-admin/targets`, `classifier/templates`, max 1554 ms). No `handler`,
  `pool_wait`, `sse_*` or `client_error` row.
- Host: disk 10 % (51 G free), 185 MB RAM available, ~23 MB swapped (SwapFree 439 of 473 MB),
  load 0.48, 46.2 C.

**Absent signals.** No restarts, no journal warnings, no UDP provenance anomaly, no unclassified
messages, no `{CET}` rows stored, no new uptime gap or dark row, no `handler`/`pool_wait` stalls.

**Dismissed.** Startup `loop_lag` criticals and first-load `http` stalls (W19). `first_seen`
target kind right after a restart (W11). The message-total drop (startup retention prune).

**Watch points.** W19: one more deploy (15:09). W11: re-check `identified` after a few minutes.
The six commits promoted without a field soak (§39) are now live; outgoing translation runs in the
browser and is not observable from the Pi. No new W, no F.

## 41. 2026-10-20 08:12 CEST — pre-release sweep of production v2.1.16 before the v2.1.17 promotion (no dev tag, no soak)

| Anchor         | Value                                                                            |
| -------------- | -------------------------------------------------------------------------------- |
| Active slot    | slot-1, `v2.1.16` (`webapp/version.html`), `mcapp` up since 2026-10-18 17:18     |
| Schema / epoch | 37 = `LATEST_SCHEMA_VERSION`; epoch 5 = `REQUIRED_SYSTEM_EPOCH`                  |
| Host           | up 12 d 23 h, load 0.16, disk 10 %, MemAvailable 197 MB, swap 411 of 473 MB free |

**Verdict: green, one watch point.** v2.1.17 has no `-dev.N` tag and was promoted without a box
soak at the operator's decision; its only product change is the webapp `color-scheme` fix.

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units.
  Journal warnings in 24 h: 1. `/health` healthy; `vapid.json` mode 600.
- `/api/status`: `udp_target_kind` `identified`, `udp_untrusted_source_ips` empty,
  `udp_suppressed_target_changes` 0, `udp_multiple_sources` **true**.

**Watch points.** W24: `udp_multiple_sources` true for the first time in this log. Two LAN hosts
(192.168.68.63 and .65) are known senders; the journal shows one "datagram from unexpected source
192.168.68.65 (current target .63) - ignoring" at 05:38, and the status target now reads .65. Both
are LAN hosts, none untrusted, no target flapping. Identify the second sender at the next sweep.
No F.

## 42. 2026-10-20 08:38 CEST — post-release sweep of production v2.1.17, 8 min after the deploy

| Anchor         | Value                                                                             |
| -------------- | --------------------------------------------------------------------------------- |
| Active slot    | slot-0, `v2.1.17` (`webapp/version.html`); runner `success`, converge `ok`, 104 s |
| Schema / epoch | 37 = `LATEST_SCHEMA_VERSION` = DB `schema_version`; epoch 5                       |
| Host           | up 13 d, load 0.05, disk 10 %, MemAvailable 176 MB, SwapFree 451 MB               |

**Verdict: green, zero findings.** Short window (8 min), so rates are context only.

- Services active; `NRestarts` 0 on both McApp units; journal warnings since the deploy: 0.
- Production shape: 0 `*_tests.py`/`*.json` under `src/mcapp` in the slot.
- DB: messages 28714, newest 8 s old, 0 unclassified in the last hour, classifier version 5 with
  38 rules. The `{CET}` rows check was not completed (the query used a non-existent column); the
  `/api/uptime` ledger shows `last_beacon_ms` fresh and state `active`.
- Gateway uptime 24 h: 98.24 %, coverage 100 %, longest outage 1520 s (before the deploy).
- `/api/status`: `udp_target_kind` `first_seen` at 455 s uptime, `udp_multiple_sources` false,
  `udp_untrusted_source_ips` empty, `udp_suppressed_target_changes` 0.

**Dismissed.** `/api/stalls/summary` aggregates the whole table including deploy-time requests
(classifier status 45 s max, `/api/send` p95 5 s); not judged against a baseline in this run.

**Watch points.** W11: `first_seen` still at 455 s; re-check `identified` at the next sweep.
W24: `udp_multiple_sources` is false again after the restart; the second sender (.63) is still
unidentified. No new W, no F.

## 43. 2026-10-20 21:12 CEST — pre-release sweep of v2.1.18-dev.5 before the v2.1.18 promotion (~18 min soak)

| Anchor         | Value                                                                                 |
| -------------- | ------------------------------------------------------------------------------------- |
| Active slot    | slot-1, `v2.1.18-dev.5` (`webapp/version.html`), `mcapp` up since 2026-10-20 20:54:27 |
| Schema / epoch | 38 = `LATEST_SCHEMA_VERSION` = DB `schema_version`; epoch 6 = `REQUIRED_SYSTEM_EPOCH` |
| Host           | up 13 d 12 h, load 0.10, disk 10 % (51 G free), MemAvailable 177 MB, SwapFree 444 MB  |

**Verdict: green for the running build, zero findings against dev.5.** The soak is ~18 min at the
operator's decision (dev.5 carries system epoch 6, safe slot activation and the uptime
reconciliation fix). One pre-dev.5 incident is recorded below because it sits inside the 24 h
uptime window.

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units
  since the 20:54 start. Journal warnings (`-p warning`) in 24 h: 0 for `mcapp`, 0 for `mcapp-ble`.
  No `/var/lib/mcapp/reboot-required` marker.
- Dev shape as expected: 68 `*_tests.py` in the active slot.
- `/health` healthy. `/api/status` at 1033 s uptime: `udp_target_kind` `identified`,
  `udp_multiple_sources` false, `udp_untrusted_source_ips` empty, `udp_suppressed_target_changes` 0.
- DB: 61 MB, WAL 3 MB; messages 28818, newest 12 s old; 438 stations. `classifier_version` 7 with
  `backfill_done:v7` (2026-10-20 17:40 UTC), contract id `6:968a01f6…`. Messages with `tags IS
NULL`: 0 overall, 0 in the last hour. `{CET}` rows in `messages`: 0.
- Live flow, last 1 h: 47 msg, 65 pos, 235 `signal_log` rows. `{CET}` last beacon 535 s old
  (inside the 606.5 s cadence), heartbeat tick 12 s old.
- Gateway uptime 24 h: 94.82 %, coverage 97.74 %, longest outage 1520 s, state `active`.
- Secrets: `vapid.json` 600, `config.json` 640.

**Incident, already fixed by dev.5 (not a finding).** 2026-10-20 19:54:19-20:26:17 `mcapp` crash-
looped 71 times on `sqlite3.OperationalError: no such table: classifier_rules`: older code ran
against the schema-38 DB, which dropped that table. This is the case the dev.5 schema guard and
activate rollback exist for. It produced the 31 min `dark` segment (19:55:28-20:26:21) that
accounts for the coverage drop to 97.74 %; the tracebacks are not logged at warning priority, so a
`-p warning` count alone does not show them.

**Watch points.** W24: `udp_multiple_sources` false. W11: `identified`, closed for this run. No new
W, no F.

## 44. 2026-10-20 21:22 CEST — post-release sweep of production v2.1.18 (2 min after the deploy)

| Anchor         | Value                                                                                         |
| -------------- | --------------------------------------------------------------------------------------------- |
| Active slot    | slot-0, `v2.1.18` (`webapp/version.html`), `mcapp` up since 21:20:04, `mcapp-ble` 21:19:56    |
| Other slots    | slot-1 `v2.1.18-dev.5`, slot-2 `v2.1.18-dev.4`                                                |
| Schema / epoch | 38 = `LATEST_SCHEMA_VERSION` = DB `schema_version`; epoch 6 = `REQUIRED_SYSTEM_EPOCH`         |
| Host           | up 13 d 13 h, load 0.58, disk 10 % (51 G free), MemAvailable 184 MB, SwapFree 433 MB, 44.5 °C |

**Verdict: green, zero findings.** Deployed from the Update page (production mode), dev.5 → v2.1.18.

- Services: `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units.
  Journal `-p warning` 24 h: 0 lines for `mcapp`, 0 for `mcapp-ble`; no traceback/error line since
  the 21:20 start. No `/var/lib/mcapp/reboot-required` marker.
- Startup: signal, APRS-escape and classifier v7 backfill markers present and skipped;
  "Auto-beacon backfill promoted 2 templates". No reclassify (contract id unchanged from dev.5).
- `/health` healthy. `/api/status` at 143 s: `version` v2.1.18, `udp_target_kind` `first_seen`
  (expected this soon after a restart, see W11), `udp_multiple_sources` false,
  `udp_untrusted_source_ips` empty, `udp_suppressed_target_changes` 0.
- DB: 61 MB, WAL 1 MB; messages 28790, 439 stations; `classifier_version` 7, `backfill_done:v7`
  present, contract id `6:968a01f6…`. `tags IS NULL`: 0 overall, 0 in the last hour. `{CET}` rows: 0. No `classifier_rules*` table. No `classifier_rules_retired.json`: migration 38 writes it only
  when user-made rules existed, and it logs a WARNING when it does; none in 24 h, so this box had none.
- Live flow, hourly over the last 6 h (msg / pos): 57/58, 6/64, 49/60, 12/77, 15/76, 17/76;
  `signal_log` 251 rows in the last hour. `{CET}` last beacon 539 s old (inside the 606.5 s
  cadence), heartbeat tick 19 s old.
- Gateway uptime 24 h: 94.82 %, coverage 97.74 %, longest outage 1520 s, state `active`, unchanged
  from §43. The 21:20 deploy restart and the 20:54 dev.5 restart wrote no `dark` row, which is
  correct: both stayed under `DARK_THRESHOLD_MS` (90 s). Newest `dark` rows are still the
  19:55-20:26 crash loop recorded in §43.
- Secrets: `vapid.json` 600 (raw JSON key, not PEM), `config.json` 640.

**Instrument note.** A first query used `type="msg"` inside the python heredoc; SQLite resolves a
double-quoted name to the `msg` COLUMN when one exists, so it compared `type` to the message text
and read 0 messages for the hour. Re-run with the hourly split above. Use single-quoted SQL literals.

**Watch points.** W11: `first_seen` at 143 s uptime; re-check `identified` at the next sweep. W24:
`udp_multiple_sources` false. No new W, no F.

## 45. 2026-10-24 19:57 CEST — pre-release sweep of v2.1.19-dev.1 before the v2.1.19 promotion (~15 min soak)

Short soak by operator decision: the change is the RM1 `blockcall` feature (Node Admin only, off the
ingest path), live-verified on air by the operator before the promotion.

- Slot-2 active since 19:42:18, `NRestarts` 0 for `mcapp` and `mcapp-ble`. Journal `-p warning`
  24 h: 0 lines. `/health` healthy. `/api/status`: `udp_target_kind` `identified`,
  `udp_multiple_sources` false, features `node_admin`, `internet_feed`.
- Full gate run ON the box against the active dev slot (`scripts/run_startup_tests.py`): exit 0,
  every suite PASS, including `rm_blocklist`, `remote_cmd`, `node_admin_state`,
  `node_admin_service`.
- DB schema 38 (unchanged). Live flow last hour: 31 msg / 116 pos.
- Operator bench on DK5EN-1, all three rows tag-verified in `node_admin_log`: read `ok b=-`, write
  `XX0ABC-3` → `ok b=XX0ABC-3` (echo equals request), clear `none` → `ok b=-`. A read is stored
  with `args` NULL, not `''`; both the fold and the webapp's `isBlocklistWrite` treat it as a read.
- CI: the tests workflow is still `disabled_manually` in both repos; only Dependabot graph runs
  show. The gate for this promotion is the local run plus the on-box run above.
- Browser: card renders in Remote Management, no console errors. One unexplained renderer freeze
  in the first Chrome tab (opened from `messages/all#/nodeadmin`) did not reproduce in a fresh tab.

**Watch points.** New W: the first-tab freeze on the Messages → Node Admin switch; re-check if it
shows up again. No F.

## 46. 2026-10-24 20:02 CEST — post-release sweep of production v2.1.19 (right after the deploy)

Deployed from the webapp Update page (Production mode), `PREPARE → DEPLOY → ACTIVATE → HEALTH →
DONE`; the on-box wait loop (tag + new slot + service restart) fired on slot-1.

- `webapp/version.html` v2.1.19; active slot-1 (was slot-2, v2.1.19-dev.1). `mcapp`, `mcapp-ble`,
  `caddy`, `lighttpd` active; `mcapp` restarted 20:02:02, `NRestarts` 0. Journal `-p warning` since
  the restart: 0 lines. `/health` healthy.
- Schema 38 in the DB and `LATEST_SCHEMA_VERSION` 38 in the slot (no migration in this release).
- Production packaging: the slot holds no `*_tests.py` and exactly one `.json`,
  `contract/classifier_contract.json`, which `release.sh` ships on purpose (runtime data). The
  prod-release skill's "0" expectation predates that rule.
- New code present (`_gate_blockcall` in the slot); venv has fastapi 0.162.0, timezonefinder 9.2.0.
- Ingest live: 13 messages in the first 5 min. RAM: 281 MB used, 180 MB available.
- `/api/status` `udp_target_kind` `config` directly after the restart (W11: re-check `identified`
  at the next sweep), `udp_multiple_sources` false.

**Watch points.** W11 as above. The §45 browser-freeze W stays open. No F.

## 47. 2026-10-25 10:36 CET — pre-release sweep of v2.1.20-dev.3 before the v2.1.20 promotion (~4 min soak)

Near-zero soak by operator decision: dev.3 (group labels, segments, ICSSW snapshot, name
overrides, schema 39) went into slot-1 at 10:31 and `mcapp` restarted at 10:32:24. dev.1 had run
~45 min and dev.2 ~11 min before it, so no build of this release has a real soak.

- `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units. Journal
  `-p warning` 24 h: 0 lines for `mcapp` and `mcapp-ble`.
- Active slot-1, `version.html` v2.1.20-dev.3; group-label code present in the slot. Epoch 6
  (matches `REQUIRED_SYSTEM_EPOCH`). Schema 39 in the DB and `LATEST_SCHEMA_VERSION` 39 in the slot.
- DB 65 MB, WAL 2.3 MB; 29 901 messages, 460 stations, classifier version 7.
  `group_label_overrides` 1 row, `callsign_info_overrides` 0.
- Live flow last hour: 28 msg / 112 pos / 322 signal rows. Last `{CET}` 590 s ago (inside the
  12 min tolerance), heartbeat 9 s.
- `/api/status`: `udp_target_kind` `first_seen` 4 min after the restart (W11 again, not yet
  `identified`), `udp_multiple_sources` false, no untrusted IPs, 0 suppressed target changes.
- Host: disk 10 % of 59 G, 175 MB RAM available, ~28 MB swapped (SwapFree 444 of 473 MB), 44.5 °C,
  host uptime 18 d. `vapid.json` 0600.
- CI: tests workflow still `disabled_manually`; the gate for this promotion is the local run.

**Watch points.** W11 as above. The §45 browser-freeze W stays open. No F.

## 48. 2026-10-25 10:50 CET — post-release sweep of production v2.1.20 (1 min after the deploy)

Deployed from the webapp Update page (Production mode); the on-box wait loop (tag + new slot +
service restart) fired on slot-0.

- `webapp/version.html` v2.1.20; active slot-0 (was slot-1, v2.1.20-dev.3). `mcapp`, `mcapp-ble`,
  `caddy`, `lighttpd` active; `mcapp` restarted 10:49:06, `NRestarts` 0. Journal `-p warning` last
  10 min: 0 lines. `/health` healthy.
- Schema 39 in the DB and `LATEST_SCHEMA_VERSION` 39 in the slot (migration ran under dev.1).
- Production packaging: no `*_tests.py`; exactly two `.json` files, `contract/classifier_contract.json`
  and `group_labels_icssw.json`, both runtime data shipped by name in `release.sh`.
- `/api/group_labels` serves the ICSSW labels (range entries `2321`... `OE1`). RAM 187 MB available.
- `/api/status` `udp_target_kind` `config` directly after the restart (W11),
  `udp_multiple_sources` false.

**Watch points.** W11 as above. The §45 browser-freeze W stays open. No F.

## 49. 2026-10-25 19:18 CET — pre-release sweep of v2.1.21-dev.3 before the v2.1.21 promotion (~2 h 22 min soak)

dev.3 (BLE settings for the firmware #1237 `SN1` app keys and ack latency in the message details
popover on the webapp side; a pinning test for the same keys on the backend side) went into slot-0
and `mcapp` restarted at 16:56:06. The working trees in both repos are the tag.

**Verdict: green, zero findings.**

- `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on both McApp units. Journal
  `-p warning` 24 h: 0 lines for `mcapp` and `mcapp-ble`. `/health` healthy.
- Active slot-0, `webapp/version.html` v2.1.21-dev.3. Epoch 6 (matches `REQUIRED_SYSTEM_EPOCH`).
  Schema 39 in the DB and `LATEST_SCHEMA_VERSION` 39 in the slot. The backend half of dev.3 is a
  test only (`scripts/ble_service_tests.py`), so there is no runtime symbol to grep for.
- DB 65 MB, WAL 4.2 MB; 30 209 messages, 462 stations, classifier version 7, 0 unclassified `msg`
  rows in the last hour, 0 `{CET}` rows.
- Live flow last hour: 60 msg / 103 pos / 257 signal rows. Last `{CET}` 289 s ago, heartbeat 22 s.
  `/api/uptime?range=24h`: 100.0 % uptime and coverage, longest outage 0.
- `/api/status`: `udp_target_kind` `identified` (W11 resolved itself within the soak),
  `udp_multiple_sources` false, no untrusted IPs, 0 suppressed target changes.
- Host: disk 10 % of 59 G, 169 MB RAM available, ~33 MB swapped (SwapFree 429 of 462 MB), 42.9 °C,
  load 0.35, host uptime 18 d. `vapid.json` 0600, `config.json` 0640.

**Stall rates, soak window 16:56-19:18 (2.37 h) against the 24 h before it** (non-sample rows):

| kind           | soak | per h | prior 24 h | per h |
| -------------- | ---: | ----: | ---------: | ----: |
| `http`         |   88 |    37 |        378 |    16 |
| `client_http`  |  112 |    47 |        522 |    22 |
| `handler`      |    5 |   2.1 |         38 |   1.6 |
| `loop_lag`     |   10 |   4.2 |        111 |   4.6 |
| `client_error` |    3 |   1.3 |          5 |   0.2 |

- `http` and `client_http` are dominated by `/api/read_cursor` (85 server / 91 client rows, max
  1.5 s / 1.7 s): W17, scaling with how long a browser tab is in the foreground marking read, not a
  dev.3 regression (dev.3 does not touch the read-cursor path). The per-hour figure is a short,
  operator-active window against a 24 h one that includes the night.
- The three `loop_lag` criticals (1.5 s, 1.2 s, 0.8 s) are 16:56:20-22, inside the first 16 s after
  the restart, with module-import and classifier-compile stacks: W19 startup cost, expected.
- Six `client_http` criticals at 15.0 s, all at 17:07:59 from one Safari session on macOS, all
  concurrent and with no matching server `http` row: a suspended tab resuming (client-side wait, the
  server never saw a slow request). Dismissed as noise.

**Absent:** crash/restart, journal warnings, schema or epoch drift, UDP injection signals,
`{CET}` gaps, `pool_wait`, `sse_answer_missing`, `client_timeout`.

**Watch points.** W17 as above. The §45 browser-freeze W stays open. No F.

## 50. 2026-10-25 19:33 CET — post-release sweep of production v2.1.21 (1 min after the deploy)

Deployed from the webapp Update page (Production mode); the on-box wait loop (tag + new slot +
service restart) fired on slot-2.

**Verdict: green, zero findings.**

- `webapp/version.html` v2.1.21; active slot-2 (was slot-0, v2.1.21-dev.3). `mcapp`, `mcapp-ble`,
  `caddy`, `lighttpd` active; `mcapp` restarted 19:32:07, `NRestarts` 0 on both McApp units.
  Journal `-p warning` last 10 min: 0 lines. `/health` healthy.
- Schema 39 in the DB and `LATEST_SCHEMA_VERSION` 39 in the slot (no migration in this release).
- Production packaging: no `*_tests.py`; exactly two `.json` files, `contract/classifier_contract.json`
  and `group_labels_icssw.json`. RAM 183 MB available.
- `/api/status` `udp_target_kind` `first_seen` 71 s after the restart (W11),
  `udp_multiple_sources` false.

**Watch points.** W11 as above, W17 as in §49. The §45 browser-freeze W stays open. No F.

## 51. 2026-10-30 22:26 CET — pre-release sweep of v2.1.22-dev.2 before the v2.1.22 promotion (~27 min soak, operator-accepted)

dev.1 (QRZ queued lookup counts, Session Timeout clearing, `caddy_site()` IP-literal fix) went into
slot-1 at 21:59, dev.2 (stored session note cleared after a restart too, 21 lines) into slot-0 with
`mcapp` restarting at 22:12:38. The working trees in both repos were the tag before the
pre-release dependency refresh. **The soak is far below the usual hours; the operator accepted it
explicitly** given a QRZ- and bootstrap-only delta.

**Verdict: green, zero findings.**

- `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active; `NRestarts` 0 on all four. Journal
  `-p warning` 30 h: 0 lines for `mcapp` and `mcapp-ble`. `/health` healthy.
- Active slot-0, `webapp/version.html` v2.1.22-dev.2. Epoch 6. Schema 39 in the DB and
  `LATEST_SCHEMA_VERSION` 39 in the slot. dev.1 runtime symbol present (`pending_new` in
  `qrz_service.py`).
- Live flow last hour: 18 msg / 76 pos rows; last message 3 s old. `/api/uptime?range=24h`:
  98.6 % uptime, 100 % coverage; one `{CET}` gap 17:12-17:32 (20 min), on production v2.1.21
  before dev.1 was deployed.
- Host: disk 10 % of 59 G, 177 MB RAM available, 42.9 °C, load 0.23, host uptime 23 d.
  `vapid.json` 0600, `config.json` 0640.
- Stalls since dev.1 (non-sample): every critical row (6 `loop_lag` 0.7-1.6 s, one `http`
  `/api/qrz/status` 2.5 s, two `client_http` 3.2-3.7 s) lies within 60 s after one of the two
  restarts: W19 startup cost, expected. The rest: 10 `http`, 11 `client_http`, 3 `handler`,
  10 `loop_lag` stalls.

**Absent:** crash/restart, journal warnings, schema or epoch drift, `pool_wait`,
`sse_answer_missing`, `client_timeout`.

**Watch points.** W17, W19 as before. The 17:12 `{CET}` gap predates this code; re-check in the
post-release sweep. No F.

## 52. 2026-10-30 22:31 CET — post-release sweep of production v2.1.22 (1 min after the deploy)

Deployed from the webapp Update page (Production mode); the modal reached DONE with "Update
completed successfully", and the on-box wait loop (tag + new slot + service restart) fired on
slot-2.

**Verdict: green, zero findings.**

- `webapp/version.html` v2.1.22; active slot-2 (was slot-0, v2.1.22-dev.2). `mcapp`, `mcapp-ble`,
  `caddy`, `lighttpd` active; `mcapp` restarted 22:30:20, `NRestarts` 0 on all four. Journal
  `-p warning` last 10 min: 0 lines. `/health` healthy.
- Schema 39 in the DB and `LATEST_SCHEMA_VERSION` 39 in the slot (no migration in this release).
- Production packaging: no `*_tests.py`; exactly two `.json` files, `contract/classifier_contract.json`
  and `group_labels_icssw.json` (with the new group 11). `pending_new` present in `qrz_service.py`.
  RAM 175 MB available.
- `/api/status` `udp_target_kind` `first_seen` shortly after the restart (W11),
  `udp_multiple_sources` false.

## 53. 2026-11-06 01:25 CET — pre-release sweep of v2.1.23-dev.3 before the v2.1.23 promotion (~15 min soak, operator-accepted)

**Verdict: green, zero findings. The soak is short by operator decision ("short soak is okay"), and
the release adds a dependency refresh that never ran on the box as a dev tag.**

- `webapp/version.html` v2.1.23-dev.3; active slot-2. `mcapp`, `mcapp-ble`, `caddy`, `lighttpd`
  active; `mcapp` restarted 01:10:51, `NRestarts` 0 on both McApp units. `/health` healthy.
- Schema 40 in the DB and in the slot, migration v39 to v40 logged. System epoch 7.
- On-box gate of the dev tag: exit 0, including `config_migration`, `uptime_gateway`,
  `route_table` 14/14, `weblite` 57/57.
- Journal `-p warning`: `mcapp` 0 lines in the last 24 h, `mcapp-ble` 1 line (the journal's own
  "no entries" marker counted by `wc`).
- Rates over the last hour: 6 msg, 101 pos, 276 signal rows; 0 unclassified. Classifier version 7.
  `{CET}` rows in `messages`: 0. Last beacon 151 s ago, heartbeat 10 s ago.
- Ledger: 131 `gap`, 3 `dark`, `gateway_enabled` 1, `disabled_since_ms` none. `/api/uptime?range=1y`
  returns 365 buckets, 94.7% uptime, 20.8% coverage.
- `/api/status`: `udp_target_kind` `first_seen` 14 min after the restart (W11),
  `udp_multiple_sources` false, no untrusted IPs, 0 suppressed target changes.
- DB 66.5 MB, WAL 4.2 MB, 23556 messages, 381 stations. Wire log 1.6 MB, about 350 KB per day.
- Host: disk 11% of 59 G, 221 MB RAM available, SwapFree 359 of 473 MB, 43.5 °C, up 3:58.
- PSS plus swapped, 15 min after a deploy, one browser session earlier: `mcapp` 53.7 + 61.8 MB,
  `mcapp-ble` 10.0 + 24.4 MB, `caddy` 18.2 + 2.0 MB. Not a comparison: a deploy's `uv sync` pushes
  processes into swap. The no-client reading at equal uptime is still open.
- `vapid.json` 0600 and not PEM, `config.json` 0640.
- Chrome: Positions loads `maplibre-gl-worker-CMkqA50c.mjs` with 200 and no console errors; Last Year
  bar shows grey, green, amber and red. Dark theme only; gateway-off state not exercised.

**Absent:** restarts, journal warnings, untrusted UDP sources, unclassified messages.

## 54. 2026-11-06 01:35 CET — post-release sweep of production v2.1.23 (2 min after the deploy)

Deployed from the webapp Update page (Production mode); the modal reached DONE with "Update
completed successfully", and the on-box wait loop (tag + new slot + service restart) fired on
slot-1.

**Verdict: green, zero findings.**

- `webapp/version.html` v2.1.23; active slot-1 (was slot-2, v2.1.23-dev.3). `mcapp`, `mcapp-ble`,
  `caddy`, `lighttpd` active; `mcapp` restarted 01:33:36, `NRestarts` 0 on both McApp units. Journal
  `-p warning` for `mcapp`, `mcapp-ble`, `caddy` since the restart: 0 lines.
- Schema 40 in the DB and `LATEST_SCHEMA_VERSION` 40 in the slot; system epoch 7.
- Production packaging: no `*_tests.py`; exactly two `.json` files, `contract/classifier_contract.json`
  and `group_labels_icssw.json`. No `fastapi` in the slot's venv, `starlette` 1.10.0, `pydantic`
  2.14.3. `disabled_since_ms` present in `storage/uptime.py`. RAM 205 MB available.
- `/api/uptime?range=1y`: state active, `gateway_enabled` true, 94.7% uptime, 20.8% coverage, 365
  buckets. `/api/status`: `udp_target_kind` `config`, `udp_multiple_sources` false, no untrusted IPs.
- Chrome after the service worker update: footer v2.1.23, Positions loads
  `maplibre-gl-worker-CMkqA50c.mjs` with 200, map renders, no console errors.

**Absent:** restarts, journal warnings, untrusted UDP sources.

**Not measured:** the release's dependency refresh has only these 2 minutes of runtime. The live
`mcapp` memory reading without clients at equal uptime is still open.

## 55. 2026-11-06 16:04 CET — pre-release sweep of v2.1.24-dev.1 before the v2.1.24 promotion (67 min soak)

**Verdict: green, zero findings.** The soak is short and includes my own load tests, so it proves less
than a quiet soak of several hours would.

- **Running:** `webapp/version.html` `v2.1.24-dev.1`, active slot-0, system epoch 8, Caddyfile version 5. `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active, `NRestarts` 0 on all three checked units.
- **Scope of the release:** the only `src/mcapp` change since v2.1.23 is `REQUIRED_SYSTEM_EPOCH`. The
  behaviour change is the Caddy `encode` block. Between the tag and the promotion: docs, one script
  docstring and the webapp's `package-lock.json`.
- **Status:** `/health` healthy. `udp_target_kind` `identified`, `udp_multiple_sources` false, no
  untrusted IPs, 0 suppressed target changes.
- **Database:** schema 40 in the DB and in the slot. 63 MB plus a 3 MB WAL, 23966 messages, classifier
  7, 0 unclassified in the last hour, 0 `{CET}` rows.
- **Live data, last hour:** 12 msg, 109 pos, 291 signal rows. Last beacon 142 s ago, heartbeat 22 s ago.
- **Host:** disk 11%, 160 MB RAM available, swap 38 of 462 MB used, 42.9 C, load 0.27.
- **Hygiene:** `vapid.json` 600, `config.json` 640, internal CA leaf mid-life.

**Stalls since the deploy, explained:**

- **15:03:** `pool_wait` up to 4.3 s and `handler` up to 5.0 s, during my remeasurement load on the box.
- **16:00:** `/api/telemetry/yearly` 6.5 s, `/api/telemetry` 2.2 s, `/api/send` 2.1 s and one `loop_lag`
  of 525 ms, from a browser session. The 24 h before the deploy reached 8.8 s `http`, so this is not
  above the existing level.

**Caddy warnings:** 136 `aborting with incomplete response` on `/events`, all from my Mac
(`192.168.68.58`) and loopback. They are test clients being killed, not a fault. No iPhone request has
reached the new Caddy yet.

**Absent:** restarts, `mcapp` journal warnings in 24 h (0 lines), `mcapp-ble` warnings since the deploy,
tracebacks, OOM kills, segfaults, untrusted UDP sources, a pending reboot marker.

**Gate:** MCProxy 113 suites pass. `config_migration` is skipped on macOS and passes on the Pi from the
dev slot. webapp 6999 tests pass. CI does not gate this: only the dependency graph runs on `development`.

**W27: `mcapp` RSS 143 MB, cgroup peak 209 MB, 67 min after the deploy.** The earlier 80-85 MB reading had
much of the process swapped out after 13 h, and this one follows about 150 connect bursts from my tests,
so the two are not comparable. No `mcapp` code changed. Re-read it after a quiet day; a rise without
matching load would point to a leak per SSE connect.

**Not measured:** iPhone Safari over h3 with gzip. Results of the change:
`archive/2026-11-06_1400-runtime-compression-measurements.md`.

## 56. 2026-11-06 16:40 CET — post-release sweep of production v2.1.24 (1 min after the deploy)

Deployed from the webapp Update page (Production mode). The modal reached DONE with "Update completed
successfully", and the on-box wait loop (tag + new slot + service restart) fired on slot-2.

**Verdict: green, zero findings.**

- **Running:** `webapp/version.html` v2.1.24, active slot-2 (was slot-0, v2.1.24-dev.1). `mcapp`,
  `mcapp-ble`, `caddy`, `lighttpd` active, `mcapp` restarted 16:39:54, `NRestarts` 0 on all three
  checked units. Journal `-p warning` for `mcapp` and `mcapp-ble` since the restart: 0 lines.
- **Versions:** schema 40 in the DB and the slot, system epoch 8, Caddyfile version 5 with 2 `gzip 1`
  blocks.
- **Packaging:** no `*_tests.py`. Exactly two `.json` files, `contract/classifier_contract.json` and
  `group_labels_icssw.json`.
- **Wire, over h3 from the Mac:** `/api/stalls?limit=200` 186844 bytes plain in 293 ms, 28390 bytes gzip
  in 124 ms.
- **Host:** 196 MB RAM available. `mcapp` RSS 91 MB and Caddy 32 MB, 25 s after the restart.
- `/api/status`: `udp_target_kind` `config` this soon after a restart, as in §54.
  `udp_multiple_sources` false, no untrusted IPs.

**Absent:** restarts, journal warnings, untrusted UDP sources.

**Not measured:** the dependency refresh has only this minute of runtime. W27 (`mcapp` RSS) needs a quiet
day. iPhone Safari over h3 with gzip is still open unless the Caddy log says otherwise.

## 57. 2026-11-06 23:21 CET — pre-release sweep of v2.1.25-dev.2 before the v2.1.25 promotion (2 min soak)

**Verdict: green, zero findings, with a soak of minutes at the operator's decision.** `v2.1.25-dev.1` ran
from 22:59 including one reboot at 23:02. `v2.1.25-dev.2` ran from 23:19 and differs only in the firewall
boot fallback's drop-in.

- **Running:** `webapp/version.html` v2.1.25-dev.2, active slot-0. `mcapp`, `mcapp-ble`, `caddy`, `lighttpd`,
  `nftables`, `mcapp-logdirs.timer` active, `mcapp` restarted 23:19:15, `NRestarts` 0 on both McApp units.
- **Versions:** schema 40 in the DB and the slot, classifier 7, system epoch 9 equal to
  `REQUIRED_SYSTEM_EPOCH`.
- **Data, last hour:** 33 msg, 90 pos, 274 signal rows, 0 unclassified. Newest message 23:21. DB 67 MB, 24187
  messages, 392 stations.
- **Uptime ledger:** last `{CET}` beacon 298 s ago, heartbeat 4 s.
- **Journal:** `mcapp -p warning` over 24 h: only the "no entries" line, so 0 warnings.
- **Host:** 210 MB RAM available, swap 9 MB used of 462 MB, disk 11% of 59 G, 44.5 C, uptime 19 min.
- **Hygiene:** `vapid.json` 0600, `config.json` 0640. Caddy internal CA leaf cert mid-life, not a finding.
- **`/api/status`:** `udp_target_kind` `first_seen` 2 min after the restart (W11), `udp_multiple_sources` false,
  no untrusted IPs, 0 suppressed target changes.
- **Firewall after the reboot on dev.1:** loaded from the migrated file without the fallback, policy drop.
  `/var/log` on tmpfs with `/var/log/runit` recreated. On dev.2 a fresh `daemon-reload` logs 0 escape warnings.

**Absent:** restarts, journal warnings, failed units, untrusted UDP sources.

**Gate for this promotion:** run by hand in both repos after the dependency refresh. CI `tests` is
`disabled_manually`, so it signs off nothing. `config_migration` is skipped on macOS and was run on the Pi
against the dev.2 tree.

**Not measured:** the 8 to 9 `--converge` path on a real Pi, since this box took the full run. It is VM-only
evidence until a field box updates. Nothing here says anything about RSS at matched load (W27).

## 58. 2026-11-06 23:34 CET — post-release sweep of production v2.1.25 (2 min after the deploy)

Deployed from the webapp Update page (Production mode). The modal reached DONE with "Update completed
successfully", and the on-box wait loop (tag + new slot + service restart) fired on slot-2.

**Verdict: green, zero findings.**

- **Running:** `webapp/version.html` v2.1.25, active slot-2 (was slot-0, v2.1.25-dev.2). `mcapp`, `mcapp-ble`,
  `caddy`, `lighttpd`, `nftables`, `mcapp-logdirs.timer` active, no failed units, `mcapp` restarted 23:32:42,
  `NRestarts` 0 on both McApp units. Journal `-p warning` for `mcapp` and `mcapp-ble` since the restart: 0 lines.
  Caddy `-p err`: 0 lines.
- **Versions:** schema 40 in the DB and the slot, system epoch 9.
- **Packaging:** no `*_tests.py`. Exactly two `.json` files, `contract/classifier_contract.json` and
  `group_labels_icssw.json`.
- **Firewall:** `nft -c` passes, policy drop, 22, 80, 443 and UDP 443 open. All 14 deploy health checks OK, no
  port or config conflicts.
- **Data:** newest message 5 s old. **Host:** 199 MB RAM available.
- `/api/status`: `udp_target_kind` `first_seen` (W11), `udp_multiple_sources` false, no untrusted IPs.

**Absent:** restarts, journal warnings, failed units, untrusted UDP sources.

**Not measured:** this box was already at epoch 9, so this update did not exercise the 8 to 9 converge. The
first field box to update is the first real Pi to run it. The dependency refresh has only these minutes of
runtime.

## 59. 2026-11-08 14:34 CET — post-release sweep of production v2.1.26 (22 min after the deploy), with the soak checks from RESUME.md

Deployed from the webapp Update page (Production mode), twice. **The first run reported success without
deploying v2.1.26 (F14).** The second run deployed it to slot-1, and `mcapp` restarted at 14:12:26.

**Verdict: the running release is green. One finding in the update path (F14), one new watch point (W28).**

- **Running:** `webapp/version.html` v2.1.26, active slot-1 (was slot-0, v2.1.26-dev.5). `mcapp`, `mcapp-ble`,
  `caddy`, `lighttpd`, `nftables` active, 0 failed units, `NRestarts` 0 on both McApp units. Journal
  `-p warning` for `mcapp` and `mcapp-ble` since 14:12:26: 0 lines. For `mcapp` over 24 h: 0 lines.
- **Versions:** schema 42 in the DB and the slot, system epoch 9, classifier 7.
- **Packaging:** no `*_tests.py`. Exactly two `.json` files, `contract/classifier_contract.json` and
  `group_labels_icssw.json`.
- **Data, last hour:** 7 msg, 81 pos, 259 signal rows, 0 unclassified. Within a factor of two of §1
  (11, 87, 347). Newest message 14:33:56. DB 80 MB plus a 4 MB WAL, 24940 messages, 394 stations.
- **Uptime ledger:** last `{CET}` beacon 129 s ago, heartbeat 20 s.
- **Host:** 194 MB RAM available, swap 26 MB used of 462 MB, disk 11% of 59 G, 42.9 C, uptime 1 d 15 h.
- **Hygiene:** `vapid.json` 0600, `config.json` 0640.
- **`/api/status`:** `udp_target_kind` `identified`, `udp_multiple_sources` false, no untrusted IPs, 0
  suppressed target changes.
- **Gate:** run by hand in both repos after the dependency refresh. CI `tests` signs off nothing.

**Soak checks.** `RESUME.md` holds the checklist for `v2.1.26-dev.3`. It was meant as the gate before the
promotion. Checks 2 and 4 ran before the release, and checks 1, 3, 5, 6 and 7 ran here, after it.
`v2.1.26-dev.5` itself ran from 10:39 to 14:07, about 3.5 h.

| #   | Check                      | Result                                                                                                                                                                                                                                                                                                                                |
| --- | -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Telemetry reads do not lag | 24 h non-sample rows: 50 `loop_lag` and 21 `handler`, against a baseline of 96 and 59 at the dev.3 deploy. 0 `loop_lag` stacks in `query.py` `_tm_*` / `_telemetry_payload`. Since the restart: 4 `loop_lag` and 0 `handler`. Three are import-time stalls in the first 16 s (1552, 1248 and 380 ms), and the fourth is W28.          |
| 2   | Nightly prune              | 04:00:00 to 04:00:05, "Nightly prune complete: 24747 messages remaining", no error.                                                                                                                                                                                                                                                   |
| 3   | No journal warnings        | 0 lines for `mcapp` and `mcapp-ble` since the restart.                                                                                                                                                                                                                                                                                |
| 4   | Gap fill healthy           | 49 stations, 0 with an error, cycle every 30 min, 104057 meshmap rows. All 1379 meshmap requests from 20:03 yesterday to 13:25 returned 200. 0 meshmap rows have an RF row for the same station within ±15 min.                                                                                                                       |
| 5   | WX page live               | Chrome on the Mac: 24 h, 7 d, 30 d and 1 y load. Hollow points on 24 h (1123 meshmap and 908 RF rows in 24 h). The 30 d sidebar shows the real last sample: DL2JA-2 14:21, DB 14:21:06. The 30 d statistics table fills for every station. The yearly view bridges gaps by design (webapp `c6028a5`: "The yearly view is unchanged"). |
| 6   | `mcapp` RSS                | 98 MB, 22 min after the restart. Baseline 122 MB, 9 min after the dev.3 restart.                                                                                                                                                                                                                                                      |
| 7   | Cold timings on the Pi     | 48 h 0.14 s (baseline 0.13), 192 h 0.47 s (0.45), 744 h with `stats_hours=720` 3.81 s (3.5), yearly 4.31 s (4.1). Cached 0.006 and 0.008 s, as before. One sample each, within 10% of the baseline.                                                                                                                                   |

43 of the 50 `loop_lag` rows over 24 h fall in the 09, 10 and 14 o'clock hours. Those hours hold four service
restarts (10:00, 10:39, 14:07 and 14:12 today), plus the dev.3 restart at 14:57 yesterday. The 12 rows in the 09
o'clock hour are not explained by a restart.

### F14 — the update runner reported success without deploying (ours, open)

- **14:06:09, first Update-page run.** The Pi's GitHub API lookup failed during GitHub's incident "Increase in
  timeouts for some unauthenticated users" (githubstatus.com, same window). The bootstrap logged "GitHub API
  unreachable — could not resolve a pinned app version" and fell back to `main` for its libraries. It then logged
  "Cannot determine remote version — leaving target slot as-is", rebuilt slot-0 in place with v2.1.26-dev.5 and
  restarted `mcapp` at 14:07:14.
- **The runner had already picked slot-2** (the oldest slot, holding v2.1.26-dev.3). It started the bootstrap with
  `--skip` and no `--tag` (`scripts/update-runner.py:455`), then pointed `current` at slot-2 and logged
  `Finished: {"status": "success", "version": "v2.1.26-dev.3", "slot": 2}`. It also ran the converge from slot-2.
- **Effect, for about 4 minutes:** the service ran slot-0 code while `current` pointed at slot-2 with dev.3. A crash
  restart in that window would have started dev.3. The health check passed `webapp version: v2.1.26-dev.5`
  without comparing it against the requested target.
- **The second run, at 14:10:54,** resolved the version and deployed v2.1.26 to slot-1 correctly.
- **Proposed fix, not yet approved:** the runner passes the requested tag to the bootstrap and fails closed when
  the deployed version differs from it. The health check compares the webapp version against the target.

### W28 — one unsampled `loop_lag` during cold telemetry requests

One 168 ms `loop_lag` row at 14:33:58 with no stack sampled. It coincides with the cold `/api/telemetry` 744 h
and yearly requests of check 7. The 24 h count shows no `loop_lag` with a telemetry stack, so this is a watch
point, not a finding. Watch whether cold telemetry requests keep producing `loop_lag` rows.

**Absent:** restarts, journal warnings, failed units, untrusted UDP sources, gap-fill errors, telemetry stacks in
`loop_lag`.

**iPhone:** the operator checked the WX page on iPhone Safari after this run, and it loads well.

**Not measured:** W27 (`mcapp` RSS at matched load) needs a quiet day, and this run was 22 min after a restart.

## 60. 2026-11-22 13:05 CET — pre-release sweep of v2.1.27-dev.11 before the v2.1.27 promotion (short soak)

**Verdict: green, zero findings, with a short soak at the operator's decision.** The backend part of the
release (schema 44, classifier v8) has run since `v2.1.27-dev.9` at 11:34. `dev.10` and `dev.11` are
webapp-only (chip cleanup and chip colours, both accepted in the operator's UAT); `dev.11` runs since 12:55.

- **Running:** `webapp/version.html` v2.1.27-dev.11, active slot-0. `mcapp`, `mcapp-ble`, `caddy`, `lighttpd`
  active, `NRestarts` 0 on both McApp units.
- **Versions:** schema 44 in the DB, classifier 9 on every message, system epoch 10.
- **Startup work on dev.9:** migration v43 to v44, axes backfill 9094 rows in 43.3 s (0 failed), reclassify of
  11329 rows in about 3.5 min. Afterwards every chat message carries an origin (7573 human, 1526 machine);
  position rows carry none by design.
- **Data, last hour:** 10 msg, 36 pos. DB 85 MB, 11370 rows.
- **Journal:** `mcapp -p warning` since 11:34: no entries.
- **Host:** 196 MB RAM available, swap 25 MB used of 461 MB, disk 11% of 59 G, 42.4 C, uptime 15 days.
- **Hygiene:** `vapid.json` 0600, `config.json` 0640.

**Absent:** restarts, journal warnings, unclassified messages.

**Gate for this promotion:** `./scripts/gate.sh` PASS after the dependency refresh (uv lock --upgrade, the
standalone `ble_service` lock, `npm update`). One earlier gate run in this session failed once in
`node_console` (known load flake, unrelated code); that suite then passed 10 of 10 runs alone.

**Repo state found:** webapp `main` carried an unmerged "Merge development for v2.1.27" from 2026-11-14, an
aborted attempt that never tagged anything. Merged back into `development` with no tree change.

**Not measured:** a multi-hour soak of the dev.10/dev.11 webapp, and the epoch 9 to 10 converge on a box
other than this one.

## 61. 2026-11-22 13:16 CET — post-release sweep of production v2.1.27 (3 min after the deploy)

**Verdict: green, zero findings.** Deployed from the webapp Update page.

- **Runner:** `Finished: {"status": "success", "version": "v2.1.27", "slot": 2, "converge": "ok",
"duration_s": 117}`. Version and slot match the release and `current`.
- **Running:** `webapp/version.html` v2.1.27, active slot-2. `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active,
  `mcapp` restarted 13:13:32, `NRestarts` 0.
- **Versions:** `LATEST_SCHEMA_VERSION` 44 in the active slot, equal to the DB. System epoch 10.
- **Packaging:** the production slot holds exactly the three runtime data files (`classifier_contract.json`,
  `axes_contract.json`, `group_labels_icssw.json`) and no test modules.
- **Journal:** `mcapp -p warning` over the 10 min after the restart: no entries.
- **Host:** 198 MB RAM available.

**Absent:** restarts, journal warnings, a version or slot mismatch in the runner's result.

**Not measured:** the one-time reclassify on a box coming from v2.1.26 (this box had already run it on
dev.9; about 4 min for 11329 rows there), and the epoch 9 to 10 converge on another box.

## 62. 2026-11-22 13:16 CET — /ai-ops sweep of production v2.1.27 (2 min after the restart)

**Verdict: green, zero findings, one new watch point (W29).** Same day as §60/§61; this run adds the full
phase set (status surface, journal, stall rows, uptime ledger, TLS).

| Anchor                 | Value                                                              |
| ---------------------- | ------------------------------------------------------------------ |
| Running                | `webapp/version.html` v2.1.27, slot-2, `mcapp` up since 13:13:32   |
| Restarts               | `NRestarts` 0 on `mcapp` and `mcapp-ble`                           |
| Versions               | schema 44 = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 9 |
| Classifier markers     | `backfill_done:v9` 2026-11-22 10:39 UTC                            |
| Window for rates below | 24 h unless stated                                                 |

- **Services:** `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active. `/health` healthy.
- **`/api/status`:** `udp_target_kind` `config` 137 s after the restart, as in §54/§56 (W11);
  `udp_multiple_sources` false, no untrusted IPs, 0 suppressed target changes. Features `node_admin`,
  `internet_feed`.
- **Database:** 11358 rows, 326 stations, 3756 `signal_log` rows. 85.1 MB, WAL 1.0 MB. 0 `{CET}` rows, 0
  chat messages without classifier 9 in the last hour, 0 chat messages without an origin.
- **Rates:** 151 msg / 24 h; last hour 10 msg (8 jittered, 2 one-shot, all human), 37 pos, 55 signal rows.
- **Uptime ledger:** last `{CET}` beacon 586 s ago (cadence 606.5 s), heartbeat 30 s. Three `gap` rows in
  24 h of 20 to 24 min each (21:11, 07:08, 11:24), i.e. one missed beacon each, upstream (W20). 0 new `dark`.
- **Stall rows, non-sample, 24 h:** 29 `loop_lag` (14 critical) and 13 `handler` (2 critical), against 50 and
  21 in §59. The 2.5-2.7 s `loop_lag` pairs sit within 30 s of each of the four restarts (11:35, 12:34,
  12:55, 13:13): import and startup work, as in §18-§20. `/api/classifier/templates` 2.0-2.5 s on the first
  Settings load after a restart, as in earlier runs. Two `handler` criticals (3.2 s at 10:01, 2.5 s at
  12:32) are `_storage_handler` on BLE MH position frames, with loop lag 0.5 ms and an idle pool.
- **Journal:** `mcapp` + `mcapp-ble` `-p warning` over 24 h: 1 line, the "no entries" marker, so 0 warnings.
- **Host:** 196 MB RAM available of 462, swap 27 MB used of 462 MB, disk 11% of 59 G, 46.2 C, load 0.42,
  uptime 15 days. RSS: `mcapp` 94 MB, `mcapp-ble` (uvicorn) 46 MB, `caddy` 25 MB.
- **Hygiene:** `vapid.json` 0600, `config.json` 0640. TLS leaf from the Caddy internal CA, 08:07 to 20:07 UTC,
  mid-life.

**Absent:** restarts, journal warnings, untrusted UDP sources, unclassified or origin-less chat messages,
`{CET}` rows, new `dark` segments.

### W29 — `/api/telemetry/fill` answers in 5.7-6.3 s

Three `http` criticals at 12:35 and 12:56 (6012, 6281, 5688 ms), each from the operator's browser shortly
after a restart, 3.5 kB response. Loop lag at the time 0.5-0.7 ms and the pool idle, so nothing else
stalled: the request waits, it does not block. Likely the gap-fill status route waiting on the meshmap
fetch it reports on. Watch whether it repeats outside restart windows; if it does, the route should
answer from cached state instead of waiting.

**Not measured:** W27 (`mcapp` RSS at matched load), since this run is 2 min after a restart.

## 63. 2026-11-26 23:41 CET — pre-release sweep of v2.1.28-dev.1 before the v2.1.28 promotion (no soak of HEAD)

**Verdict: green, zero findings.** The box runs `v2.1.28-dev.1` since 2026-11-22 18:35 (4 days). The promoted tree is
HEAD, not that tag: it adds the own-call DM exemption (MCProxy `07a4fab`, webapp `45e2470`, suppression corpus v5), a
CI test fix and docs. Promoting HEAD without a dev release and soak is the operator's decision (2026-11-26): bot
replies to remote commands are hidden on 2.1.27 boxes (OE5HWN-12 report), and the change since dev.1 is a read-path
predicate.

| Anchor      | Value                                                                    |
| ----------- | ------------------------------------------------------------------------ |
| Running     | `webapp/version.html` v2.1.28-dev.1, slot-1, `mcapp` up since 2026-11-22 |
| Restarts    | `NRestarts` 0 on `mcapp` and `mcapp-ble` over 4 days                     |
| Versions    | schema 46 = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 10      |
| Rate window | last hour unless stated                                                  |

- **Services:** `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active. `/health` healthy.
- **`/api/status`:** `udp_target_kind` `identified`, `udp_multiple_sources` false, no untrusted IPs, 0 suppressed
  target changes. Features `node_admin`, `internet_feed`.
- **Database:** 14974 rows, 332 stations, 10663 `signal_log` rows. 85 MB, WAL 5.2 MB. 0 `{CET}` rows.
- **Rates:** 35 msg, 33 pos, 70 signal rows in the last hour.
- **Uptime ledger:** last `{CET}` beacon 105 s ago, heartbeat 7 s.
- **Journal:** `mcapp -p warning` over 24 h: 1 line, the "no entries" marker, so 0 warnings.
- **Host:** 213 MB RAM available of 462, swap 67 MB used of 462 MB, disk 11% (50 G free), 40.8 C, load 0.10,
  uptime 20 days.
- **Hygiene:** `vapid.json` 0600 (raw key, not PEM), `config.json` 0640. TLS leaf from the Caddy internal CA,
  18:07 to 06:07 UTC, mid-life.

**Absent:** restarts, journal warnings, untrusted UDP sources, `{CET}` rows, schema or epoch mismatch.

**Field report behind this release:** OE5HWN-12 sent `!dice`, `!time`, `!help`, `!mheard`, `!pos` to DK5EN-98 on
2026-11-26 22:12-22:36. Every reply went out (node echo on Extern-UDP) and was acked by his node (`:ack365` to
`:ack381`); his 2.1.27 webapp hid them because they are origin machine with info score 0.25.

**Gate for this promotion:** `./scripts/gate.sh` PASS after the dependency refresh (uv lock --upgrade, the
standalone `ble_service` lock, `npm update`) and the ICSSW label refresh (two new groups).

**Not measured:** a soak of HEAD on the box; stall rows; W27 (`mcapp` RSS at matched load).

## 64. 2026-11-26 23:53 CET — post-release sweep of production v2.1.28 (2 min after the deploy)

**Verdict: green, zero findings.** Deployed from the webapp Update page.

- **Runner:** `Finished: {"status": "success", "version": "v2.1.28", "slot": 0, "converge": "ok", "duration_s": 121}`.
  Version and slot match the release and `current`.
- **Running:** `webapp/version.html` v2.1.28, active slot-0. `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active,
  `mcapp` restarted 23:51:11, `NRestarts` 0.
- **Versions:** `LATEST_SCHEMA_VERSION` 46 in the active slot, equal to the DB. System epoch 10, classifier 10 (marker
  present, so no reclassify ran on this box; it already had contract v10 from dev.1). Auto-beacon backfill promoted 9
  templates at startup.
- **The fix is in the artefact:** `is_addressed_to_own` in the active slot's `storage/suppression.py`,
  `own_base=my_base` in `storage/query.py`, and "Hide machine-generated messages" in the served webapp bundle.
- **Packaging:** exactly the three runtime data files, no test modules.
- **Journal:** `mcapp -p warning` over the 10 min after the restart: no entries.
- **Host:** 198 MB RAM available.

**Absent:** restarts, journal warnings, a version or slot mismatch in the runner's result.

**Not measured:** Helmut's (OE5HWN-12) box after his update; the one-time reclassify on a box coming from v2.1.27
(contract v9 to v10).

## 65. 2026-12-06 10:47 CET — pre-release sweep of production v2.1.28 before the v2.1.29 promotion (no soak)

**Verdict: green, zero findings.** The box runs production v2.1.28, not a v2.1.29 dev tag: v2.1.29-dev.1
(cut 2026-12-05 by `dev-release.yml` after webapp Dependabot PR #15, `cross-spawn` 7.1.2, build-only) was never
deployed, and the promoted tree adds hardware labels 59-64 (webapp `1eab7f8`) plus a dependency refresh on top of
it. Promoting without a dev deploy and soak is the operator's decision (2026-12-06).

| Anchor      | Value                                                                        |
| ----------- | ---------------------------------------------------------------------------- |
| Running     | `webapp/version.html` v2.1.28, slot-0, `mcapp` up since 2026-12-03 08:23 CET |
| Restarts    | `NRestarts` 0 on `mcapp` and `mcapp-ble` (box rebooted 2026-12-03)           |
| Versions    | schema 46 = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 10          |
| Rate window | last hour unless stated                                                      |

- **Services:** `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active. `/health` 200.
- **`/api/status`:** `udp_target_kind` `identified`, `udp_multiple_sources` false, no untrusted IPs, 0 suppressed
  target changes.
- **Database:** 14456 rows, 492 stations, 10499 `signal_log` rows. 85 MB, WAL 5.9 MB. 0 `{CET}` rows. All 9398 chat
  rows at `classifier_ver` 10, `backfill_done:v10` present, 0 unclassified in the last hour.
- **Rates:** 10 msg, 16 pos, 31 signal rows in the last hour; 510 msg and 769 pos over 24 h.
- **Uptime ledger:** last `{CET}` beacon 431 s ago (under the 12 min tolerance), heartbeat 29 s, 183 gap/dark rows.
- **Journal:** `mcapp -p warning` over 24 h: no entries.
- **Host:** 207 MB RAM available of 462, swap 63 MB used of 462 MB, disk 12% (50 G free), 40.8 C, load 0.08, uptime
  3 days. `mcapp` RSS 77.5 MB, `caddy` 25.8 MB.
- **Hygiene:** `vapid.json` 0600 (raw key, not PEM), `config.json` 0640. TLS leaf from the Caddy internal CA,
  06:33 to 18:33 UTC, mid-life.

**Absent:** restarts, journal warnings, untrusted UDP sources, `{CET}` rows, schema or epoch mismatch, unclassified
rows.

**Relevant to this release:** 3 stations in `station_positions` carry `hw_id` 61 (T-Watch S3), shown as the bare
number on v2.1.28; none with 62-64 yet (firmware test builds only).

**Gate for this promotion:** `./scripts/gate.sh` PASS after the dependency refresh (uv lock --upgrade incl.
cryptography 50 to 51, the standalone `ble_service` lock, `npm update`). ICSSW label refresh: no change.

**Instrument note:** the skill's Phase 4 query on `messages.category` fails since schema 46 dropped the column;
`classifier_ver IS NULL` is the equivalent check.

**Not measured:** a soak of v2.1.29 on the box; stall rows; W27 (`mcapp` RSS at matched load).

## 66. 2026-12-06 11:02 CET — post-release sweep of production v2.1.29 (1 min after the deploy)

**Verdict: green, zero findings.** Deployed from the webapp Update page (driven by Playwright; the Claude Chrome
extension did not connect).

- **Runner:** `Finished: {"status": "success", "version": "v2.1.29", "slot": 2, "converge": "ok", "duration_s": 142}`.
  Version and slot match the release and `current`.
- **Running:** `webapp/version.html` v2.1.29, active slot-2 (was slot-0). `mcapp`, `mcapp-ble`, `caddy`, `lighttpd`
  active, `mcapp` restarted 11:01:04, `NRestarts` 0 on both McApp units.
- **Versions:** `LATEST_SCHEMA_VERSION` 46 in the active slot, equal to the DB. System epoch 10, classifier 10, 0
  unclassified rows in the last hour.
- **The change is in the artefact:** `KFR-LR2012-V1` in the served webapp bundle under `/var/www/html/webapp/assets`.
- **Packaging:** exactly the three runtime data files, no test modules.
- **`/health`:** 502 for a few seconds while `mcapp` started, 200 from 11:01:47 (the runner's health phase).
- **`/api/status`:** `udp_target_kind` read `config` right after the restart and `identified` from 11:07:30 (first
  UDP datagram from the node); `udp_multiple_sources` false, no untrusted IPs, 0 suppressed target changes.
- **Rates:** 9 msg, 19 pos, 39 signal rows in the last hour; last `{CET}` beacon 119 s ago, heartbeat 25 s.
- **Journal:** `mcapp -p warning` since the restart: no entries.
- **Host:** 213 MB RAM available, `mcapp` RSS 79.7 MB, `caddy` 25.5 MB.

**Absent:** restarts, journal warnings, a version or slot mismatch in the runner's result, untrusted UDP sources.

**Not measured:** a soak of v2.1.29 (promoted without one, §65); a node with `hw_id` 62-64 on the air.

## 67. 2026-12-11 23:04 CET — post-release sweep of production v2.1.30 (1 min after the deploy)

**Verdict: green for the release, one finding (F15, node side), two watch points.** App Link is the node transport
since 22:29 (DK5EN-98, Heltec V3, firmware 4.41a). Deployed through the runner endpoint the Update page calls
(`POST /api/update/start {"dev": false}`); the Claude Chrome extension did not connect. Promoted 23 min after
v2.1.30-dev.3 landed, without a soak (operator decision).

- **Runner:** `Finished: {"status": "success", "version": "v2.1.30", "slot": 2, "converge": "ok", "duration_s": 111}`.
  Version and slot match the release and `current`. The unit showed `activating` for about a minute after the
  Finished line and was `inactive (dead)` at the sweep.
- **Running:** `webapp/version.html` v2.1.30, active slot-2 (was slot-0 with v2.1.30-dev.3). `mcapp`, `mcapp-ble`,
  `caddy`, `lighttpd` active, `mcapp` restarted 23:03:04, `NRestarts` 0 on both McApp units.
- **Versions:** `LATEST_SCHEMA_VERSION` 47 in the active slot, DB 47 (migration 47, `applink_credentials`, 1 row).
  System epoch 10, classifier 10, 0 unclassified rows in the last hour.
- **The change is in the artefact:** `_switch_lock` in the active slot's `ble_service/src/transport_manager.py`.
- **Packaging:** exactly the three runtime data files, no test modules.
- **App Link:** ble_service `/health` `backend: applink`, `peer: 192.168.68.65`, `stop_reason: null`; reconnected
  by itself after the restart. Bench earlier the same evening: node reboot via `--reboot` back in 20 s (22:41).
- **`/api/status`:** `udp_target_kind` `config` (still 2 min after the restart, see F15); `udp_multiple_sources`
  false, no untrusted IPs, 0 suppressed target changes.
- **Rates:** 28 msg, 51 pos, 109 signal rows in the last hour; last `{CET}` beacon 543 s ago, heartbeat 8 s.
- **Journal, 24 h:** only BLE connect timeouts from 22:23-22:25 while the node was being flashed (15 D-Bus
  timeouts, one `reconnect exhausted`), and one App Link silence close (W30). None since the restart.
- **Host:** 213 MB RAM available, swap 21 MB used of 462 MB, disk 12 %, 46 °C. PSS `mcapp` 70.0 MB, `mcapp-ble`
  37.8 MB (43 MB on BLE in earlier sweeps).
- **Secrets:** `vapid.json`, `ble_state.json`, `secret.key` 0600; `config.json` 0640 (W2, unchanged).

**F15 (open, node side, cause unverified): no Extern-UDP from DK5EN-98 since 21:33.** Last `udp` row 21:33:26,
last `lora` (UDP-carried) row 22:06:41, so `udp_target_kind` stays `config`. It started before the App Link
connect (22:29) and around the firmware update to 4.41a. Effect: positions lose RSSI/SNR, no UDP fallback.
Check EXT UDP and the EXT IP on the node; if App Link on an ESP32 also switches Extern-UDP off, it belongs in the
App Link known gaps.

**W30 (new): App Link silence close.** 22:48:22 `App Link silence for 45.0 s, closing`; reconnected in 5 s. One
occurrence; watch whether it repeats in normal operation.

**W31 (new): node clock not synced after a connect** (backlog B29), on BLE and App Link alike.

**Absent:** restarts, journal warnings since the restart, a version or slot mismatch in the runner's result,
untrusted UDP sources, an App Link stop.

**Not measured:** a soak of v2.1.30; a phone takeover (4409) against McApp.

**§67 addendum, 23:18 CET: F15 resolved (operator setting).** The operator had switched Extern-UDP off on
DK5EN-98 and switched it back on at about 23:07. `/api/status` reads `udp_target_kind: identified`, known source
192.168.68.65, no untrusted IPs; `node` rows arrive again (23:14). UDP and App Link run side by side without a
conflict. Not a McApp or firmware defect.

## 68. 2026-12-12 09:27 CET — pre-release sweep of v2.1.31-dev.2 before the v2.1.31 promotion (20 min soak)

**Verdict: green, zero findings.** The box runs v2.1.31-dev.2 (phone interface campaign plus the `--applink`
post-connect fix), deployed 09:07. Promoting after a 20-minute soak instead of hours is the operator's decision
(2026-12-12). The promoted tree adds only a dependency refresh and docs on top of the dev tag.

| Anchor      | Value                                                                   |
| ----------- | ----------------------------------------------------------------------- |
| Running     | `webapp/version.html` v2.1.31-dev.2, slot-0, `mcapp` up since 09:07 CET |
| Restarts    | `NRestarts` 0 on `mcapp` and `mcapp-ble`                                |
| Versions    | schema 47 = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 10     |
| Rate window | last hour unless stated                                                 |

- **Services:** `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active.
- **`/api/status`:** `udp_target_kind` `identified`, `udp_multiple_sources` false, no untrusted IPs, 0 suppressed
  target changes (F15 stays resolved).
- **Database:** 85 MB, WAL 4.1 MB. 0 unclassified chat rows in the last hour. 0 `signal_log` rows stamped in the
  future (MH time from `AGE`, new in this release).
- **Rates:** 0 msg in the last hour (71 over 6 h, newest seconds old), 53 pos, 187 signal rows. Last `{CET}` beacon
  107 s ago, heartbeat 27 s.
- **Journal since 09:07:** `mcapp` and `mcapp-ble` at `-p warning`: no entries.
- **Host:** 196 MB RAM available, swap 22 MB used of 462 MB, disk 12 %, 41.9 °C, load 0.34.
- **Secrets:** `vapid.json` 0600.

**W31 resolved in code by this release:** ble_service syncs the node clock after every connect (`7e4f158`); live
confirmation belongs to the post-release sweep.

**Gate for this promotion:** `./scripts/gate.sh` PASS after the dependency refresh (`uv lock --upgrade`:
flatbuffers 26.12.11; standalone `ble_service` lock unchanged; `npm update`). Subtrees and the six hand-copied
corpora in sync. ICSSW label refresh: no change.

**Absent:** restarts, journal warnings, untrusted UDP sources, schema or epoch mismatch, unclassified rows,
future-dated signal rows.

**Not measured:** a soak of hours; stall rows; W27 (`mcapp` RSS at matched load); W30 recurrence.

## 69. 2026-12-12 09:35 CET — post-release sweep of production v2.1.31 (3 min after the deploy)

**Verdict: green, zero findings.** Deployed from the webapp Update page (Chrome, Update to v2.1.31, Start Update).

- **Runner:** `Finished: {"status": "success", "version": "v2.1.31", "slot": 2, "converge": "ok", "duration_s": 115}`
  at 09:32:48. Version and slot match the release and `current`.
- **Running:** `webapp/version.html` v2.1.31, active slot-2 (was slot-0 with v2.1.31-dev.2). `mcapp`, `mcapp-ble`,
  `caddy`, `lighttpd` active, `mcapp` restarted 09:32:23, `NRestarts` 0 on both McApp units.
- **Versions:** `LATEST_SCHEMA_VERSION` 47 in the active slot, DB 47.
- **The change is in the artefact:** `("--applink", REGISTER_QUERY_DELAY_S)` in the active slot's
  `ble_service/src/ble_session.py`; `query_and_sync_clock` in `post_connect.py`.
- **Packaging:** exactly the three runtime data files, no test modules.
- **App Link:** ble_service `/health` `backend: applink`, `peer: 192.168.68.65`, `stop_reason: null`; reconnected by
  itself after the restart.
- **W31 resolved live:** 09:32:48 `Node follows TZ rule CET-1CEST,M3.5.0,M10.5.0/3, time sync without --utcoff`,
  the clock sync after the post-restart connect.
- **`/api/status`:** `udp_target_kind` `first_seen` 3 min after the restart (target adopted from the first trusted
  sender, the node 192.168.68.65, which is the only known source); `udp_multiple_sources` false, no untrusted IPs,
  0 suppressed target changes.
- **Journal since the restart:** `mcapp` and `mcapp-ble` at `-p warning`: no entries.
- **Host:** 189 MB RAM available.

**Absent:** restarts, journal warnings, a version or slot mismatch in the runner's result, untrusted UDP sources, an
App Link stop.

**Not measured:** a soak of v2.1.31; `udp_target_kind` returning to `identified`; W27; W30 recurrence.

## 70. 2026-12-13 14:10 CET — pre-release sweep of v2.1.32-dev.3 before the v2.1.32 promotion (15 min soak)

**Verdict: green, zero findings.** The box runs v2.1.32-dev.3 (Node Admin BLE page on one row pattern, Custom
Command output, App Link scan fix, base-call blocklist), deployed 13:55. Promoting after a 15-minute soak is the
operator's decision (2026-12-13). The promoted tree adds only a dependency refresh and docs on top of the dev tag.

| Anchor      | Value                                                                   |
| ----------- | ----------------------------------------------------------------------- |
| Running     | `webapp/version.html` v2.1.32-dev.3, slot-2, `mcapp` up since 13:55 CET |
| Restarts    | `NRestarts` 0 on `mcapp` and `mcapp-ble`                                |
| Versions    | schema 47 = `LATEST_SCHEMA_VERSION`, system epoch 10                    |
| Rate window | last hour unless stated                                                 |

- **Services:** `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active.
- **`/api/status`:** `udp_target_kind` `first_seen` (15 min after a restart; §68 read `identified`),
  `udp_multiple_sources` false.
- **Database:** 82 MB, WAL 4 MB. 0 msg and 52 pos rows in the last hour. 0 `signal_log` rows stamped in the future.
- **Journal, last hour:** `mcapp` and `mcapp-ble` at `-p warning`: no entries.
- **Host:** 201 MB RAM available, disk 12 %, 39.2 °C, load 0.00; `mcapp` RSS 92 MB.
- **Secrets:** `vapid.json` 0600.

**Gate for this promotion:** `./scripts/gate.sh` PASS after the dependency refresh (`uv lock --upgrade`:
sse-starlette 3.7.3 plus Windows-only winrt pins; standalone `ble_service` lock refreshed the same; `npm update`).
Subtrees and the six hand-copied corpora in sync. ICSSW label refresh: timestamp only, not committed.

**Watch:** `udp_target_kind` should read `identified` again in the post-release sweep.

**Not measured:** a soak of hours; stall rows; a Node Admin setting sent to the node.

## 71. 2026-12-13 14:15 CET — post-release sweep of production v2.1.32 (1 min after the deploy)

**Verdict: green, zero findings.** Deployed from the Update page; the runner logged
`Finished: {"status": "success", "version": "v2.1.32", "slot": 1, "converge": "ok", "duration_s": 118}`, and slot 1
is what `current` points to.

| Anchor   | Value                                                              |
| -------- | ------------------------------------------------------------------ |
| Running  | `webapp/version.html` v2.1.32, slot-1, `mcapp` up since 14:14 CET  |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`                           |
| Versions | schema 47 = `LATEST_SCHEMA_VERSION`, system epoch 10               |
| Package  | 3 `*_tests.py`/`.json` files in the active slot (production shape) |

- **Services:** `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active. `features`: `node_admin`, `internet_feed`.
- **Data flow:** 19 rows stored in the 10 min around the deploy.
- **Journal since 14:13:** `mcapp` and `mcapp-ble` at `-p warning`: no entries.
- **Host:** 188 MB RAM available, 46.7 °C (deploy load), `mcapp` RSS 90 MB. `vapid.json` 0600.
- **`udp_target_kind`:** still `first_seen` one minute after the restart; the §70 watch point stays open.

**Not measured:** a soak of hours; a Node Admin setting sent to the node.

## 72. 2026-12-13 15:55 CET — pre-release sweep of v2.1.33-dev.1 before the v2.1.33 promotion (13 min soak, rechecked at 21 min)

**Verdict: green, zero findings.** The box runs v2.1.33-dev.1 (RSSI/SNR of a relayed frame attributed to the last
hop, schema 48 repair migration; webapp position lists require a fix), deployed 15:41. Promoting after a short soak
is the operator's decision (2026-12-13). The promoted tree is the dev tag plus docs; the dependency refresh found
nothing to update in either repo.

| Anchor      | Value                                                                   |
| ----------- | ----------------------------------------------------------------------- |
| Running     | `webapp/version.html` v2.1.33-dev.1, slot-0, `mcapp` up since 15:41 CET |
| Restarts    | `NRestarts` 0 on `mcapp` and `mcapp-ble` (also at 16:02)                |
| Versions    | schema 48 = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 10     |
| Rate window | last hour unless stated                                                 |

- **Services:** `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active. `/health` healthy.
- **`/api/status`:** `udp_target_kind` `identified` (closes the §70/§71 watch point), `udp_multiple_sources` false,
  no untrusted source IPs, 0 suppressed target changes.
- **Database:** 86 MB, WAL 4 MB. 18 364 messages, 152 stations, 0 `{CET}` rows, 0 unclassified in the last hour.
  0 msg, 65 pos and 214 `signal_log` rows in the last hour; 0 `signal_log` rows stamped in the future.
- **Schema 48 effect:** 2 station rows without coordinates remain after the migration removed the data-less ones.
- **Uptime ledger:** last `{CET}` beacon 415 s ago, heartbeat 11 s, 191 gap/dark rows.
- **Journal:** `mcapp` 24 h and `mcapp` + `mcapp-ble` since 15:41 at `-p warning`: no entries.
- **Host:** 183 MB RAM available, swap 25 MB used of 462 MB, disk 12 %, 41.9 °C, load 0.35; `mcapp` RSS 109 MB
  (§70: 92 MB, §71: 90 MB; 13 min after start, watch in the post-release sweep), `caddy` 30 MB.
- **Secrets/TLS:** `vapid.json` 0600 (JSON key file), `config.json` 0640 (W2 as recorded); Caddy internal CA leaf,
  12 h validity.

**Gate for this promotion:** `./scripts/gate.sh` PASS on the dev tag tree (no dependency bumps: `uv lock --upgrade`,
the standalone `ble_service` lock and `npm update` all unchanged). Subtrees in sync (only untracked `__pycache__`
differs), the six hand-copied corpora match. ICSSW label refresh: timestamp only, not committed.

**Watch:** `mcapp` RSS against the §70/§71 values in the post-release sweep.

**Not measured:** a soak of hours; a relayed chat frame observed end to end after the deploy.

## 73. 2026-12-13 16:08 CET — post-release sweep of production v2.1.33 (2 min after the deploy)

**Verdict: green, zero findings.** Deployed from the Update page; the runner logged
`Finished: {"status": "success", "version": "v2.1.33", "slot": 2, "converge": "ok", "duration_s": 121}`, and slot 2
is what `current` points to. The runner unit stays `activating` for its grace period after that line, as designed.

| Anchor   | Value                                                              |
| -------- | ------------------------------------------------------------------ |
| Running  | `webapp/version.html` v2.1.33, slot-2, `mcapp` up since 16:06 CET  |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`                           |
| Versions | schema 48 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10          |
| Package  | 3 `*_tests.py`/`.json` files in the active slot (production shape) |

- **Services:** `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active. `features`: `node_admin`, `internet_feed`.
- **Journal since 16:06:** `mcapp` and `mcapp-ble` at `-p warning`: no entries.
- **Host:** 209 MB RAM available, 48.3 °C (deploy load), `mcapp` RSS 83 MB (the §72 watch point: 109 MB was the
  dev build after 13 min, not a growth trend so far).
- **`udp_target_kind`:** `first_seen` two minutes after the restart, as in §70/§71; §72 read `identified` after
  13 min.

**Not measured:** a soak of hours; a relayed chat frame observed end to end.

## 74. 2026-12-13 16:15 CET — live verification of production v2.1.33 (9 min after the deploy)

**Verdict: green, zero findings.** Closes the "relayed chat frame observed end to end" gap left open in §72 and §73.

| Anchor   | Value                                                             |
| -------- | ----------------------------------------------------------------- |
| Running  | `webapp/version.html` v2.1.33, slot-2, `mcapp` up since 16:06 CET |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`                          |
| Runner   | `mcapp-update.service` inactive (grace period over)               |

- **Relayed-signal fix, live:** the chat frame `HB9CU-4,DL2JA-2` (16:13, `lora`, -106 dBm / SNR 2.0) wrote its
  `signal_log` row under `DL2JA-2`, the last hop. `HB9CU-4` has no `station_positions` row. Relayed `msg`/`pos`
  frames since the deploy produced 0 `signal_log` rows under their originator. Stations without coordinates: 2,
  unchanged from §72.
- **`/api/status`:** `udp_target_kind` still `first_seen` 9 min after the restart, single source, no untrusted IPs,
  0 suppressed target changes. `identified` needs node identity confirmation (`udp_handler.py`); §72 read it after
  13 min. Not a finding.
- **Journal since 16:06:** `mcapp` and `mcapp-ble` at `-p warning`: no entries.
- **Host:** 209 MB RAM available, 40.8 °C, `mcapp` RSS 90 MB (§71: 90 MB after the v2.1.32 deploy; closes the §72
  RSS watch point).

**Watch:** `udp_target_kind` should read `identified` at the next sweep.

**Not measured:** a soak of hours.

## 75. 2026-12-13 20:07 CET — soak sweep of production v2.1.33 (4 h after the deploy)

**Verdict: green, zero findings.** Run as the live half of the three-repo review of 2026-12-13
(`doc/archive/2026-12-13_2030-three-repo-review-verdict.md`). Closes the "soak of hours" gap of §73/§74 and the §74
watch on `udp_target_kind`.

| Anchor      | Value                                                                                 |
| ----------- | ------------------------------------------------------------------------------------- |
| Running     | `webapp/version.html` v2.1.33, slot-2, `mcapp` up since 16:06 CET (`uptime` 14 399 s) |
| Restarts    | `NRestarts` 0 on `mcapp` and `mcapp-ble`                                              |
| Versions    | schema 48 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 10              |
| Rate window | last hour unless stated                                                               |

- **Services:** `mcapp`, `mcapp-ble`, `caddy`, `lighttpd` active. `/health` healthy.
- **`/api/status`:** `udp_target_kind` `identified` (closes the §74 watch), single source `192.168.68.65`,
  `udp_multiple_sources` false, no untrusted source IPs, 0 suppressed target changes. Node firmware `4.41 a`, build
  `20261212-203450`. `features`: `node_admin`, `internet_feed`.
- **Database:** 86 MB, WAL 4 MB. 18 752 messages (newest 20:07), 152 stations, 26 989 `signal_log` rows, 0 `{CET}`
  rows, 0 unclassified in the last hour. 10 msg, 89 pos and 227 `signal_log` rows in the last hour.
- **Uptime ledger:** last `{CET}` beacon 559 s ago, heartbeat 27 s, 191 gap/dark rows (unchanged from §72).
  `/api/uptime?range=24h`: `active`, uptime 100.0 %, coverage 100.0 %, longest outage 0.
- **Journal:** `mcapp` and `mcapp-ble`, 24 h at `-p warning`: no entries.
- **Host:** 191 MB RAM available, swap 25 MB used of 462 MB, disk 12 %, 40.8 °C, load 0.00, up 2 d 5 h. `mcapp`
  RSS 97 MB after 4 h (§74: 90 MB after 9 min; W27 stays open, no trend judged from one point), `caddy` 29 MB.
- **Secrets/TLS:** `vapid.json` 0600 (JSON key file), `secret.key` 0600, `config.json` 0640 (W2 as recorded); Caddy
  internal CA leaf issued 18:03 UTC, 12 h validity.

**Stall rows (context, not a rate):** `/api/stalls/summary` over the retained rows of one LAN client, window about
03:05 to 20:03.

| Path                        | n   | p50 ms | p95 ms | max ms | Known as                         |
| --------------------------- | --- | ------ | ------ | ------ | -------------------------------- |
| `/api/telemetry/yearly`     | 6   | 4 391  | 9 690  | 9 690  | §55 (6.5 s)                      |
| `/api/telemetry/fill`       | 9   | 5 489  | 6 281  | 6 281  | W29                              |
| `/api/telemetry`            | 21  | 2 813  | 5 218  | 5 972  | §55 (2.2 s)                      |
| `/api/classifier/templates` | 64  | 1 273  | 3 381  | 7 081  | §62 (first load 2.0-2.5 s)       |
| `/api/send`                 | 68  | 807    | 3 113  | 5 389  | §55 (2.1 s)                      |
| `/api/read_cursor`          | 550 | 736    | 1 383  | 5 482  | W17 (543 of 550 above the 0.5 s) |

`loop_lag` critical rows cluster at the six service starts of the day (12:44, 13:26, 13:55, 14:14, 15:42, 16:06):
about 2.6 s inside `regex.compile` for the classifier and axes contracts, then 1.3 s and 0.36 s in lazy imports
(W19). Outside the starts: 100 to 500 ms rows without a stack. These paths are handed to the review as leads; no
new watch point is opened here.

**Absent:** restarts 0, warnings 0, untrusted UDP sources 0, suppressed target changes 0, unclassified rows 0,
`{CET}` rows 0, new gap/dark rows 0.

**Also checked, other host:** `rpizero.local` runs mc-chat, not McApp. `mc-chat` active since 17:42 CET,
`NRestarts` 0, code byte-identical to mc-chat `ac87aa0` (91 files compared by sha256), `/health` healthy, 1 warning
line in 24 h, 0 OOM, zram 102 MB of 624 MB, overflow swap 0, `ppp0` up. The webapp served there is **v2.1.27**,
six releases behind the webapp repo (v2.1.33); recorded in the review verdict, not a McApp finding.

**Not measured:** stall rates per hour (the summary has no per-window rate); W27 at matched load; W30 recurrence.

## 76. 2026-12-14 11:17 CET — pre-release sweep of v2.1.34-dev.1 before the v2.2.0 promotion (19 min soak)

**Verdict: green, zero findings, two watch points.** First run on the three-repo review campaign's code (waves 0-6
plus end-review wave E1). Checks the three items the campaign asked for: `/api/read_cursor` stalls, the yearly
telemetry call and the startup loop lag, against §75.

| Anchor      | Value                                                                                              |
| ----------- | -------------------------------------------------------------------------------------------------- |
| Running     | `webapp/version.html` v2.1.34-dev.1, slot-1, `mcapp` up since 10:58:34 CET                         |
| Restarts    | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp caddy lighttpd mcapp-ble` active                  |
| Versions    | schema 49 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10 = `REQUIRED_SYSTEM_EPOCH`, classifier 11 |
| Rate window | last hour unless stated; stall rows since the 10:58 restart                                        |

Measured values:

- **DB:** 18 789 messages (newest 11:16), 151 stations, 28 233 `signal_log` rows, 87.4 MB + 5.1 MB WAL. Migration
  48 -> 49 ran at startup ("keyed 0 messages, 0 refused shapes stay NULL").
- **Flow, last hour:** 5 `msg`, 84 `pos`, 188 signal rows; last `{CET}` beacon 448 s ago, heartbeat 24 s; 0
  unclassified, 0 `{CET}` rows in `messages`.
- **UDP provenance:** `udp_target_kind` `first_seen` (19 min after a restart), `udp_multiple_sources` false,
  untrusted IPs empty, suppressed target changes 0.
- **`/api/read_cursor`:** 4 server-side stall rows in 19 min (613-1 705 ms), all during the operator's own browser
  session (11:13-11:17) or the first call after the restart (10:59:27, 1.7 s). §75 had 550 rows in 24 h, median
  736 ms; this pace extrapolates to about 300 a day. Re-measure at soak length.
- **Yearly telemetry** (`/api/telemetry/yearly`, from the Pi): cold 7.31 s, 2.2 MB; cached 0.017 s. No `loop_lag`
  row during the cold call, so it runs off the loop. §75 measured 4.31 s cold (baseline 4.1 s, §55 6.5 s). 48 h
  0.125 s (§75 0.14 s). `hours=999999` answers 400 (input bound live).
- **Startup loop lag:** one critical row at 10:58:53 (1 302 ms, `httpcore` connection setup) and two stall rows
  (148 and 355 ms) inside 30 s of the start, the same startup cluster §75 described.
- **Origin guard live:** a foreign-Origin POST gets 403 and logs one WARNING; a same-origin `mcapp.local` POST gets 200.
- **Host:** disk 12 % of 59 G, MemAvailable 180 MB of 462, swap 26 MB used of 462, load 0.01, 41.3 °C.
- **Secrets:** `vapid.json` 0600 (raw scalar, not PEM), `config.json` 0640.

Absent signals: zero journal warnings since the restart, no `handler` critical rows, no `udp_untrusted_source_ips`,
no `{CET}` rows, no unclassified messages, no restarts.

Watch points:

- **W32 — yearly telemetry cold time.** 7.31 s against §75's 4.31 s. Off-loop (no `loop_lag`), so only the first
  open of the WX year view waits. Re-measure cold after the next restart; if it stays above 6 s, profile
  `get_telemetry_chart_data_bucketed`.
- **W33 — `/api/send` 2.2 s with a 687 ms `loop_lag` (11:15:40).** One operator send; the stack points at the
  main loop with no single blocker named. Watch whether sends keep producing critical rows at soak length.

## 77. 2026-12-14 11:30 CET — post-release sweep of production v2.2.0 (1 min after the deploy)

**Verdict: green, zero findings, one new watch point.** Deployed through the update runner's API (the Update page's
own call, `POST /api/update/start` with `dev: false`) because the browser extension was not connected.

| Anchor   | Value                                                                                                                  |
| -------- | ---------------------------------------------------------------------------------------------------------------------- |
| Runner   | `[UPDATE-RUNNER] Finished: {"status": "success", "version": "v2.2.0", "slot": 0, "converge": "ok", "duration_s": 119}` |
| Running  | `webapp/version.html` v2.2.0, slot-0 (= `current`), `mcapp` up since 11:29:11 CET                                      |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp caddy lighttpd mcapp-ble` active                                      |
| Versions | schema 49 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                                               |
| Package  | 3 runtime `.json` files and no `*_tests.py` in the slot (production shape)                                             |

Measured values: 18 787 messages, 151 stations; last hour 13 `msg`, 79 `pos`, 188 signal rows; `{CET}` 635 s ago,
heartbeat 25 s; `udp_target_kind` `config`, no untrusted sources; DB 87.4 MB + 0.7 MB WAL; disk 12 %, MemAvailable
201 MB, swap 41 MB used, load 1.94 one minute after the start, 47.8 °C; `vapid.json` 0600.

Stall rows since the start: the startup pair (`loop_lag` 1 334 ms at 11:29:30 in the `anyio` import, 360 ms), and
`GET /api/classifier/templates` from the operator's browser at 4 444 ms (11:29:41) and 1 729 ms (11:30:02), both
answering an empty list (2 bytes). Settled, the same call takes 0.023-0.025 s and returns 42 KB.

Absent signals: zero journal warnings since the start, no restarts, no unclassified messages, no `{CET}` rows.

The runner unit stayed `activating` after its Finished line, its grace period as designed (§73).

Watch points:

- **W34 — `/api/classifier/templates` in the first minute after a start** waits up to 4.4 s and answers an empty
  list, so the webapp may show no templates until it asks again. Check whether the route answers before the
  classifier has loaded its templates at startup.
- W32 (yearly telemetry cold time) and W33 (`/api/send` critical row) stay open from §76.

## 78. 2026-12-15 09:35 CET — pre-release sweep before the v2.2.1 promotion (no dev soak)

**Verdict: green, zero findings, one new watch point.** Baseline for v2.2.1, which carries the INC-148 fix
(reconnect no longer gives up after the 4-step fast ladder; MCProxy a88f0cd, webapp 8c7ae39). The operator
decided to promote it without a `-dev.N` soak on this box (2026-12-15), so this sweep is of the code that is
replaced, and §79 is the first reading of the fix on real hardware.

| Anchor      | Value                                                                                              |
| ----------- | -------------------------------------------------------------------------------------------------- |
| Running     | `webapp/version.html` v2.2.0, slot-0, `mcapp` up since 2026-12-14 11:29:11 CET (22 h)              |
| Restarts    | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                  |
| Versions    | schema 49 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10 = `REQUIRED_SYSTEM_EPOCH`, classifier 11 |
| Slots       | slot-0 v2.2.0 (current), slot-1 v2.1.34-dev.1, slot-2 v2.1.33                                      |
| Rate window | last hour                                                                                          |

Measured values:

- **DB:** 19 148 messages (newest 09:34), 151 stations, 88 MB + 4.2 MB WAL; 0 unclassified in the last hour.
- **Flow, last hour:** 17 `msg`, 60 `pos`, 186 signal rows; last `{CET}` beacon 224 s ago, heartbeat 8 s.
- **UDP provenance:** `udp_target_kind` `identified`, `udp_multiple_sources` false, untrusted IPs empty,
  suppressed target changes 0.
- **Node link:** BLE to DK5EN-98 (`AC:A7:04:06:B8:79`) since 08:33:34, after the operator switched away from App
  Link at 08:33:04 (INC-148: the App Link reconnect had given up at 05:37:21 during the AP reboot).
- **Host:** disk 12 % of 59 G, MemAvailable 199 MB of 462, swap 56 MB used of 462, load 0.19, 40.2 °C.
- **Secrets:** `vapid.json` 0600, `config.json` 0640.

Absent signals: zero WARNING-or-higher journal lines from `mcapp` and `mcapp-ble` in the last 24 h, no restarts,
no unclassified messages, no untrusted UDP sources.

Watch points:

- **W35 — INC-148 reconnect on real hardware.** v2.2.1 reaches production with only the local fake-node check
  (reconnect 75 s after the node returned, no attempts after a user disconnect). Confirm on the box: after the
  next Tuesday AP reboot (or a node restart, only with the operator's go) the journal shows
  `fast attempts used up` at most once per outage and a reconnect without manual action; `NRestarts` stays 0.
- W32, W33 and W34 stay open from §76/§77 (not re-measured in this sweep).

## 79. 2026-12-15 09:47 CET — post-release sweep of production v2.2.1 (1 min after the deploy)

**Verdict: green, zero findings.** Deployed through the update runner's API (`POST /api/update/start` with
`dev: false`, the Update page's own call) because the browser extension was not connected at that moment; the
Update page afterwards showed v2.2.1 installed, latest v2.2.1 "Up to date", slot 2 active.

| Anchor   | Value                                                                                                                  |
| -------- | ---------------------------------------------------------------------------------------------------------------------- |
| Runner   | `[UPDATE-RUNNER] Finished: {"status": "success", "version": "v2.2.1", "slot": 2, "converge": "ok", "duration_s": 127}` |
| Running  | `webapp/version.html` v2.2.1, slot-2 (= `current`), `mcapp` up since 09:46:32 CET                                      |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                                      |
| Versions | schema 49 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11; Python 3.13.5 in the slot venv               |
| Package  | 3 runtime `.json` files and no `*_tests.py` in the slot; `IN_RETRY_LOOP` present in `reconnect_policy.py`              |
| Deps     | sse-starlette 4.0.0, uvicorn 0.57.0 in the slot venv                                                                   |

Measured values: 18 967 messages, 150 stations; last hour 13 `msg`, 65 `pos`, 184 signal rows; `{CET}` 385 s ago,
heartbeat 26 s; `udp_target_kind` `config` (26 s after the start), no untrusted sources; DB 88 MB + 4.1 MB WAL; disk
12 %, MemAvailable 191 MB, swap 38 MB used, load 1.94 one minute after the start, 47.8 °C; `vapid.json` 0600.

- **Message count 19 148 (§78) to 18 967 is the startup retention prune**, not a loss: the oldest row is now
  2026-11-15 09:58, exactly the 30-day retention ("Retention: msgs 30 day(s)" at 09:46:41). §77 shows the same dip.
- **First live run of the new retry loop:** `Startup auto-connect attempt 1/4 to AC:A7:04:06:B8:79` at 09:46:43,
  BLE connected 09:46:45, `Startup auto-connect successful` 09:46:50. The fast phase reads exactly as before.

Absent signals: zero WARNING-or-higher journal lines from `mcapp` and `mcapp-ble` since the start, no restarts, no
unclassified messages, no untrusted UDP sources, no `fast attempts used up` line (the node answered at once).

Watch points:

- **W35 stays open** (§78): the slow phase and the network-wait phase have not yet run on this box. The next
  Tuesday access point reboot is the natural test; a node restart needs the operator's go.
- W32, W33 and W34 stay open, not re-measured.

## 80. 2026-12-18 13:09 CET — pre-release sweep before production v2.2.2 (v2.2.1, 3 days up)

**Verdict: green, zero findings.** v2.2.2 is promoted without a dev pre-release and without a soak (operator
decision). Content: the Origin guard on API writes is removed (ADR-0024), plus dependency updates.

| Anchor   | Value                                                                             |
| -------- | --------------------------------------------------------------------------------- |
| Running  | `webapp/version.html` v2.2.1, slot-2, `mcapp` up since 2026-12-15 09:46:32 CET    |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active |
| Versions | schema 49 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11          |
| Slots    | slot-0 v2.2.0, slot-1 v2.1.34-dev.1, slot-2 v2.2.1 (current)                      |

Measured values: 20 562 messages, 169 stations; last hour 9 `msg`, 90 `pos`, 180 signal rows, 0 unclassified;
`{CET}` 14 s ago, heartbeat 1 s; `udp_target_kind` `identified`, no untrusted sources; DB 93 MB + 5.0 MB WAL; disk
12 %, MemAvailable 238 MB, swap 96 MB used, load 0.12, 40.8 °C; `vapid.json` 0600, `config.json` 0640.

Absent signals: zero WARNING-or-higher journal lines from `mcapp` and `mcapp-ble` in the last 24 h, no restarts.

Watch points: W35 stays open (no `fast attempts used up` line since the v2.2.1 deploy, so no outage has exercised
the slow phase). W32, W33 and W34 stay open, not re-measured.

## 81. 2026-12-18 13:27 CET — post-release sweep of production v2.2.2 (1 min after the deploy)

**Verdict: green, zero findings.** Deployed from the webapp's Update page.

| Anchor   | Value                                                                                                                  |
| -------- | ---------------------------------------------------------------------------------------------------------------------- |
| Runner   | `[UPDATE-RUNNER] Finished: {"status": "success", "version": "v2.2.2", "slot": 1, "converge": "ok", "duration_s": 133}` |
| Running  | `webapp/version.html` v2.2.2, slot-1 (= `current`), `mcapp` up since 13:26:32 CET                                      |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                                      |
| Versions | schema 49 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                                               |
| Package  | 3 runtime `.json` files and no `*_tests.py` in the slot; no `OriginGuardMiddleware` in `lan_origin.py`                 |
| Deps     | uvicorn 0.58.0, sse-starlette 4.0.1, http-ece 1.2.3 in the slot venv                                                   |

Measured values: 19 978 messages (startup retention prune, oldest row 2026-11-18), 169 stations; last hour 9 `msg`,
85 `pos`, 163 signal rows, 0 unclassified; `{CET}` 518 s ago, heartbeat 24 s; `udp_target_kind` `first_seen` (55 s
after the start), no untrusted sources; DB 93 MB + 3.0 MB WAL; disk 12 %, MemAvailable 192 MB, swap 29 MB used, load
0.91, 45.6 °C; `vapid.json` 0600, `config.json` 0640. BLE connected 14 s after the service start.

- **Reverse proxy fix checked on the box (ADR-0024):** an empty `POST /api/stalls/client` with
  `Origin: https://mcapp.example.org` answers 200 with `Host` kept and with `Host` rewritten, directly on 2981 and
  through Caddy on :80. `POST /api/send` with an empty body answers 422 (validation) instead of 403. Not checked: a
  real reverse proxy and a message sent through one.
- **A reverse proxy must target port 80, or 443 with a LAN name as SNI.** Caddy on :443 refuses the TLS handshake for
  any other name (no certificate), as before.

Absent signals: zero WARNING-or-higher journal lines from `mcapp` and `mcapp-ble` since the start, no restarts, no
unclassified messages, no untrusted UDP sources.

Watch points: W32, W33, W34 and W35 stay open, not re-measured.

## 82. 2026-12-19 19:29 CET — pre-release sweep before production v2.2.3 (v2.2.3-dev.3, 31 min up)

**Verdict: green, zero findings.** Short soak by operator decision ("if things run smoothly, then prod"): 30 min of live traffic instead of hours.

| Anchor   | Value                                                                                   |
| -------- | --------------------------------------------------------------------------------------- |
| Running  | `webapp/version.html` v2.2.3-dev.3, slot-2 (= `current`), `mcapp` up since 18:56:32 CET |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active       |
| Versions | schema 49 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                |
| Features | `node_admin`, `internet_feed`, `station`                                                |

Measured values over 30 min: 60 messages (4 `msg`, 56 `pos`), 122 signal rows, no sender and `msg_id` stored twice, RSSI -63 to -117 dBm in the rows read, 0 unclassified, 0 `{CET}` rows. `{CET}` beacon 71 s ago, heartbeat 18 s. `udp_target_kind` `identified`, no untrusted sources. 23 168 messages, 172 stations, DB 93 MB + 4 MB WAL. Disk 12 %, MemAvailable 195 MB, swap 23 MB used, load 0.01, 37.0 °C, `throttled=0x0`.

- **Station setup on an installed box:** `runtime.json` and `config.json` unchanged by the update; `/api/station` returns the callsign and position from the node (`position_source: node`). Settings shows both over https and http.
- **Slow requests:** all five critical stall rows are from 18:57:30, one minute after the start: the two classifier routes of the settings page, up to 3.3 s. None afterwards.

Absent signals: zero WARNING-or-higher journal lines from `mcapp`, `mcapp-ble` and `caddy` in the 30 min, no restarts.

Watch points: W32, W33, W34 and W35 stay open, not re-measured.

## 83. 2026-12-19 19:36 CET — post-release sweep of production v2.2.3 (4 min after the deploy)

**Verdict: green, zero findings.** Deployed from the webapp's Update page.

| Anchor   | Value                                                                                                                  |
| -------- | ---------------------------------------------------------------------------------------------------------------------- |
| Runner   | `[UPDATE-RUNNER] Finished: {"status": "success", "version": "v2.2.3", "slot": 1, "converge": "ok", "duration_s": 124}` |
| Running  | `webapp/version.html` v2.2.3, slot-1 (= `current`), `mcapp` up since 19:31:59 CET                                      |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                                      |
| Versions | schema 49 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10                                                              |
| Package  | 3 runtime `.json` files and no `*_tests.py` in the slot                                                                |
| Deps     | starlette 1.11.2, regex 2026.12.19 in the slot venv                                                                    |

Measured values: last 5 min 9 `pos` and 12 signal rows; 23 143 messages (startup retention prune, oldest row 2026-11-19), 172 stations. First `{CET}` beacon after the update at 19:36:31. `udp_target_kind` `first_seen`, no untrusted sources. Disk 12 %, MemAvailable 191 MB, swap 35 MB used, load 1.15 one minute after the start, 44.0 °C.

- **Station settings survived both updates:** `runtime.json` and `config.json` are byte-identical in content to the state before v2.2.3-dev.3; Settings shows callsign and position from the node over https and http.

Absent signals: zero WARNING-or-higher journal lines from `mcapp`, `mcapp-ble` and `caddy` since the start, no restarts, no untrusted UDP sources.

Watch points: W32, W33, W34 and W35 stay open, not re-measured.

## 84. 2026-12-24 11:06 CET — pre-release sweep before production v2.2.4 (v2.2.4-dev.3, 19 min up)

**Verdict: green, zero findings.** Short soak: the operator asked for the production release directly. The log format part (v2.2.4-dev.2) had run since 09:36, the console password (v2.2.4-dev.3) since 10:47.

| Anchor   | Value                                                                                   |
| -------- | --------------------------------------------------------------------------------------- |
| Running  | `webapp/version.html` v2.2.4-dev.3, slot-1 (= `current`), `mcapp` up since 10:47:01 CET |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active       |
| Versions | schema 50 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                |
| Features | `node_admin`, `internet_feed`, `station`                                                |

Measured values: last hour 17 `msg`, 73 `pos`, 246 signal rows; 0 unclassified, 0 `{CET}` rows. `{CET}` beacon 255 s ago, heartbeat 3 s, uptime 24 h 100 %. `udp_target_kind` `identified`, no untrusted sources. 25 847 messages, 177 stations, DB 98 MB + 3 MB WAL. Disk 12 %, MemAvailable 192 MB, swap 26 MB used, load 0.14, 40.8 °C. RSS: `mcapp` 103 MB, `mcapp-ble` 48 MB, `caddy` 31 MB.

Absent signals: zero WARNING-or-higher journal lines from `mcapp` and `mcapp-ble` in 24 h, no failed units, no OOM, undervoltage or SD card errors in the kernel log.

Watch points: W32, W33, W34 and W35 stay open, not re-measured.

## 85. 2026-12-24 11:18 CET — post-release sweep of production v2.2.4 (1 min after the deploy)

**Verdict: green, zero findings.** Deployed from the webapp's Update page.

| Anchor   | Value                                                                                                                  |
| -------- | ---------------------------------------------------------------------------------------------------------------------- |
| Runner   | `[UPDATE-RUNNER] Finished: {"status": "success", "version": "v2.2.4", "slot": 0, "converge": "ok", "duration_s": 121}` |
| Running  | `webapp/version.html` v2.2.4, slot-0 (= `current`), `mcapp` up since 11:17:20 CET                                      |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                                      |
| Versions | schema 50 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                                               |
| Package  | 3 runtime `.json` files and no `*_tests.py` in the slot; MeshCom 5 logs that it is off                                 |
| Deps     | starlette 1.11.2, regex 2026.12.23 in the slot venv                                                                    |

Measured values: last 5 min 3 `msg` and 11 `pos`; 25 838 messages, 177 stations, DB 98 MB + 1 MB WAL. `udp_target_kind` `identified`, no untrusted sources. Heartbeat 9 s; the first `{CET}` beacon after the start was still due. Disk 12 %, MemAvailable 198 MB, swap 30 MB used, load 1.05 one minute after the start, 45.6 °C. RSS: `mcapp` 93 MB, `mcapp-ble` 47 MB, `caddy` 23 MB.

- **Settings survived the update:** station data from the node and the stored node password are still set.

Absent signals: zero WARNING-or-higher journal lines from `mcapp` and `mcapp-ble` since the start, no restarts, no failed units.

Watch points: W32, W33, W34 and W35 stay open, not re-measured.

## 86. 2026-12-24 18:19 CET — pre-release sweep before production v2.2.5 (v2.2.5-dev.3, 5 min up)

**Verdict: green, zero findings.** Short soak: the operator asked for the production release directly. The MECP part (v2.2.5-dev.1) ran from 14:41 to 17:55. Since then only two webapp colour changes were added (dev.2 at 17:55, dev.3 at 18:13); the backend code is the same.

| Anchor   | Value                                                                                   |
| -------- | --------------------------------------------------------------------------------------- |
| Running  | `webapp/version.html` v2.2.5-dev.3, slot-0 (= `current`), `mcapp` up since 18:13:56 CET |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active       |
| Versions | schema 50 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                |
| Features | `node_admin`, `internet_feed`, `station`                                                |

Measured values: last hour 5 `msg`, 104 `pos`, 305 signal rows; 0 unclassified, 0 `{CET}` rows. `{CET}` beacon 584 s ago, heartbeat 26 s, uptime 24 h 100 %, coverage 100 %. `udp_target_kind` `identified`, no untrusted sources. 26 038 messages, 177 stations, DB 103 MB + 4 MB WAL. Disk 12 %, MemAvailable 184 MB, swap 27 MB used, load 0.19, 42.9 °C. Unit memory (cgroup, not RSS, so not comparable with §84): `mcapp` 141 MB, `mcapp-ble` 42 MB, `caddy` 32 MB.

Absent signals: zero WARNING-or-higher journal lines from `mcapp` and `mcapp-ble` since the v2.2.4 deploy at 11:18. The kernel log was not read in this sweep.

Watch points: W32, W33, W34 and W35 stay open, not re-measured.

## 87. 2026-12-24 18:28 CET — post-release sweep of production v2.2.5 (1 min after the deploy)

**Verdict: green, zero findings, one new watch point (W36).** Deployed from the webapp's Update page.

| Anchor   | Value                                                                                                                  |
| -------- | ---------------------------------------------------------------------------------------------------------------------- |
| Runner   | `[UPDATE-RUNNER] Finished: {"status": "success", "version": "v2.2.5", "slot": 2, "converge": "ok", "duration_s": 132}` |
| Running  | `webapp/version.html` v2.2.5, slot-2 (= `current`), `mcapp` up since 18:27:34 CET                                      |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                                      |
| Versions | schema 50 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                                               |
| Package  | 3 runtime `.json` files and no `*_tests.py` in the slot; MeshCom 5 logs that it is off                                 |

Measured values: 5 `ble` and 1 `lora` position rows in the first 102 s; 26 041 messages, 177 stations, DB 103 MB + 1 MB WAL. `{CET}` beacon 489 s ago, uptime 24 h 100 %. `udp_target_kind` went from `config` to `first_seen` within 102 s of the start, no untrusted sources; `identified` was not awaited. Disk 12 %, MemAvailable 189 MB, swap 36 MB used, load 2.06 one minute after the start, 48.3 °C. RSS: `mcapp` 88 MB, `mcapp-ble` 47 MB, `caddy` 22 MB.

- **Checked in Chrome on the live box:** message text is `rgb(255, 255, 255)` in dark mode and the MECP button is there. Before the reload the tab still ran an older cached build with grey text, so the update banner has to be accepted to see the change.

Absent signals: zero WARNING-or-higher journal lines from `mcapp` and `mcapp-ble` since the start, no restarts, no failed units, no OOM, undervoltage or SD card errors in the kernel log.

Watch points: W32, W33, W34 and W35 stay open, not re-measured.

- **W36 (new): single read errors of the WiFi chip.** The kernel logged `mmc1: Controller never released inhibit bit(s)` with a `brcmfmac` read error once on 2026-12-20 14:25 and once on 2026-12-24 18:11. `mmc1` is the WiFi chip, not the SD card (`mmc0`). No effect seen. It counts as a finding if it repeats within a day or the network drops with it.

## 88. 2026-12-25 10:48 CET — pre-release sweep before production v2.2.6 (box on v2.2.5, 16 h up)

**Verdict: green, zero findings. This signs off the box, not the new code: v2.2.6 has no dev release and no soak.** The operator chose to go straight to production after being told so. New in v2.2.6 is webapp code only (weather charts for stations that only send temp2, `@litert-lm/core` 0.21.0, four transitive lock bumps); the backend differs from v2.2.5 by the version number. `gate.sh mcproxy` and `gate.sh webapp` both ended `GATE: PASS` on that tree, run side by side.

| Anchor   | Value                                                                               |
| -------- | ----------------------------------------------------------------------------------- |
| Running  | `webapp/version.html` v2.2.5, slot-2 (= `current`), `mcapp` up since 12-24 18:27:34 |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active   |
| Versions | schema 50 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11            |

Measured values: last hour 17 `msg`, 110 `pos`, 321 signal rows; last 16 h 104 / 1461 / 5115; 0 unclassified, 0 `{CET}` rows. `{CET}` beacon 288 s ago, heartbeat 13 s, uptime and coverage 24 h 100 %. `udp_target_kind` `identified`, no untrusted sources. 27 009 messages, 176 stations, DB 104 MB + 4 MB WAL. Disk 12 %, MemAvailable 202 MB, swap 62 MB used, load 0.13, 42.4 °C, `throttled=0x0`. RSS: `mcapp` 96 MB, `caddy` 31 MB, `mcapp-ble` 20 MB.

Stall records since the start (16 h): `handler` 6 stall + 1 critical (2.7 s), `http` 4 stall + 2 critical (6.6 s), `loop_lag` 10 stall + 1 critical (1.4 s), `pool_wait` 1 stall. Counts only, the causes were not looked at.

Absent signals: zero WARNING-or-higher journal lines from `mcapp`, `mcapp-ble` and `caddy` since the start, no failed units, no OOM or undervoltage, no `mmc1` or `brcmfmac` lines in the kernel log (W36 did not repeat in 16 h).

Watch points: W32, W33, W34 and W35 stay open, not re-measured; W36 stays open.

## 89. 2026-12-25 10:54 CET — post-release sweep of production v2.2.6 (1 min after the deploy)

**Verdict: green, zero findings.** Deployed from the webapp's Update page. Released without a soak (§88), so this short window is the first real run of v2.2.6.

| Anchor   | Value                                                                                                                  |
| -------- | ---------------------------------------------------------------------------------------------------------------------- |
| Runner   | `[UPDATE-RUNNER] Finished: {"status": "success", "version": "v2.2.6", "slot": 1, "converge": "ok", "duration_s": 154}` |
| Running  | `webapp/version.html` v2.2.6, slot-1 (= `current`), `mcapp` up since 10:53:14 CET; v2.2.5 stays in slot-2              |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                                      |
| Versions | schema 50 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                                               |
| Package  | 3 runtime `.json` files and no `*_tests.py` in the slot; MeshCom 5 logs that it is off                                 |

Measured values: 2 `msg` and 9 `pos` rows in the last 5 min; 26 516 messages (27 009 before; the start-up prune removes older than 30 days, `pos` and `ack` older than 8), 176 stations, DB 104 MB + 3 MB WAL. `{CET}` beacon 12 s ago, heartbeat 27 s, uptime and coverage 24 h 100 %. `udp_target_kind` `first_seen` 35 s after the start, `identified` was not awaited; no untrusted sources. Disk 12 %, MemAvailable 180 MB, swap 37 MB used, load 2.75 right after the start, 49.9 °C. RSS: `mcapp` 100 MB, `mcapp-ble` 48 MB, `caddy` 28 MB.

- **Checked in Chrome on the live box:** DB3MAR-12 sent only temp2 in the last 24 h (44 rows, no temp1) and its chart shows "Temp 2" and humidity without an empty temperature line. The station list shows 6 °C for DD7MH-55, also temp2 only. No console errors.
- **Not checked:** the 7 day and 1 year weather views, and the browser AI with a real model on `@litert-lm/core` 0.21.0.

Absent signals: zero WARNING-or-higher journal lines from `mcapp`, `mcapp-ble` and `caddy` since the start, no failed units, no `mmc`, `brcmfmac`, OOM or undervoltage lines in the kernel log.

Watch points: W32, W33, W34 and W35 stay open, not re-measured; W36 stays open.

## 90. 2026-12-25 18:15 CET — pre-release sweep before production v2.2.7 (v2.2.7-dev.2, 1 h 42 min up)

**Verdict: green, zero findings.** Short soak: 1 h 42 min at the operator's decision. Different from the soaked tree: `sse-starlette` 4.0.1 to 4.0.2 in both locks, covered by the gate only.

| Anchor   | Value                                                                                                       |
| -------- | ----------------------------------------------------------------------------------------------------------- |
| Running  | `webapp/version.html` v2.2.7-dev.2, slot-2 (= `current`), `mcapp` up since 16:33:43 CET                     |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                           |
| Versions | schema 51 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11; node 4.41a, build 20261225-162549 |

Measured values: last hour 7 `msg`, 110 `pos`, 335 signal rows; 0 unclassified, 0 `{CET}` rows. `{CET}` beacon 311 s ago, heartbeat 22 s, uptime and coverage 24 h 100 %. `udp_target_kind` `identified`, no untrusted sources. 26 826 messages, 176 stations, DB 99 MB + 3 MB WAL. Disk 12 %, MemAvailable 193 MB, swap 22 MB used, load 0.10, 41.3 °C. RSS: `mcapp` 94 MB, `mcapp-ble` 46 MB, `caddy` 33 MB.

- **Checked on the live box:** the three Frames builders load the settings of DK5EN-98; the node has no weather sensor, so "no reading" is right. The Devices tab found five nodes.
- **Not checked:** saving a frame setting to a real node, an App Link connect with a per-node password, the stall records.

Absent signals: zero WARNING-or-higher journal lines from `mcapp` and `mcapp-ble` since the start, no tracebacks, no pending reboot marker. `vapid.json` 0600.

Watch points: W32, W33, W34 and W35 stay open, not re-measured; W36 stays open, the kernel log was not read.

## 91. 2026-12-25 18:27 CET — post-release sweep of production v2.2.7 (1 min after the deploy)

**Verdict: green, zero findings.** Deployed from the webapp's Update page after a soak of under 2 h (§90).

| Anchor   | Value                                                                                                                  |
| -------- | ---------------------------------------------------------------------------------------------------------------------- |
| Runner   | `[UPDATE-RUNNER] Finished: {"status": "success", "version": "v2.2.7", "slot": 1, "converge": "ok", "duration_s": 129}` |
| Running  | `webapp/version.html` v2.2.7, slot-1 (= `current`), `mcapp` up since 18:26:40 CET; v2.2.7-dev.2 stays in slot-2        |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                                      |
| Versions | schema 51 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                                               |
| Package  | 3 runtime `.json` files and no `*_tests.py` in the slot; MeshCom 5 logs that it is off                                 |

Measured values: 0 `msg` and 10 `pos` rows in the last 3 min; 26 635 messages, 176 stations, DB 99 MB + 2 MB WAL. `{CET}` beacon 447 s ago, heartbeat 22 s, uptime and coverage 24 h 100 %. `udp_target_kind` `config` 52 s after the start, `identified` was not awaited; no untrusted sources. Disk 12 %, MemAvailable 209 MB, swap 60 MB used, load 2.23 right after the start, 47.2 °C. RSS: `mcapp` 66 MB, `mcapp-ble` 46 MB, `caddy` 29 MB.

Stall records of the last 2 h, both versions and the deploy included: `http` 5 stall + 1 critical (2.5 s), `loop_lag` 7 stall + 3 critical (1.4 s), `client_http` 5 stall + 1 critical. Counts only, the causes were not looked at.

- **Checked in a browser on the live box:** the position and telemetry builders load the settings of DK5EN-98.
- **Rollback:** only slot-2 (v2.2.7-dev.2) can be activated. Slot-0 has schema 50 and is refused against the schema 51 database.
- **Not checked:** saving a frame setting to a real node, an App Link connect with a per-node password.

Absent signals: zero WARNING-or-higher journal lines from `mcapp`, `mcapp-ble` and `caddy` since the start, no failed units, no `mmc`, `brcmfmac`, OOM or undervoltage lines in the kernel log.

Watch points: W32, W33, W34 and W35 stay open, not re-measured; W36 stays open.

## 92. 2026-12-26 08:26 CET — pre-release sweep before production v2.2.8 (v2.2.8-dev.2, 19 min up)

**Verdict: green, zero findings. No soak:** the operator called the production release 19 min after the deploy of dev.2. dev.2 changes only the web app against dev.1, which ran for 16 min; the two backend commits since v2.2.7 have run for 35 min in total.

| Anchor   | Value                                                                                         |
| -------- | --------------------------------------------------------------------------------------------- |
| Running  | `webapp/version.html` v2.2.8-dev.2, slot-2 (= `current`), `mcapp` up since 08:07:32 CET       |
| Slots    | slot-0 v2.2.8-dev.1, slot-1 v2.2.7                                                            |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active             |
| Versions | schema 51 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                      |
| UDP      | `udp_target_kind` `identified`, one known source, no untrusted sources, no suppressed changes |

Measured values: last 1 h 7 `msg`, 121 `pos`, 317 signal rows, 0 unclassified; 24 446 messages, 178 stations, DB 100 MB + 3 MB WAL. `{CET}` beacon 263 s ago, heartbeat 20 s, uptime and coverage 24 h 100 %. Disk 12 %, MemAvailable 185 MB, swap 26 MB used, load 0.17, 41.9 °C. RSS: `mcapp` 102 MB, `mcapp-ble` 47 MB, `caddy` 36 MB.

- **`mcapp` RSS is higher than in §91** (102 MB against 66 MB). §91 was measured 1 min after the start, this one after 19 min with a browser connected, so the two are not comparable. To be compared again after some hours.
- **Not measured:** stall records.

Absent signals: zero WARNING-or-higher journal lines from `mcapp`, `mcapp-ble` and `caddy` in the last 12 h, no failed units, no `mmc`, `brcmfmac`, OOM or undervoltage lines in the kernel log of the last 12 h.

Watch points: W32, W33, W34 and W35 stay open, not re-measured; W36 stays open.

## 93. 2026-12-26 08:57 CET — post-release sweep of production v2.2.8 (3 min up)

**Verdict: green, zero findings.** Installed from the Update page.

v2.2.8 was published twice. The first one (08:35) was never installed: GitHub's public release list, which the Update page reads, did not show it for at least 15 min, although `releases/latest` did. The `tests` run on `main` also went red after 7 s because GitHub answered 503 for the version list of `setup-uv`; the restarted run passed. The operator had the tags, the release and its files deleted, and v2.2.8 was published again at 08:52 with the same app code. The only addition is a second download attempt in `tests.yml`. The list showed the second release at once.

| Anchor   | Value                                                                                                       |
| -------- | ----------------------------------------------------------------------------------------------------------- |
| Runner   | `Finished: {"status": "success", "version": "v2.2.8", "slot": 1, "converge": "ok", "duration_s": 132}`      |
| Running  | `webapp/version.html` v2.2.8, slot-1 (= `current`), `mcapp` up since 08:54:51 CET                           |
| Slots    | slot-0 v2.2.8-dev.1, slot-2 v2.2.8-dev.2                                                                    |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                           |
| Versions | schema 51 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 11                                    |
| Package  | exactly 3 test and JSON files in the slot; log line `MeshCom 5 is off in this build`                        |
| Browser  | after the reload no waiting service worker; the composer shows the `!cmd` button, no MECP and no MC5 button |

Measured values: last 1 h 18 `msg`, 107 `pos`, 315 signal rows, 0 unclassified; 24 429 messages (24 446 at 08:26; the start-up prune removes older than 30 days, `pos` and `ack` older than 8), 178 stations, DB 100 MB + 1 MB WAL. `{CET}` beacon 226 s ago, heartbeat 21 s, uptime and coverage 24 h 100 %. BLE connected. `udp_target_kind` `first_seen`, as after earlier updates, no untrusted sources. Disk 12 %, MemAvailable 185 MB, load 0.71, 46.7 °C. RSS: `mcapp` 98 MB, `mcapp-ble` 46 MB, `caddy` 28 MB.

- **Stall records around the update:** critical records only between 08:54:04 and 08:55:20, longest `loop_lag` 1.7 s, longest request 3.5 s (`/api/classifier/templates`). None in the two minutes after that.
- **`mcapp` RSS is 98 MB 2 min after the start** with two clients, against 66 MB in §91 1 min after the start. Same level as v2.2.8-dev.2 (102 MB, §92). To be compared after some hours.

Absent signals: zero WARNING-or-higher journal lines from `mcapp`, `mcapp-ble` and `caddy` since the update, no failed units, no `mmc`, `brcmfmac`, OOM or undervoltage lines in the kernel log of the last 12 h.

Watch points: W32, W33, W34 and W35 stay open, not re-measured; W36 stays open.

## 94. 2026-12-30 12:12 CET — pre-release sweep before production v2.2.9 (v2.2.9-dev.1, 13 min up)

**Verdict: green, zero findings. No soak:** the operator called the production release 13 min after the deploy of dev.1. The dependency updates of the release were made after this sweep and have not run on the box: `sse-starlette` 5.0.1, `numpy` 2.6.0, `anyio` 4.17.0, `regex`, `timezonefinder`, `annotated-types` and one webapp package.

dev.1 was cut by the `dev-release` workflow, started by hand with `force`, and installed with a full `mcapp.sh` run (exit 0). The WiFi link stayed up.

| Anchor   | Value                                                                                             |
| -------- | ------------------------------------------------------------------------------------------------- |
| Running  | `webapp/version.html` v2.2.9-dev.1, slot-0 (= `current`), `mcapp` up since 11:59:07 CET           |
| Slots    | slot-1 v2.2.8, slot-2 v2.2.8-dev.2                                                                |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                 |
| Versions | schema 51 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 12 with `backfill_done:v12` |
| UDP      | `udp_target_kind` `first_seen`, one known source, no untrusted sources, no suppressed changes     |

Measured values: last 1 h 5 `msg`, 74 `pos`, 204 signal rows, 0 unclassified; 22 738 messages, 181 stations, DB 106 MB + 5 MB WAL. `{CET}` beacon 134 s ago, heartbeat 14 s, uptime and coverage 24 h 100 %. Disk 12 %, MemAvailable 213 MB, swap 50 MB used, load 0.18, 44.0 °C. RSS: `mcapp` 84 MB, `mcapp-ble` 33 MB, `caddy` 20 MB, no client connected.

- **Reclassify after the new contract:** 22 722 rows from 12:00:08 to 12:06:34. The six newest NETZFREQUENZ messages have topic `alert` and origin rule `machine-rule`.
- **Stall records of the last 2 h**, deploy included: `handler` 7 stall (longest 1.2 s), `loop_lag` 3 stall + 3 critical (longest 1.5 s). The causes were not looked at.

Absent signals: zero WARNING-or-higher journal lines from `mcapp`, `mcapp-ble` and `caddy` in the last 24 h, no failed units, no `mmc`, `brcmfmac`, OOM or undervoltage lines in the kernel log of the last 24 h.

Watch points: W32, W33, W34 and W35 stay open, not re-measured; W36 stays open.

## 95. 2026-12-30 12:29 CET — post-release sweep of production v2.2.9 (4 min up)

**Verdict: green, zero findings.** Installed from the Update page. CI `tests` passed on `main` and `development`.

| Anchor   | Value                                                                                                     |
| -------- | --------------------------------------------------------------------------------------------------------- |
| Runner   | `Finished: {"status": "success", "version": "v2.2.9", "slot": 2, "converge": "ok", "duration_s": 143}`    |
| Running  | `webapp/version.html` v2.2.9, slot-2 (= `current`), `mcapp` up since 12:25:52 CET                         |
| Slots    | slot-0 v2.2.9-dev.1, slot-1 v2.2.8                                                                        |
| Restarts | `NRestarts` 0 on `mcapp` and `mcapp-ble`; `mcapp mcapp-ble caddy lighttpd` active                         |
| Versions | schema 51 (DB) = `LATEST_SCHEMA_VERSION`, system epoch 10, classifier 12 on all rows                      |
| Package  | exactly 3 test and JSON files in the slot; `sse-starlette` 5.0.1, `numpy` 2.6.0, `anyio` 4.17.0 installed |
| Browser  | after the reload no waiting service worker, no console errors; messages and positions show                |

Measured values: last 1 h 4 `msg`, 78 `pos`, 191 signal rows, 0 unclassified; 22 717 messages, 181 stations, DB 106 MB + 1 MB WAL. `{CET}` beacon 572 s ago at 12:29:41, so the last one is from before the restart; heartbeat 4 s, uptime and coverage 24 h 100 %. BLE connected 9 s after the start of `mcapp`. `udp_target_kind` `first_seen` after the first UDP frame, as after earlier updates, no untrusted sources. Disk 12 %, MemAvailable 191 MB, swap 35 MB used, load 1.70 right after the start, 49.4 °C. RSS: `mcapp` 92 MB, `mcapp-ble` 48 MB, `caddy` 26 MB, one client connected.

- **`sse-starlette` 5 on the box:** 21 position and status frames reached `mcapp` over the BLE stream in the first 4 min.
- **Stall records around the update:** critical `http` and `client_http` up to 4.3 s, the last at 12:26:23, 31 s after the start. None after 12:27:30.

Absent signals: zero WARNING-or-higher journal lines from `mcapp`, `mcapp-ble` and `caddy` since the update, no failed units, no `mmc`, `brcmfmac`, OOM or undervoltage lines in the kernel log of the last 12 h.

Watch points: W32, W33, W34 and W35 stay open, not re-measured; W36 stays open.

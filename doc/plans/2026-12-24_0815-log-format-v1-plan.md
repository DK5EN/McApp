# New node log format (`~1`) in the RF Monitor: campaign plan

Method: `~/.claude/skills/orchestrate-waves/SKILL.md`. Re-read it and the reference for the next step after a compaction.
Source brief (operator): `~/Desktop/mcproxy-new-log-format-instructions.md`. Firmware documents: branch `log-format` of
`/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main` (read only), `docs/log-format.md`, `docs/log-format-events.md`,
`tools/meshlog/events.tsv`, `docs/examples/log-format/`.

Start: MCProxy `2c73e04`, webapp `bb34c9d`, firmware `999924c6`; both work trees clean.

## Status (2026-12-24)

- Wave 1 done: MCProxy `da9f34e`, webapp `42e9b97`.
- Wave 2 done, reviewed twice. Beyond the plan: masking never raises, and a password that contains `--` is masked as a
  whole (two expected values in `secret_redact_tests.py`, T4 and T10, changed for that; they are masking tests).
- Wave 3 done: DK5EN-14 through a local McApp, DK5EN-90 and DK5EN-92 over USB (the network console of -92 has a password).
  423 new lines, no unknown event or value, none broken, no false alarm, all debug switches restored.
- Wave 4 done: help page and CLAUDE.md written, `v2.2.4-dev.2` published and live on mcapp.local. Production `v2.2.4` on 2026-12-24, with the console password on the Node Admin page (`v2.2.4-dev.3`).
- Difference to the old rating: `ring.stat kind=drop` with `d1` or `d2` above 0 is an alarm (the old extra line was info);
  a damaged reception is the warning `rx.drop why=crc`, its detail line `rx.debug what=crc` is info.
- The old format may be retired in a later release, months from now.

## Goal

The RF Monitor reads old and new node log lines, decided line by line. Old lines give exactly today's result, for months.

## Operator decisions (2026-12-24)

1. Scope is the brief: label, colours, packet and frame display, explanation on hover. No detail tree, no filter language.
2. Live tests are allowed on DK5EN-14, DK5EN-90 and DK5EN-92. No radio transmission on purpose, never DK5EN-98.
3. New lines are muted by single event (`rx.debug`), not by area. Old families and stored mutes stay as they are.
4. Finish: commit, push, then `/dev-release`. No production release.

## Defaults chosen by the orchestrator

- The contract is the proposal of the brief, section 4.1. `family` is the area, `kind` the event name, `format: 1`.
- All events get an explanation, not only the core ones: generated from the `meaning` column of `events.tsv`.
- The event list can still change. A script regenerates both generated files from `events.tsv`; nothing is typed by hand.
- Only `int` and `float` types are stored. Everything else, and every unknown name, stays a string. A value that does not
  convert stays a string too.
- Lost lines: at most one notice per 5 s, with the summed count, so a bad connection does not flood the monitor.
- A disagreement between event list and real line is reported to the operator, not worked around.

- Existing tests stay untouched. New tests go into new suite and spec files, because the old ones are pinned at their size.

## Contract details fixed before dispatch

- Broken head (`~1 86424.0`): `family: "other"`, `kind: null`, `format: 1`, `broken: true`, no `level`, `uptime`, `number`.
- Broken values (open quote): event, head and the values read so far stay, plus `broken: true`.
- Other version (`~2`): `family: "other"`, `kind: null`, `format: 2`, `fields: {}`, severity `info`. One notice per session.
- `packet` only when the line is not broken and `len`, `type`, `msg` and `hop` are all valid. Else the raw text stays visible.
- Mute key: `family.kind` for `format === 1` with a kind, else `family`. An old mute `ext` never hides `ext.tx`.

Signatures:

- `console_types.py`: `ConsoleParsed`, `PacketLine`, `FieldValue`, re-exported by `console_parse.py`.
- A: `parse_v1_line(text: str) -> ConsoleParsed | None`. `None` means "no marker, treat as old line". Never raises. Attaches
  `frame` itself.
- B: `class ConsoleStreamTracker` with `reset() -> None`, `feed(parsed: ConsoleParsed, now: float) -> list[str]` (sets
  `node_time` in place, returns notices to show before the line) and `tick(now: float) -> list[str]`. `now` is monotonic.
- C: `muteKeyOf(parsed: ConsoleParsed): string` in `src/utils/consoleLineKey.ts`.

## Waves and file ownership

The orchestrator owns both `file_size_baseline.json` files, `run_startup_tests.py` and all git commands.

### Wave 1: contract, shared types, generated tables (orchestrator)

| File                                                                                              | Repo    |
| ------------------------------------------------------------------------------------------------- | ------- |
| `docs/rf-monitor-plan.md`, `src/types/wireFrame.ts`, `src/utils/consoleLineKey.ts` with spec      | webapp  |
| `src/components/monitor/consoleGlossaryV1.ts` (generated meanings)                                | webapp  |
| `src/mcapp/console_types.py` (moved out of `console_parse.py`, makes room there)                  | MCProxy |
| `scripts/refresh_log_events.py`, `src/mcapp/console_events_v1.py` (generated int and float names) | MCProxy |
| `src/mcapp/log_format_v1_vectors.json`: example files plus today's result for every old line      | MCProxy |

Check: generator run twice gives no difference, both repositories typecheck. Before any parser change, today's result for
private recordings is stored outside the repository as the baseline for old lines.

### Wave 2: four writers in parallel (`implementer`, Sonnet, medium)

| Agent | Files (exclusive)                                                                                                     |
| ----- | --------------------------------------------------------------------------------------------------------------------- |
| A     | `console_parse_v1.py`, `console_parse_v1_tests.py`: grammar, fields, packet, severity, noise                          |
| B     | `console_session_v1.py`, `console_session_v1_tests.py`, `secret_redact.py`, new `secret_redact_v1_tests.py`           |
| C1    | `monitorStore.ts`, `MonitorDbgFilter.vue`, new specs: mute by event, list scrolls and stays usable on a phone         |
| C2    | `monitorFormat.ts`, `consoleGlossary.ts`, `MonitorLine.vue`, new label module, new specs: label, colours, broken mark |

B also covers: escaped JSON secrets in quoted text, `none` before a closing quote, a password that contains `\"`.

Orchestrator at the gate: branch in `console_parse.py`; hook in `node_console.py` (tracker reset after every `_connect()`,
no gap notices once stopping, `tick` on the idle wake-up); suite registration; integration suite with a fake node.
Checks: old-line baseline identical; `old.log` and `new.log` through a fake node into the real webapp at desktop and phone
width; Opus advisor plus hostile-input lens; own fail-before and mutation proof; `gate.sh`; commit per repository.

### Wave 3: real nodes (orchestrator, one at a time)

- Launcher based on `scripts/mc5_demo.sh`: temporary config, callsign `XX0XXX`, UDP and BLE off, only `<node>:2323` reachable.
- First check that no logger on rpizero holds the console. Then DK5EN-92, then DK5EN-14.
- DK5EN-90 over USB: port chosen by serial number `230D6EBB3266D20E`, never 1200 baud, read `--info`, switch debug on, record,
  restore, confirm with `--info`. The recording runs through the parser.
- Check: no line falls to `other`, no unknown event or value name, no false alarm, debug switches restored.

### Wave 4: finish

`monitor-help.html`, CLAUDE.md, final review of the whole diff, push both repositories, `/dev-release`. On mcapp.local check
version, health and that the monitor page loads. **No debug session there**: starting one writes debug commands to DK5EN-98.
Old lines are proven with recordings.

## Plan review (2026-12-24)

A fresh Opus agent found 14 points; all are included above. Main changes: no debug session on DK5EN-98, old-line baseline
before the first code change, shared types module, fixed signatures, agent C split, masking of escaped JSON, safe launcher.

## Acceptance

- Section 7 of the brief, every point.
- Not one expected value of an existing old-line test is edited.

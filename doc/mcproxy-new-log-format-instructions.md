# MCProxy: read the new MeshCom node log format

Instructions for the AI coding agent of MCProxy. State: 2026-12-23, by the MeshCom firmware session.

## 1. Goal

The MeshCom firmware (DK5EN fork) gets a new log format. Every log line then has one fixed shape and
starts with `~1`. MCProxy and its web interface must read **both** formats, decided line by line.

- **Old nodes stay in the field.** Old lines must give exactly the same result as today.
- **There is no switch in the firmware.** A node writes either old or new lines, depending on its
  firmware. After an update during a session, one session can hold both.
- **Command answers do not change**: `--info`, help texts, the `ONE:<...>` / `MORE:<...>` echo. The
  login on port 2323 stays the same too.
- **Deadline:** before the first firmware release with the new format. No release holds it yet.

What happens today with a new line (checked against `development`, `2c73e04`): nothing crashes, but
`parse_console_line()` returns `family="other"` with no fields and severity `info`. So the RF Monitor
shows plain text only. Packet details, frame decoding, hidden noise and **every alarm** are lost.

## 2. Read this first

All paths are absolute. The firmware files are on the branch `log-format`, not pushed. If the
firmware checkout is on another branch, read them with
`git -C /Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main show log-format:docs/log-format.md`.
**The firmware repository is read only for you.**

| File                                                                                           | What for                                                        |
| ---------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main/docs/log-format.md`                      | The format: grammar, escapes, lost lines, clock. Read all of it |
| `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main/docs/log-format-events.md`               | All events with values, types, level and switch                 |
| `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main/docs/examples/log-format/old.log`        | Test file, old lines                                            |
| `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main/docs/examples/log-format/new.log`        | Test file, new lines, also broken and unknown ones              |
| `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main/docs/examples/log-format/expected.jsonl` | Expected result for every line of both files                    |
| `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main/tools/meshlog/events.tsv`                | The event list as a table (source of the event document)        |
| `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main/tools/meshlog/words.tsv`                 | Allowed words of `why`, `what`, `res`, `state`                  |
| `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main/tools/meshlog/old_lines.tsv`             | Old wording and the new event for it, line by line              |
| `/Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main/tools/meshlog/reader.py`                 | Our full reader for both formats (reference)                    |

Code to change:

| File                                                                          | Role today                                               |
| ----------------------------------------------------------------------------- | -------------------------------------------------------- |
| `/Users/martinwerner/WebDev/MCProxy/src/mcapp/console_parse.py`               | Parser for old lines                                     |
| `/Users/martinwerner/WebDev/MCProxy/src/mcapp/node_console.py`                | Session on port 2323, `_parse_for_monitor`, `_emit_line` |
| `/Users/martinwerner/WebDev/MCProxy/src/mcapp/secret_redact.py`               | Masks passwords before anything else                     |
| `/Users/martinwerner/WebDev/webapp/docs/rf-monitor-plan.md`                   | The contract for `frame.parsed`                          |
| `/Users/martinwerner/WebDev/webapp/src/types/wireFrame.ts`                    | `ConsoleFamily`, `ConsoleParsed`                         |
| `/Users/martinwerner/WebDev/webapp/src/components/monitor/monitorFormat.ts`   | Colours in the line (`tokenizeConsoleLine`)              |
| `/Users/martinwerner/WebDev/webapp/src/components/monitor/consoleGlossary.ts` | Explanations shown on hover                              |
| `/Users/martinwerner/WebDev/webapp/src/components/monitor/MonitorLine.vue`    | Family label, packet and frame display                   |

The work spans two repositories. Commit in each one separately, on `development`. No push, no deploy
without an order from the operator. The worktrees `MCProxy-mc5` and `MCProxy-mc5key` are other work.

## 3. The new line in short

```text
~1 3812.407 137 I rx.pkt via=log len=64 type=! msg=E9F11102 hop=02 srv=0 track=1 mesh=00 src=DK5EN-91 path=DK5EN-92 dst=* rssi=-112 snr=-7 dupflag=n own=- text="4800.00N/01100.00E-Test"
```

Marker `~1`, uptime in seconds, running number (0 to 65535, then 0 again), level (`E` error, `W`
warning, `I` event, `D` debug), event as `area.name`, then `name=value` pairs. Only one value per
line can be quoted, and it is always the last one. A line has at most 600 bytes.

Rules that are easy to get wrong:

- Split at `\n` only, never with `splitlines()`.
- Decide old or new for each line. Look for `~<number> ` at the line start or behind a recorder's
  timestamp, nowhere else. On port 2323 there is no timestamp.
- `~2` or higher: do not interpret, show the raw line, log it once per session.
- Unknown events and unknown value names are not errors. Every value can be missing.
- Read values by name. Keep `hex` and `word` values as strings: `msg=00001234` is not a number.
- Remove escapes only inside quotes, and decode a run of `\xNN` as UTF-8.
- A broken line (cut off, open quote) stays visible as raw text and is marked as broken.
- The parser never raises, as today.

`log-format.md`, section 4.1, holds a complete minimal reader in Python, standard library only. Use
its regular expressions as they are; they are tested against the example files. Take the types from
the event list. Copy what you need into MCProxy, do not import from the firmware repository.

## 4. What to build in MCProxy

### 4.1 A parser of its own for new lines

New module, for example `src/mcapp/console_parse_v1.py`. `console_parse.py` and `node_console.py` are
large, and the file length check does not let pinned files grow. So keep the change there down to the
branch "does the line start with the marker" and make room for it if the check complains.

**Proposed contract.** It only adds fields, so a web interface that does not know them keeps working:

| Field       | Content for a new line                                                                |
| ----------- | ------------------------------------------------------------------------------------- |
| `family`    | the area of the event: `rx`, `tx`, `radio`, `ring`, `sys`, ...                        |
| `kind`      | the name behind the point: `pkt`, `drop`, `heap`, ...                                 |
| `fields`    | all values, with the types of the event list; lists as text joined with commas        |
| `severity`  | see 4.3                                                                               |
| `noise`     | see 4.4                                                                               |
| `node_time` | `HH:MM:SS`, only once the session has seen a `sys.clock` line, else null (see 4.5)    |
| `packet`    | for `rx.pkt` and `tx.pkt`, see 4.2                                                    |
| `frame`     | for `instr.frame` with `hex`: `decode_frame(hex, rssi, snr)`, as today for `RX_FRAME` |
| `format`    | new: `1`. Missing on old lines                                                        |
| `level`     | new: `E`, `W`, `I` or `D`                                                             |
| `uptime`    | new: seconds as a number                                                              |
| `number`    | new: running number                                                                   |
| `broken`    | new: `true` if the line is cut off, else missing                                      |

The alternative is to translate new lines back into the old families (`mc-dbg`, `log`, ...). Do not do
that: it keeps the old disorder alive, and several old lines are now one event. If you see a strong
reason against the proposal, ask the operator before you build.

### 4.2 Packet lines

`rx.pkt` and `tx.pkt` replace `MH-LoRa`, `RX-LoRa2`, `TX-LoRa`, `RX-UDP`, `TX-UDP`, `NEW-...` and the
reception line of `[LOG]`. `via` tells them apart:

| `via`                                           | Old line                        |
| ----------------------------------------------- | ------------------------------- |
| `rx.pkt via=mh`                                 | `MH-LoRa`                       |
| `rx.pkt via=rf`, `rf2`                          | `RX-LoRa2` and its variants     |
| `rx.pkt via=log`                                | `[LOG]` with RSSI and SNR       |
| `rx.pkt via=udp`                                | `RX-UDP` (from the server)      |
| `tx.pkt via=rf`                                 | `TX-LoRa`, ACK also `TX-Lora`   |
| `tx.pkt via=udp`                                | `TX-UDP` (to the server)        |
| `tx.pkt via=new_txt`, `new_pos`, `new_hey`, ... | `NEW-TXT`, `NEW-POS`, `NEW-HEY` |

Depending on the switches, one received frame can still appear as `via=mh` and again as `via=log`.
Show them as today, do not count them as two receptions.

| `packet` field            | From                                                                                                                                       |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `tag`                     | `via` in readable form, for example `RX log`, `TX rf`. Must not be empty                                                                   |
| `len`, `type`, `msg_id`   | `len`, `type`, `msg`                                                                                                                       |
| `hops`                    | `hop` is hexadecimal. ACK (`type=A`): the whole byte. Otherwise only the low 4 bits                                                        |
| `server`, `track`, `mesh` | `srv`, `track` not 0; `mesh` (hexadecimal) not 0; null if missing (ACK)                                                                    |
| `path`                    | `src` first, then the calls from `path`. **Different from the old line:** `path` no longer holds the sender, and it can be empty (`path=`) |
| `dest`, `payload`         | `dst`, `text`; empty text becomes null                                                                                                     |
| `hw`, `fw`, `fw_sub`      | `hw`, `fw`, `fwsub`                                                                                                                        |
| `mod_country`, `mod`      | `mod=8/8`: first part hexadecimal, second part decimal                                                                                     |
| `fcs`                     | `fcs`                                                                                                                                      |
| `lh_hw`                   | `lh` hexadecimal, without the 0x80 bit                                                                                                     |
| `acked_id`                | `ack`                                                                                                                                      |
| `rssi`, `snr`             | `rssi`, `snr`                                                                                                                              |
| `dup`, `own_echo`         | `dupflag` is `d`; `own` is `e`; null if missing                                                                                            |
| `t_ms`                    | uptime times 1000                                                                                                                          |

ACK frames have no `src`, `dst` or `text`. The old values `b10` and `b11` are now `flags` and `flags2`.

### 4.3 Severity

Start with the level of the line: `E` becomes `alarm`, `W` becomes `warn`, `I` and `D` become `info`.
Then apply these rules so that today's alarms stay. The higher severity wins.

| Condition                                                                             | Severity | Old line                         |
| ------------------------------------------------------------------------------------- | -------- | -------------------------------- |
| `ring.drop why=full` with `prio` 1 or 2                                               | alarm    | `RING_DROP_NEW`                  |
| `ring.drop why=full` with `buf`; `ring.drop why=bad_len`                              | alarm    | `RING_OVERFLOW`, `_REJECT`       |
| `ring.stop why=giveup what=dm`                                                        | alarm    | `RETRANSMIT_GIVEUP_DM`           |
| `radio.state`, `rx.state`, `tx.gate`, `tx.done`, `tx.debug what=done` with `rc` not 0 | alarm    | `MC-SM`, `RX_RESTART`, `TX_DONE` |
| `ring.stat` with `txfail`, `d1` or `d2` above 0                                       | alarm    | `[LOG] STAT`                     |
| `sys.boot` with `cause` `PANIC`, `INT_WDT`, `TASK_WDT` or `BROWNOUT`                  | alarm    | `[BOOT]`                         |
| `rx.drop why=crc` or `why=error`                                                      | warn     | `[LOG] ERR`, `RX_OTHER_ERROR`    |
| `relay.queue res=full`                                                                | warn     | `[LOG] RLY q=full`               |
| `ring.stop why=giveup` without `what=dm`                                              | warn     | `RETRANSMIT_GIVEUP`              |
| `radio.util` with `util` from 70                                                      | warn     | `CHANNEL_UTIL`                   |
| `ring.stat` with `d3`, `d4` or `d5` above 0                                           | warn     | `[LOG] STAT`                     |
| `instr.frame why=dropped`                                                             | warn     | `CAPTURE_DROPPED`                |

- `radio.cad from=TX_PREPARE to=IDLE rc=-1` is the normal back-off, not an alarm. Any other `rc` than
  0 or -1 on that transition is one. `radio.cad` **without** `from` and `to` carries normal scan
  results in `rc` (-15, -702): never an alarm.
- The watchdog line (`[MC-WDT]`) is now `tx.fail why=watchdog` with level `E`.
- `rx.done slow=1` (old `[MC-WARN] ONRXDONE_SLOW`) is background noise on gateways: keep it at `info`,
  whatever its level.
- `ring.stat kind=stat` carries the drops as `d1` to `d5`. Keep the field `drop_by_prio` as today.

### 4.4 Noise

`noise=true` for the events behind today's list: `radio.state`, `rx.state`, `tx.gate`,
`tx.debug what=queue`, `tx.debug what=radio_tx`, `radio.cad res=free`. As today, a noise line with
`warn` or `alarm` stays visible.

Level `D` does **not** mean noise. `relay.queue`, `tx.start` and `rx.drop` are level `D` and important.
`ring.add` replaces a noise line and a normal line at once: not noise.

### 4.5 State per session

The parser stays stateless. Everything that needs the line before belongs to `NodeConsoleSession` (or
a small class next to it), with a fresh state for every session:

- **Lost lines and reboots** from running number and uptime, exactly as in `log-format.md`,
  section 3.5 (late lines, wrap, reboot). Report a gap and a reboot as a notice in the monitor.
- **Clock** from `sys.clock` (section 3.4). A node writes it at start, after a clock change and once
  per hour. A session that starts in between has no node time at first. Then `node_time` stays null;
  do not guess. The receive time of MCProxy stays the time of the row.

### 4.6 Passwords

Masking must run before anything is stored or sent, as today, and it must also cover new lines.
There is a trap, checked today:

```text
in:   ~1 9.500 3 D sys.cmd text="ONE:<--webpwd hunter2>"
out:  ~1 9.500 3 D sys.cmd text="ONE:<--webpwd ***
```

(`sys.cmd` is an invented event.) The masking removes the closing quote, so the line looks broken.
Keep the quote for new lines. Do not solve it by parsing first: then the password sits in
`parsed.fields`. Add a test that no form of the secret is left in `msg` or in `parsed`.

### 4.7 What can stay as it is

- The login, the switches (`--loradebug`, `--txcapture`, `--setlog`), the `--info` query and the
  restore: command answers do not change.
- `MAX_LINE_CHARS = 1000`: a new line has at most 600 bytes.
- The flush after one second without data: a line cut by it becomes a broken line and a rest that is
  no log line. Both must only stay harmless.

## 5. What to build in the web interface

- `wireFrame.ts`: the new optional fields, and `ConsoleFamily` with the new areas. The list of areas
  can grow with any firmware, so an unknown area must keep working at runtime.
- `MonitorLine.vue`: for `format === 1` show `family.kind` as label (`ring.drop`). Show the uptime where
  the node time stands today if there is no node time.
- `tokenizeConsoleLine`: colour the head (`~1`, uptime, number, level) and the event. Add `msg=` and
  `ack=` to the patterns for message ids. The rule that all pieces joined give the input again stays.
- `consoleGlossary.ts`: explanations for the new events. The column `meaning` in `events.tsv` holds one
  sentence for each. Start with the core events and those in section 4.3. The old entries stay.
- Stored filters: `monitor.mutedFamilies` can hold old names such as `mc-sm`. They keep working for old
  nodes. Do not move them over silently.
- `docs/rf-monitor-plan.md`: add the contract from 4.1 to 4.4.

## 6. Old and new, the lines MCProxy knows

| Old                                       | New event                                                           |
| ----------------------------------------- | ------------------------------------------------------------------- |
| `[LOG] RLY`                               | `relay.queue` (`q` is now `res`)                                    |
| `[LOG] TX`                                | `tx.start`                                                          |
| `[LOG] ERR`                               | `rx.drop why=crc`                                                   |
| `[LOG] STAT`                              | `ring.stat kind=stat`                                               |
| `[LOG] DM`, `MBOX`                        | `msg.dm_stat`, `msg.mbox`                                           |
| `[LOG] GWI`, `GWU`                        | `gw.pkt dir=down`, `gw.pkt dir=up`                                  |
| `RX_DEDUP_NEW`, `_ADD`, `_DUP`            | `rx.dedup what=new`, `add`, `dup`                                   |
| `CRC_ERROR`, `CRC_PAYLOAD`, `ERR_PAYLOAD` | `rx.debug what=crc`, `crc_payload`, `err_payload`                   |
| `RX_OTHER_ERROR`                          | `rx.drop why=error`                                                 |
| `RX_TIMEOUT_FIRE`, `RX_FLAG_PROCESS`      | `rx.state what=timeout`, `what=process`                             |
| `RX_RESTART`, `RX_RESTARTED`              | `radio.state to=RX_LISTEN why=...`                                  |
| `RING_WRITE`, `RING_PRIO`                 | `ring.add` (one line instead of two)                                |
| `RING_STATUS`                             | `ring.state`                                                        |
| `RING_DROP_NEW`, `_PRIO`, `_STALE`        | `ring.drop why=full`, `prio`, `stale`                               |
| `RETRANSMIT`, `RETRANSMIT_GIVEUP`         | `ring.retx`, `ring.stop why=giveup`                                 |
| `RELAY_QUEUED`, `RELAY_LOOP_BLOCKED`      | `relay.debug res=queued`, `relay.queue res=loop`                    |
| `CAD_SCAN`, `CAD_FREE`, `CAD_BUSY`        | `radio.cad res=scan`, `free`, `busy`                                |
| `TX_GATE_ENTER`, `IRQ_POLL`               | `tx.gate`, `tx.gate why=rx_irq`                                     |
| `CHANNEL_UTIL`                            | `radio.util`                                                        |
| `[MC-SM]`                                 | `radio.state`, `rx.state`, `radio.cad`, `tx.gate` with `from`, `to` |
| `[MC-TEST] RX_FRAME`, `TX_FRAME`          | `instr.frame dir=rx`, `dir=tx`                                      |
| `[MC-STAT]` and its two extra lines       | `ring.stat kind=window`, `kind=tx`, `kind=drop`                     |
| `[MC-PRIO]`, `[MC-HWM]`                   | `ring.stat kind=prio`, `kind=hwm`                                   |
| `[MC-TRICKLE]`                            | `hey.trickle action=send`, `suppress`, `reset`                      |
| `[MC-WDT]`, `[MC-WARN]`                   | `tx.fail why=watchdog`, `rx.done slow=1`                            |
| `[HEAP]`                                  | `sys.heap` (`max_alloc` is the largest free block)                  |
| `[KEEP]`, `[DATA]`, `[BEAT]`              | `gw.keep`, `gw.debug dir=up`, `gw.rx kind=BEAT`                     |
| `[EXT] Out`, `Tele-Out`                   | `ext.tx kind=out`, `ext.tx kind=tele`                               |
| `TimeClient now`, `[NTP]`                 | `clock.ntp`, `clock.fail`                                           |
| `[WIFI];`, `[ETH];`                       | `wifi.*`, `eth.*`                                                   |
| `[BOOT]`                                  | `sys.boot`                                                          |

The table is a summary. `old_lines.tsv` is exact. Some old lines were removed as noise or merged, so
do not expect one new line for every old one.

## 7. Tests

- [ ] All existing tests for old lines pass unchanged. No expected value of an old line is edited.
- [ ] `old.log`, `new.log` and `expected.jsonl` copied in as test data. For every new line the parsed
      event and values match `expected.jsonl`. For every old line the result is the same as before.
- [ ] One test per row in 4.3, and per event in 4.4.
- [ ] Packets: position, text, ACK with 7 and 12 bytes, empty `path=`, text with `\"`, `\\`, `\xNN`.
- [ ] `~1` inside a message text of an old line does not make it a new line.
- [ ] Cut off head, open quote, `~2`, unknown event, unknown value, empty line: never an exception.
- [ ] Gap, late line, wrap from 65535 to 0, reboot, each for the session.
- [ ] A session that changes from old to new lines after a reboot of the node.
- [ ] Passwords, see 4.6.
- [ ] Hostile input of 1000 characters stays fast, as the existing test for the old parser demands.
- [ ] A new test suite is registered in `scripts/run_startup_tests.py`, else nothing runs it.
- [ ] `./scripts/gate.sh` is green (it covers both repositories).

**More test lines** come from any old recording. This writes an old recording in the new format:

```sh
cd /Users/martinwerner/WebDev/MeshCom-Firmware-DEV-Main && python3 -m tools.meshlog convert OLD.log NEW.log
```

Recordings under `~/meshlog` are private: use them for checks, copy nothing from them into a
repository.

**Check on a real node:** a bench node with the new firmware will be available later. Until then the
result is tested with files only; say so in the report. Never use the production gateway DK5EN-98 for
tests.

## 8. Order and report

1. Read the documents in section 2, then propose the contract as a short addition to
   `rf-monitor-plan.md`.
2. MCProxy: parser, severity, noise, masking, tests.
3. MCProxy: session state (gaps, reboot, clock).
4. Web interface: types, display, explanations, tests.
5. Report: what works, what differs from this document and why, what is open.

If the event list and a real line disagree, the firmware may be wrong. Report the line to the
operator, do not build a workaround. The event list can still change until the first release.

"""Session state of new-format console lines: lost and late lines, wrap, reboot,
notice throttling and the node's wall clock. `ConsoleParsed` dicts are built by
hand so the suite does not depend on the parser.
"""

from __future__ import annotations

from .commands.constants import has_console
from .console_lines import ConsoleLines
from .console_session_v1 import ConsoleStreamTracker
from .console_types import ConsoleParsed, FieldValue

LOST_1 = "1 log line lost"
LOST_3 = "3 log lines lost"
REBOOT = "node restarted"
UNKNOWN = "unknown log format ~2, lines are shown as they are"


def _line(
    number: int | None = None,
    uptime: float | None = None,
    *,
    event: str = "rx.pkt",
    fields: dict[str, FieldValue] | None = None,
) -> ConsoleParsed:
    family, kind = event.split(".")
    parsed: ConsoleParsed = {
        "family": family,
        "kind": kind,
        "node_time": None,
        "noise": False,
        "severity": "info",
        "fields": fields or {},
        "format": 1,
    }
    if number is not None:
        parsed["number"] = number
        parsed["uptime"] = float(number) if uptime is None else uptime
    return parsed


def _clock(number: int, uptime: float, time: str) -> ConsoleParsed:
    return _line(number, uptime, event="sys.clock", fields={"time": time})


def _old(node_time: str | None = None) -> ConsoleParsed:
    return {
        "family": "log",
        "kind": None,
        "node_time": node_time,
        "noise": False,
        "severity": "info",
        "fields": {},
    }


def _run(*steps: tuple[ConsoleParsed, float]) -> list[list[str]]:
    tracker = ConsoleStreamTracker()
    return [tracker.feed(parsed, now) for parsed, now in steps]


def _loss_cases() -> list[tuple[str, bool]]:
    gap = _run((_line(1), 0), (_line(5), 1), (_line(6), 2))
    late = _run((_line(1, 1.0), 0), (_line(3, 3.0), 0), (_line(2, 3.0), 1), (_line(4, 4.0), 2))
    tracker = ConsoleStreamTracker()
    held = [tracker.feed(p, t) for p, t in ((_line(1, 1.0), 0), (_line(3, 3.0), 0))]
    held += [tracker.feed(p, t) for p, t in ((_line(6, 6.0), 1), (_line(5, 5.5), 2))]
    held.append(tracker.tick(10))
    cancelled = ConsoleStreamTracker()
    cancelled.feed(_line(1, 1.0), 0)
    cancelled.feed(_line(3, 3.0), 0)  # reported: 1 lost
    cancelled.feed(_line(5, 5.0), 1)  # held: number 4
    cancelled.feed(_line(4, 4.5), 2)
    old_late = ConsoleStreamTracker()
    old_late.feed(_line(1, 1.0), 0)
    old_late.feed(_line(3, 3.0), 0)
    old_late.feed(_line(5, 5.0), 1)  # holds number 4
    old_late.feed(_line(2, 3.0), 2)  # already reported, must not cancel number 4
    return [
        ("gap reported before the line that shows it", gap == [[], [LOST_3], []]),
        ("late line after the notice: no reboot, no new loss", late == [[], [LOST_1], [], []]),
        ("late line takes one off the held total", held[1:] == [[LOST_1], [], [], [LOST_1]]),
        ("held total of 0 is not reported", cancelled.tick(10) == []),
        ("late line already reported leaves the held total", old_late.tick(10) == [LOST_1]),
        (
            "wrap 65535 to 0 is no loss",
            _run((_line(65535, 1.0), 0), (_line(0, 2.0), 0)) == [[], []],
        ),
        (
            "loss across the wrap",
            _run((_line(65534, 1.0), 0), (_line(2, 2.0), 0)) == [[], [LOST_3]],
        ),
        (
            "late line across the wrap",
            _run((_line(65534, 1.0), 0), (_line(0, 2.0), 0), (_line(65535, 2.0), 0))
            == [[], [LOST_1], []],
        ),
        ("same line twice", _run((_line(7), 0), (_line(7), 0)) == [[], []]),
    ]


def _throttle_cases() -> list[tuple[str, bool]]:
    t = ConsoleStreamTracker()
    t.feed(_line(1), 0)
    first = t.feed(_line(3), 100)
    second = t.feed(_line(5), 101)
    third = t.feed(_line(7), 104.9)
    early = t.tick(104.9)
    due = t.tick(105)
    again = t.tick(200)
    t.feed(_line(9), 201)
    t.feed(_line(11), 202)
    by_feed = t.feed(_old(), 206)
    return [
        ("first gap at once", first == [LOST_1]),
        ("further gaps held", second == third == early == []),
        ("tick gives the sum", due == ["2 log lines lost"]),
        ("nothing twice", again == []),
        ("a later feed gives the held total too", by_feed == [LOST_1]),
    ]


def _reboot_cases() -> list[tuple[str, bool]]:
    plain = _run((_line(10, 100.0), 0), (_line(0, 1.0), 1))
    pending = _run(
        (_line(1, 10.0), 0), (_line(3, 30.0), 0), (_line(5, 50.0), 1), (_line(0, 1.0), 2)
    )
    backwards = _run((_line(5, 1.0), 0), (_line(40000, 2.0), 1))
    # Number counted as lost, but the uptime is far lower: not a late line.
    restart = _run((_line(1, 100.0), 0), (_line(3, 101.0), 0), (_line(2, 1.0), 9))
    t = ConsoleStreamTracker()
    t.feed(_clock(1, 100.0, "2026-12-23T12:00:00"), 0)
    after = _line(0, 1.0)
    t.feed(after, 1)
    next_gap = t.feed(_line(2, 3.0), 2)
    return [
        ("reboot: one notice", plain == [[], [REBOOT]]),
        ("reboot flushes the held total first", pending[-1] == [LOST_1, REBOOT]),
        ("number far back is a reboot", backwards == [[], [REBOOT]]),
        ("lower uptime beyond 2 s is a reboot", restart[-1] == [REBOOT]),
        ("reboot forgets the clock", after["node_time"] is None),
        ("counting goes on after a reboot", next_gap == [LOST_1]),
    ]


def _format_cases() -> list[tuple[str, bool]]:
    other: ConsoleParsed = {**_old(), "family": "other", "format": 2}
    t = ConsoleStreamTracker()
    first, second = t.feed(other, 0), t.feed(other, 1)
    t.reset()
    mixed = _run(
        (_line(1), 0),
        (_old(), 0),
        ({**_line(), "broken": True}, 0),
        (other, 0),
        (_line(2), 0),
    )
    to_new = _run((_old(), 0), (_line(500), 0), (_line(501), 0))
    odd: list[ConsoleParsed] = [
        _line(10**9, 1.0),
        _line(-1, 2.0),
        _line(1, float("nan")),
        {**_line(2), "uptime": 10**400},
        {**_line(3), "uptime": 5},
        _line(4, 1e11),
        {**_clock(5, 6.0, "2026-12-23T12:00:00"), "fields": {}},
        _clock(6, 1e11, "2026-12-23T12:00:00"),
        _clock(7, 8.0, "9999-12-31T23:59:59"),
        _line(8, 1e11),
    ]
    try:
        _run(*((parsed, 0.0) for parsed in odd))
        survived = True
    except Exception:
        survived = False
    return [
        ("~2 reported once per session", first == [UNKNOWN] and second == []),
        ("reset reports it again", t.feed(other, 2) == [UNKNOWN]),
        ("old, broken and ~2 lines leave numbering alone", mixed == [[], [], [], [UNKNOWN], []]),
        ("old to new lines is no loss", to_new == [[], [], []]),
        ("odd values do not raise", survived),
    ]


def _clock_cases() -> list[tuple[str, bool]]:
    t = ConsoleStreamTracker()
    before, clock = _line(1, 3600.0), _clock(2, 3600.0, "2026-12-23T12:00:00")
    after, old = _line(3, 3725.5), _old("08:00:00")
    broken: ConsoleParsed = {**_clock(4, 3730.0, "2026-12-23T20:00:00"), "broken": True}
    dateless = _clock(5, 3731.0, "20:00:00")
    garbage = _clock(6, 3732.0, "2026-13-45T99:00:00")
    for parsed in (before, clock, after, old, broken, dateless, garbage):
        t.feed(parsed, 0)
    fresh = ConsoleStreamTracker()
    only_time, unstamped = _clock(1, 10.0, "12:00:00"), _line(2, 11.0)
    fresh.feed(only_time, 0)
    fresh.feed(unstamped, 0)
    unnumbered = _line(uptime=None)
    t.feed(unnumbered, 0)
    return [
        ("no time before sys.clock", before["node_time"] is None),
        ("sys.clock line gets its own time", clock["node_time"] == "12:00:00"),
        ("later line from uptime", after["node_time"] == "12:02:05"),
        ("old line keeps its own time", old["node_time"] == "08:00:00"),
        ("broken sys.clock does not set the clock", broken["node_time"] == "12:02:10"),
        ("dateless and unparsable ignored", garbage["node_time"] == "12:02:12"),
        ("time without date gives no wall time", unstamped["node_time"] is None),
        ("broken head gets no time", unnumbered["node_time"] is None),
    ]


def _drain_cases() -> list[tuple[str, bool]]:
    lines = ConsoleLines()
    for number in (1, 3, 50):  # the second gap is held back by the throttle
        lines.read(f"~1 {number}.000 {number} D tx.done rc=0", {})
    stopping, first, second = lines.drain(True), lines.drain(False), lines.drain(False)
    return [
        ("no total on a requested stop", stopping == []),
        ("the held-back total comes out once", first == ["46 log lines lost"] and second == []),
    ]


def run_console_session_v1_tests() -> bool:
    """Return True iff the session state behaves."""
    if has_console:
        print("\nTesting console session state (new log format):")
    results = _loss_cases() + _throttle_cases() + _reboot_cases() + _format_cases() + _clock_cases()
    results += _drain_cases()
    for label, ok in results:
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")
    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\nConsole session: {passed}/{len(results)} tests passed")
    return passed == len(results)

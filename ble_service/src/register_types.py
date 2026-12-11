"""The one table of BLE/App Link register TYPs.

Single source for what four hard-coded lists used to say separately: which
`D{"TYP": ...}` frames are registers, which are cached and replayed, which the
frontend REQUIRES, and which query command makes the node re-emit which
register. Spec: doc/reference/2026-12-11_2330-meshcom-phone-interface-spec.md
Part B.

ble_service cannot import mcapp, so `src/mcapp/register_types.py` and
`ble_service/src/register_types.py` are byte-identical copies (pinned by
`register_types_tests`, like weblite). Edit one, copy it over the other.

Not registers, and deliberately absent from REGISTER_TYPES:
  - CONFFIN: the burst terminator, not a config value. Never cached.
  - MH: a rolling mheard list with its own transform (`transform_mh`); caching
    the last frame would misrepresent it as "the" mheard state.
"""

from __future__ import annotations

# Every config register the node emits, cacheable and replayable on SSE reconnect.
# IS1/SN1 (2026-09-25), IS2/SN2/AL (firmware 4.41a) are newer than the original
# eleven: old firmware never sends them.
REGISTER_TYPES: tuple[str, ...] = (
    "I",
    "SN",
    "G",
    "SA",
    "SE",
    "S1",
    "SW",
    "S2",
    "W",
    "AN",
    "IO",
    "TM",
    "IS1",
    "SN1",
    "IS2",
    "SN2",
    "AL",
)

# What the webapp's frontend depends on. Everything else is fetched anyway but
# must NEVER drive a reconciler retry: AN does not exist on nRF52, and the newer
# registers do not exist on older firmware (IS2 only with a known charge state,
# AL only on boards with App Link).
REQUIRED_REGISTER_TYPES: frozenset[str] = frozenset({"I", "SN", "G", "SA"})

# Query command -> the register TYP(s) the node re-emits for it, in frame order.
COMMAND_REGISTERS: dict[str, tuple[str, ...]] = {
    "--info": ("I", "IS1", "IS2"),
    "--pos": ("G",),
    "--nodeset": ("SN", "SN1", "SN2"),
    "--aprsset": ("SA",),
    "--seset": ("SE", "S1"),
    "--wifiset": ("SW", "S2"),
    "--wx": ("W",),
    "--analogset": ("AN",),
    "--io": ("IO",),
    "--tel": ("TM",),
    "--applink": ("AL",),
}

"""`lan_origin.lan_name` pins: `0.0.0.0` and the suffix rule (T-gap)."""

from __future__ import annotations

from . import lan_origin


async def run_lan_origin_more_tests() -> bool:
    unspecified = "0.0.0." + "0"
    results = [
        (f"lan_name({name!r}) is {expected}", lan_origin.lan_name(name) is expected)
        for name, expected in (
            (unspecified, False),
            ("x.evillocal", False),
            ("x.notfritz.box", False),
            ("x.local", True),
            ("x.fritz.box", True),
        )
    ]
    failed = [name for name, ok in results if not ok]
    for name in failed:
        print("FAIL: " + name)
    print(f"lan_origin_more: {len(results) - len(failed)}/{len(results)} passed")
    return not failed

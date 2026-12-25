"""`--getset` of the fake node: the settings a node sends only when asked.

Real firmware: `src/app_registers.cpp`, `docs/app-registers.md` (fork-dev). The fake keeps
the values in memory and takes the setters the Node Admin page sends most; anything else is
ignored, as a refused setting is (the app then sees the old value in the next answer).
"""

from __future__ import annotations

from typing import Any

from mcapp.register_types import TOPIC_REGISTERS

Register = dict[str, Any]

_ON_OFF = {  # command -> (TYP, key)
    "--wifi": ("SY", "WIFI"),
    "--ble": ("SY", "BLE"),
    "--gwphone": ("SY", "GWPH"),
    "--remotemgmt": ("SY", "RM"),
    "--rmstrictsecurity": ("SY", "RMS"),
    "--lowpower": ("SY", "LPWR"),
    "--gpiocontrol": ("SY", "GPIOC"),
    "--storenotice": ("ST", "NOTE"),
    "--beep dm": ("BP", "DM"),
    "--beep group": ("BP", "GRP"),
    "--beep alarm": ("BP", "ALARM"),
    "--posparmkeep": ("PF", "KEEP"),
    "--uvtag": ("PF", "UVTAG"),
    "--tempswap": ("PF", "TSWAP"),
    "--aprswx": ("AX1", "ON"),
}
_INTS = {
    "--dht": ("SY", "DHT"),
    "--storetime": ("ST", "HOLD"),
    "--storeslots": ("ST", "SLOTS"),
    "--autoupdate delay": ("UP", "DELAY"),
    "--beep time": ("BP", "TIME"),
    "--beep emgrp": ("BP", "EMGRP"),
    "--beep melody dm": ("BP", "MDM"),
    "--beep melody group": ("BP", "MGRP"),
    "--beep melody alarm": ("BP", "MALM"),
    "--bl day": ("DP", "BRIGHT"),
    "--bl night": ("DP", "BRNIGHT"),
    "--contrast": ("DP", "CONTR"),
    "--aprswxint": ("AX1", "INT"),
    "--aprsis port": ("AX1", "PORT"),
    "--ptime": ("TL1", "PTIME"),
    "--postime": ("PF", "PTIME"),
}
_TEXTS = {
    "--store": ("ST", "MODE"),
    "--storecall": ("STL", "CALLS"),
    "--blockcall": ("BC", "CALLS"),
    "--posvalues": ("PF", "VALS"),
    "--aprswxcall": ("AX1", "CALL"),
    "--aprswxfields": ("AX2", "FLD"),
    "--aprsis server": ("AX1", "SRV"),
}
# Lists that may hold blanks: everything behind the command belongs to the value.
_LISTS = {
    "--parm": ("TL1", "PARM"),
    "--unit": ("TL1", "UNIT"),
    "--values": ("TL1", "VALUES"),
    "--eqns": ("TL2", "EQNS"),
}
_LIST_BYTES = 49  # firmware buffer of 50 with its NUL
_WORDS = {  # command -> (TYP, key, words in the order of the reported number)
    "--theme": ("DP", "THEME", ("auto", "dark", "light")),
    "--chatfont": ("DP", "FONT", ("s", "m", "l")),
    "--bl mode": ("DP", "BLMODE", ("day", "auto", "night")),
    "--autoupdate day": (
        "UP",
        "DAY",
        ("off", "mon", "tue", "wed", "thu", "fri", "sat", "sun"),
    ),
    "--updchan": ("UP", "CHAN", ("prod", "dev")),
}


def _initial() -> dict[str, Register]:
    return {
        "SY": {
            "WIFI": True,
            "BLE": True,
            "GWPH": False,
            "RM": True,
            "RMS": False,
            "LPWR": False,
            "GPIOC": False,
            "DHT": 22,
        },
        "TL1": {"PTIME": 15, "PARM": "Temp,Hum", "UNIT": "degC,%", "VALUES": "temp,hum"},
        "TL2": {"FORMAT": "none", "EQNS": "none"},
        "ST": {"MODE": "list", "HOLD": 24, "SLOTS": 50, "USED": 3, "NOTE": True},
        "STL": {"CALLS": "DK5EN-98,DK5EN-99"},
        "UP": {"MODE": 1, "CHAN": 0, "DAY": 0, "DELAY": 3, "TIME": 180},
        "BP": {
            "ON": True,
            "ALARM": False,
            "TIME": 60,
            "EMGRP": 0,
            "DM": True,
            "GRP": False,
            "MDM": 1,
            "MGRP": 0,
            "MALM": 3,
            "PIN": 38,
            "LED": 0,
            "POL": 0,
        },
        "PF": {
            "VALS": "press,hum,temp,qnh",
            "PTIME": 0,
            "TSWAP": False,
            "KEEP": True,
            "UVTAG": False,
        },
        "AX1": {
            "ON": False,
            "INT": 15,
            "CALL": "DK5EN-13",
            "SRV": "euro.aprs2.net",
            "PORT": 14580,
            "PASS": True,
        },
        "AX2": {"FLD": "wind,gust,t:main,hum,b:qnh"},
        "BC": {"CALLS": "DL1ABC,DL2XYZ-12"},
        "INA": {"N": ["Relay 1", "Pump", "", "", "", "", "", ""]},
        "INB": {"N": ["Door", "", "", "", "", "", "", ""]},
        "DP": {
            "THEME": 0,
            "FONT": 1,
            "BRIGHT": 12,
            "BRNIGHT": 4,
            "BLMODE": 1,
            "CONTR": 255,
        },
    }


class TopicSettings:
    """The settings of one fake node."""

    def __init__(self) -> None:
        self.values = _initial()

    def answer(self, cmd: str) -> list[Register]:
        """The packets for a `--getset <topic>`, nothing for another command."""
        name, _, topic = cmd.strip().partition(" ")
        types = TOPIC_REGISTERS.get(topic, ()) if name == "--getset" else ()
        return [{"TYP": typ, **self.values[typ]} for typ in types]

    def apply(self, cmd: str) -> None:
        """Takes a setter; an unknown command or value changes nothing."""
        name, _, arg = cmd.strip().partition(" ")
        if name in _LISTS:
            typ, key = _LISTS[name]
            # Like the node: 49 bytes at most, and no empty label or unit.
            empty = name in {"--parm", "--unit"} and "" in [v.strip() for v in arg.split(",")]
            if arg and not empty and len(arg.encode()) <= _LIST_BYTES:
                self.values[typ][key] = arg
            return
        if cmd.startswith("--aprsis pass "):
            self.values["AX1"]["PASS"] = True
            return
        name, _, arg = cmd.strip().rpartition(" ")
        if name in _ON_OFF and arg in {"on", "off"}:
            typ, key = _ON_OFF[name]
            self.values[typ][key] = arg == "on"
        elif name in _INTS and arg.isdigit():
            typ, key = _INTS[name]
            self.values[typ][key] = int(arg)
        elif name in _WORDS and arg in _WORDS[name][2]:
            typ, key, words = _WORDS[name]
            self.values[typ][key] = words.index(arg)
        elif name in _TEXTS:
            typ, key = _TEXTS[name]
            cleared = arg == "-" or (arg == "none" and name in {"--storecall", "--blockcall"})
            self.values[typ][key] = "" if cleared else arg

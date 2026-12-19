# ADR-0025: Station setup happens in the browser, the installer asks nothing

Status: accepted, 2026-12-19 (operator decision)

## Context

The installer asked for callsign, position, city and info text in the terminal. It refused valid callsigns (`S51ABC`, `9A1ABC`, `DL50ABC`), looped when `<callsign>.local` did not resolve, and claimed that a node must be reachable over UDP. At run time the app already learns callsign, position and node address from the connected node.

## Decision

- The installer reads nothing from the terminal. A fresh `config.json` holds no station data.
- The service runs without a callsign. It then sends nothing and reports each attempt as failed.
- `GET` and `PUT /api/station` read and change the station. The webapp shows a setup page while `configured` is false, and a Station card in Settings afterwards.
- Changes go to the runtime overlay `/var/lib/mcapp/runtime.json`, because the service cannot write `/etc/mcapp`. The overlay wins over `config.json`.
- The node wins over the user: its callsign is adopted, and its GPS position replaces a typed one.

## Consequences

- `--reconfigure` only points to the browser. A prompt would write `config.json`, which the overlay hides.
- Clearing a value stores a tombstone (`null` for the position, an empty string for texts), so an old value in `config.json` does not come back.
- `/api/station` has no guard of its own, like every write (ADR-0024).
- mc-chat does not list the feature `station`, so the webapp shows nothing new there.

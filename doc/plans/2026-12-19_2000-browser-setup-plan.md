# Browser setup: install without questions

Status: built, reviewed and tested 2026-12-19; released as v2.2.3. Open points: backlog B33.
Start state: MCProxy `d1602be`, webapp `1f56ae1`, both trees clean.

## Goal and decisions (operator, 2026-12-19)

- The installer asks nothing in the terminal. Setup happens in the browser.
- Position may be skipped. Only the callsign is needed, and a connected node supplies it.
- Both halves of "people fail at the requirements" are covered: README order (flash, log in, install) and the installer.
- Finish line: commit and push on `development` in both repos, then a real fresh install in OrbStack. No release, no deploy to mcapp.local, nothing on air.

## Contract (fixed before dispatch)

`GET /api/station` and `PUT /api/station` both answer:

    {"configured": bool, "call_sign": str, "node_call_sign": str | null,
     "lat": float | null, "lon": float | null,
     "station_name": str, "user_info_text": str}

- `configured` is false while the callsign is empty or a placeholder (`PLACEHOLDER_CALLSIGN_BASES`).
- `call_sign` is `""` while not configured. `node_call_sign` is the call in the cached `I` register, null without one or for a placeholder.
- PUT takes any subset of `call_sign`, `lat`, `lon`, `station_name`, `user_info_text`. An absent key stays unchanged.
- `lat` and `lon` come together: both numbers in range and not 0/0, or both null (clear).
- Validation error: 422 `{"detail": {"field": "<name>", "message": "<sentence for the user>"}}`. Nothing is stored when any field is invalid.
- `call_sign` different from a live `node_call_sign`: 409, same `detail` shape. The node's own call wins.
- Text is stored as Unicode. `"` and umlauts survive. `station_name` at most 40 characters, `user_info_text` at most 120.
- A changed callsign goes through `MessageRouter.apply_callsign` and broadcasts the existing `proxy:identity_changed`.
- Persisted in the runtime overlay (`runtime.json`), because the service cannot write `/etc/mcapp`. New overlay keys: `STAT_NAME`, `USER_INFO_TEXT`.
- While the UDP target is still the placeholder, a set callsign makes it `<call>.local`, as the old installer did. A learned target is never replaced.
- `/api/status` `features` gains `"station"`. Without it (mc-chat, older McApp) the webapp shows nothing new.
- No Origin/Host guard (ADR-0024).

## Decisions after the plan review

- **Position:** the node's GPS fix wins. GET also answers `position_source`: `"node"`, `"user"` or `"none"`; with `"node"` the form shows the position read-only and PUT of a position answers 409.
- **Clearing** is a tombstone: JSON `null` for both `LAT` and `LONG`, `""` for the two texts. It hides the value in `config.json`. A null `CALL_SIGN` is still ignored.
- **Placeholder callsign** from the file or the overlay counts as empty, in `config_loader`.
- **UDP target** is derived, never persisted: while the target kind is `config` and the target is the placeholder or `<old call>.local`, it follows the callsign. One function serves boot, PUT and the BLE `I` register.
- **Sending without a callsign** is refused on both transports with the existing `send_failed` event, never swallowed.
- **PUT and the BLE identity path share one lock.** A failed disk write answers 500, not success.
- **PUT parses the body by hand** (a framework 422 has another shape); bool and NaN are refused, absent differs from null.
- **Text limits count UTF-8 bytes:** city 40, user info 120.
- **`"station"`** is listed only when `station_service` is wired on the manager.
- **Webapp:** one navigation to `/setup` per page load, only after a successful GET with `configured === false`; no router guard; a "Later" button. The own callsign of the browser is seeded from the station, a live node call still wins.
- **Duplicate fields:** with the station feature, the Station card replaces the Callsign field. `OwnPositionCard` shows only while this browser still has a manual position; the station position is the fallback after it.
- **State `incomplete`** (template values): remove only the placeholder keys, keep the rest of the file. `--reconfigure` never reaches `write_config`.
- **Preflight** sits next to `check_userland_arch` in `mcapp.sh`, before the log is started, and uses no lib function. An unknown `VERSION_ID` passes. Free space is checked on `/` and `/var/tmp`.
- **Keep the function name `collect_config`:** `REQUIRED_LIB_FUNCTIONS` lists it.
- **Pinned files may not grow:** every added line in a pinned file is offset by moving code out, not by trimming comments.

Internal signatures (1a writes them, 1b uses them):

    runtime_state.save_runtime_state(updates, path=RUNTIME_PATH) -> bool   # locked; False on OSError
    UDPHandler.set_configured_target(host: str) -> bool                    # acts only while kind == "config"; kind stays "config"; not persisted
    WeatherService.set_station(lat: float | None, lon: float | None, stat_name: str) -> None

## Waves and file ownership

| Wave | Task                                                  | Exclusive files                                                                                                                                                                                                                                                                                              |
| ---- | ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1a   | Backend foundation: overlay, target setter, weather   | `src/mcapp/`: `runtime_state.py`, `config_loader.py`, `udp_handler.py`, `meteo.py`, new `station_overlay_tests.py`                                                                                                                                                                                           |
| 1b   | Backend: station service, API, running without a call | `src/mcapp/`: `main.py`, `sse_handler.py`, `internet_feed.py`, `commands/handler.py`, `identity_tests.py`, `node_admin_wiring_tests.py`, `route_table_tests.py`, `sse_routes/registry.py`, `sse_routes/stream.py`, new `node_identity.py`, `station_service.py`, `sse_routes/station.py`, `station_tests.py` |
| 1c   | Installer: no prompts, preflight, closing text        | `bootstrap/mcapp.sh`, `bootstrap/lib/config.sh`, `detect.sh`, `health.sh`, `scripts/config_migration_tests.py`, `scripts/bootstrap_config_backup_tests.py`, `scripts/bootstrap_arch_tests.py`, new `scripts/bootstrap_preflight_tests.py`                                                                    |
| 1d   | Webapp: setup page, Station card                      | webapp: new `SetupView.vue`, `StationCard.vue`, `stores/station.ts` and tests; `router/index.ts`, `stores/adminStatus.ts`, `SettingsView.vue`, `SetupChecklist.vue`, `OwnPositionCard.vue`, `App.vue`, `main.ts`, `useSSEClient.ts`, `useOwnPosition.ts`, `useConnectionManager.ts`, `events/eventTypes.ts`  |
| 1    | Test registration, baselines, integration             | orchestrator: `scripts/run_startup_tests.py`, both baseline files                                                                                                                                                                                                                                            |
| 2    | Docs                                                  | orchestrator: `README.md`, `bootstrap/README.md`, `config.sample.json`, RB-009, SOP-002, `doc/reference/configuration.md`, CLAUDE.md, ADR                                                                                                                                                                    |
| 3    | Fresh install in OrbStack                             | orchestrator: `scripts/container-tests/fresh-install/`                                                                                                                                                                                                                                                       |

Writers: Sonnet 5.5, medium. Independent Opus 5.5 (medium) review of the wave 1 diff before the full gate.

Wave 3 recipe: build the webapp, then the tarball through the driver in `scripts/webapp_deploy_tests.py` (never run `release.sh`); in the machine a `curl` shim rewrites only the McApp release download URLs to local files; run `cat mcapp.sh | sudo bash -s -- --tag v9.9.9-dev.1` under `setsid` without a terminal; check that sudo finds the shim first.

## Installer rules

- Fresh install writes `config.json` without `CALL_SIGN`, `LAT`, `LONG`, `STAT_NAME`, `USER_INFO_TEXT` and `MESHCOM_IOT_TARGET`. `DB_PATH`, retention and `BLE_API_KEY` stay.
- `--reconfigure` asks nothing and points to Settings in the browser. The overlay wins over `config.json`, so a terminal prompt would be silently ignored.
- No `/dev/tty` read remains in `mcapp.sh` and its libs.
- New stops apply to a fresh install only and come before any change: Debian older than 12, less than 2 GB free.
- The closing text names the address to open and the next step: connect the node.

## Acceptance

1. Fresh config, no callsign: the service starts, `/health` is ok, nothing is sent with an empty or placeholder callsign, no exception on inbound UDP and BLE frames.
2. A BLE `I` register alone makes the station configured, with no typing.
3. PUT survives a restart; `My "Node"` and `München` come back unchanged.
4. An existing box (config with callsign) sees no setup page and its stored values do not change.
5. Webapp against mc-chat: no setup page, no Station card.
6. Setup page usable at 390 px and 1280 px.
7. OrbStack, new Debian 13 machine: the piped install command runs with no input, then setup in the browser, then a reboot keeps it.
8. The installer refuses Debian 11 and 32-bit before changing anything.

Not provable here: a real Pi, Bluetooth, boot configuration, and UDP target learning (OrbStack rewrites the source address). These need a real fresh flash.

## Note for the operator

`dev-release.yml` runs daily and ships all of `development` as a dev pre-release once a Dependabot merge has landed. "No release" therefore means that this campaign cuts none itself.

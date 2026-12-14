# Q9: Request Body Sizes per Route (measurement only)

Operator decision Q9 (2026-12-13): no body limit is implemented (LAN use); this file is the
requested measurement. Sizes are estimates from the caps in code (read-only audit of MCProxy
`1b05a06`, mc-chat `ac87aa0`), not wire captures.

## Summary

- No framework-level byte cap exists: `weblite.py` `_read_body` and mc-chat's FastAPI/uvicorn read
  any size. Only six routes cap raw bytes, all in MCProxy: `/api/applink/password` (1024),
  `/api/node-admin/keys/{target}` (1024), `/api/group_labels/{key}` and
  `/api/callsign_info/{call}/override` (2048 each), plus field caps on `/api/send`.
- The largest legitimate body by far is `POST /api/stalls/client`: up to 100 records of 1 to 2 KB,
  about 100 to 200 KB. The 100-record cap is applied after the whole body is parsed
  (`sse_routes/stalls.py:90-91`), so it does not bound memory.
- Everything else stays under about 5 KB. A 1 MB limit would have left a margin of 5x over the
  largest legitimate request.

## Largest legitimate bodies

| Service     | Route                                                          | Largest legitimate | Cap in code                    |
| ----------- | -------------------------------------------------------------- | ------------------ | ------------------------------ |
| MCProxy     | `POST /api/stalls/client`                                      | ~100-200 KB        | 100 records, after parse       |
| MCProxy     | `POST /api/mheard/sidebar`, `/wx/sidebar`                      | ~5 KB              | none (callsign lists)          |
| MCProxy     | `POST /api/hidden_destinations`                                | ~2 KB              | none (list)                    |
| MCProxy     | `PUT /api/group_labels/{key}`, override                        | <= 2 KB            | 2048 B                         |
| MCProxy     | `POST /api/filter_prefs`                                       | ~1 KB              | none (free-form dict)          |
| MCProxy     | `POST /api/send`                                               | ~0.6-1 KB          | msg 150 B (UDP) / 160 B frame  |
| MCProxy     | `POST /api/push/subscribe`                                     | ~0.6 KB + groups   | none (endpoint, groups)        |
| MCProxy     | `PUT /api/internet-feed`                                       | ~0.5 KB            | 10 groups; extra keys uncapped |
| MCProxy     | `POST /api/node-admin/send`                                    | ~0.4 KB            | field caps only                |
| ble_service | `POST /api/ble/send`                                           | ~0.5 KB            | none here (mcapp caps 160 B)   |
| ble_service | `POST /api/ble/connect`, `ensure_connected`, `pair`            | ~0.2 KB            | none                           |
| ble_service | `POST /api/applink/credentials`                                | ~50 B              | none here (mcapp: 14 chars)    |
| mc-chat     | `POST /api/mheard/sidebar`, `/wx/sidebar`                      | ~5 KB              | none                           |
| mc-chat     | `POST /api/hidden_destinations`                                | ~2 KB              | none                           |
| mc-chat     | `POST /api/admin/control/nodes/{key}/telemetry`, `/hey/upload` | ~1 KB              | none in bytes                  |
| mc-chat     | `POST /api/send`                                               | ~0.6-1 KB          | msg 150 B                      |
| mc-chat     | `POST /auth/login`                                             | ~0.1 KB            | none                           |

All other mutating routes (about 30 more across the three services) carry scalars or no body
(under 300 B).

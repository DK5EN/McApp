# ADR-0026: MeshCom 5 functions work wherever McApp is reachable (accepted security exception)

| Field         | Value                                                          |
| ------------- | -------------------------------------------------------------- |
| Status        | Accepted (security exception, approved by the owner)           |
| Date          | 2026-12-19                                                     |
| Deciders      | Martin Werner                                                  |
| Affects       | `src/mcapp/sse_routes/mc5.py`, `src/mcapp/stall_middleware.py` |
| Supersedes    | The LAN-only check of the `/api/mc5` router                    |
| Superseded by | -                                                              |

## Context

The `/api/mc5` router refused every request whose `Host` or `Origin` was not a LAN name, like Node
Admin and App Link. Behind a reverse proxy with a public name that switched off all MeshCom 5
functions: text, images, voice, keys and signing. ADR-0024 made the same trade for the ordinary API.

## Decision

The Host and Origin check is removed from `/api/mc5`. MeshCom 5 functions, keys and signing included,
work wherever McApp is reachable.

## Accepted risk

- Whoever reaches a McApp without a login in front of it can send EMCOM messages, sign them with the
  operator's key, replace that key and confirm foreign keys.
- DNS rebinding reaches the same routes.
- Access control is the job of the reverse proxy (login) or a VPN.

## What stays

- Every POST of the router needs a JSON content type (`application/json`, parameters and case
  allowed), checked before the body is read, also for POST routes without a body. Otherwise 415. The
  bodies are parsed by hand, so without this rule a foreign page could post `text/plain` with no
  preflight. DELETE always causes a preflight and the web app sends none of this header there.
- CORS reflects only trusted origins, never with credentials; a foreign page cannot read responses or
  pass a preflight.
- The private key never leaves McApp through any route.
- Request bodies under `/api/mc5` are never recorded in stall records (text, images, voice).
- Node Admin, App Link and the internet feed keep their LAN-only check of `Host` and `Origin`.

## Alternatives considered

- Keep LAN-only: rejected by the owner, it disables MeshCom 5 for every proxy operator.

## Evidence

- `src/mcapp/mc5_routes_tests.py` (proxy name on every route, 415 cases, foreign preflight)
- `src/mcapp/stall_http_tests.py` (case 11, bodies withheld)

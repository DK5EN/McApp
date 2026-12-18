# ADR-0024: No Origin guard on API writes (accepted security exception)

| Field         | Value                                                                    |
| ------------- | ------------------------------------------------------------------------ |
| Status        | Accepted (security exception, approved by the owner)                     |
| Date          | 2026-12-18                                                               |
| Deciders      | Martin Werner                                                            |
| Affects       | `src/mcapp/lan_origin.py`, `src/mcapp/sse_handler.py`                    |
| Supersedes    | Operator decision Q2 of 2026-12-13, its write half (review finding P-02) |
| Superseded by | -                                                                        |

## Context

v2.2.0 refused every POST, PUT, PATCH and DELETE whose `Origin` was not a LAN name, the box's
`TLS_HOSTNAME` or listed in `MCAPP_TRUSTED_ORIGINS`. Operators who run McApp behind their own reverse
proxy with a public name got 403 on every write: messages arrived, but sending failed with "the server
refused the message". It did not matter whether the proxy kept or rewrote the `Host` header.

## Decision

The write guard is removed. A write is never refused because of its `Origin`.

## Accepted risk

- The API has no login. Any foreign web page open in a browser that can reach the box can trigger the
  POST routes that take no body: `/api/update/start`, `/api/update/rollback`, `/api/update/converge`
  and `/api/monitor/console/start` (CSRF).
- Sending a message needs a JSON body and therefore a CORS preflight, which an ordinary foreign page
  does not pass. With DNS rebinding it does, and can then send under the operator's callsign.
- Anyone who can reach a McApp published on the internet can write. Access control is the job of the
  reverse proxy (login) or a VPN.

## What stays

- CORS reflects only trusted origins, never with credentials, so an ordinary foreign page cannot read
  responses and cannot send requests that need a preflight. DNS rebinding is not covered by that.
- Node Admin, App Link (including `POST /api/ble/ensure_connected` with `transport=applink`) and the
  internet feed keep their own LAN-only check of `Host` and `Origin`. Behind a proxy with a public name
  they refuse everything if the proxy keeps `Host`, and all writes if it rewrites `Host` to a LAN name.

## Alternatives considered

- A list of trusted addresses in the GUI: rejected by the owner, every proxy operator would have to
  configure it first.
- Trusting `Origin == Host`: fails when the proxy rewrites `Host`, and does not stop DNS rebinding.

## Evidence

- `src/mcapp/origin_guard_tests.py` (writes through a proxy, `Host` kept and rewritten)
- `../archive/2026-12-13_2030-three-repo-review-verdict.md` (P-02)

"""Host of the update-runner stream URL (pure move out of sse_handler.py)."""

# Hosts that are only reachable from the Pi itself — never hand these to a
# remote browser as an update-runner stream URL (it would connect to its own
# machine). See reachable_runner_host / launch_update_runner.
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "0.0.0.0", "::1"})  # noqa: S104 - string literals compared against, not a bind address


def reachable_runner_host(request_host: str | None, bind_host: str) -> str:
    """Pick the hostname a remote client can reach the update-runner on.

    Prefer the Host the client used to reach the API (forwarded by lighttpd),
    stripped of any port. Ignore loopback/wildcard values — those are only
    reachable from the Pi itself and are exactly what made the browser connect
    to its own localhost:2985. Fall back to the bind address, mapping the
    0.0.0.0 wildcard to localhost as a last resort.
    """
    if request_host:
        candidate = request_host.split(":", 1)[0].strip()
        if candidate and candidate.lower() not in _LOOPBACK_HOSTS:
            return candidate
    return bind_host if bind_host != "0.0.0.0" else "localhost"  # noqa: S104 - comparing bind host string, not binding

"""History-page cursor: whole-timestamp pages and the `next_before` value.

`get_messages_page` pages by `timestamp < before`. A page cut in the middle of
a run of rows sharing one timestamp lost the rest of that run (the next
request asks for strictly older rows), and a page whose rows were all
blocklisted gave the client no timestamp to continue from (findings P-23,
W-02). `fetch_page` runs the caller's query, extends the page so it ends on a
whole timestamp value and reports `next_before`, the oldest RAW timestamp read
(before blocklist filtering).
"""

from collections.abc import Awaitable, Callable
from typing import Any

QueryFn = Callable[[str, tuple[Any, ...]], Awaitable[list[dict[str, Any]]]]


async def fetch_page(
    run: QueryFn, query: str, params: tuple[Any, ...], limit: int
) -> tuple[list[dict[str, Any]], bool, dict[str, int]]:
    """Run a `... timestamp < ? ORDER BY timestamp DESC LIMIT ?` page query via `run`.

    `params` must end in `(before, limit + 1)`. Returns the page rows (newest
    first, at most `limit` unless extended), `has_more` (keyed on the RAW
    row count, so it can be true once more after an extended page; the next
    request then returns an empty page) and `{"next_before": ts}` or `{}`
    when no row was read.
    """
    rows = await run(query, params)
    has_more = len(rows) > limit
    page = rows[:limit]
    if has_more and page and rows[limit]["timestamp"] == page[-1]["timestamp"]:
        ts = page[-1]["timestamp"]
        # Re-read the run of `ts` rows with a growing LIMIT until it ends
        # inside the result (terminates: the table is finite). The page's own
        # copies of that run are replaced, so tie order cannot duplicate one.
        size = 2 * (limit + 1)
        while True:
            more = await run(query, (*params[:-2], ts + 1, size))
            if len(more) < size or more[-1]["timestamp"] != ts:
                break
            size *= 2
        page = [r for r in page if r["timestamp"] != ts] + [r for r in more if r["timestamp"] == ts]
    extra = {"next_before": int(page[-1]["timestamp"])} if page else {}
    return page, has_more, extra

"""Load time of the Explore page (docs/199-explore-load-performance.md and
docs/199-explore-filter-change-latency.md).

Sends the requests of the page, listed in explore_requests.txt as
`figure.round|name|path`, to a running backend. `--mode page` (the default)
works as the page does: all figures send at the same time, and each figure
sends its rounds one after the other. `--mode seq` sends the requests one
after the other: the cost of each request alone.

`--filter` gives the filter of the run, from FILTERS. With a filter, the run
is a filter change: it leaves out the `boot` lines, which load once with the
page. `--chapter` keeps the figures of one chapter, plus the hero and the
filter bar: after a filter change, only the chapter in view reloads.

`--cold` adds an unused key to the filter, so that no tier of the cache holds
the answer. The filter code drops empty keys: the results stay the same. The
cold rows stay in the `explore_cache` table until nobody reads them for 30
days.

`--clicks 3` clicks Apply three times, `--gap` ms apart, with a new filter
each time (the filter of the run with a new unused key). As the page does, a
click aborts the requests of the click before, and the next rounds of that
click are not sent. The report covers the last click.

Each line shows the figure and round, the name, the status, the time in ms,
the compute time of the server (`-` if it did not compute), where the server
found the body (memory, table, computed), and the bytes received.

Usage:

    python -m api.scripts.explore_bench --base http://127.0.0.1:8000 --cold
    python -m api.scripts.explore_bench --filter country --cold --chapter 3
    python -m api.scripts.explore_bench --filter countries --clicks 3
"""

import argparse
import asyncio
import json
import statistics
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

import httpx

REQUESTS = Path(__file__).with_name("explore_requests.txt")

# the filters of `--filter`, in the form of the filter dialog; `range` is a
# year range, which the page sends as `from` and `to`
FILTERS: dict[str, dict] = {
    "none": {},
    "country": {"$building": {"country": ["GB"]}},
    "countries": {"$building": {"country": ["US", "CH"]}},
    "space-type": {"$space": {"type": ["bedroom"]}},
    "years": {"range": ["2019-01-01", "2022-01-01"]},
    "instrument": {"$instrument": {"equipment_grade_rating": ["low-cost"]}},
}

# the figures of each chapter, for `--chapter`; the hero and the filter bar
# are outside the chapters and always reload
CHAPTERS = {
    1: ("metadata", "coverage", "period", "monthly"),
    2: ("availability",),
    3: ("distribution", "exceedance", "pattern"),
    4: (
        "group-ventilation",
        "group-climate",
        "group-building",
        "relationship",
        "correlation",
        "pair",
    ),
}
OUTSIDE = ("hero", "bar")


@dataclass(frozen=True)
class Line:
    figure: str
    round: int
    name: str
    path: str

    @property
    def label(self) -> str:
        return f"{self.figure}.{self.round}"


@dataclass(frozen=True)
class Row:
    line: Line
    status: int | str
    ms: float
    compute: float | None
    source: str
    size: int


def read_lines(path: Path) -> list[Line]:
    lines = []
    for text in path.read_text().splitlines():
        if not text.strip() or text.startswith("#"):
            continue
        step, name, route = text.strip().split("|", 2)
        figure, _, round_ = step.partition(".")
        lines.append(Line(figure, int(round_ or 1), name, route))
    return lines


def needs_day_count(filter: dict) -> bool:
    """The page counts the measured days instead of the lifetime totals of
    whole series under a year range or an instrument criterion."""
    return bool(filter.get("range")) or bool(filter.get("$instrument"))


def selected(lines: list[Line], filter: dict, change: bool, chapter: int | None):
    day_count = needs_day_count(filter)
    figures = None if chapter is None else OUTSIDE + CHAPTERS[chapter]
    kept = []
    for line in lines:
        if change and line.figure == "boot":
            continue
        if figures is not None and line.figure not in figures:
            continue
        if line.name.endswith("[daycount]") and not day_count:
            continue
        if line.name.endswith("[coverage]") and day_count:
            continue
        kept.append(line)
    return kept


def url_of(
    base: str, path: str, year: int, tag: str | None, filter: dict | None = None
) -> str:
    """The URL of a line: `filter=F` takes the filter, plus the unused key
    `tag` if there is one, and `R` takes the year range of the filter."""
    filter = dict(filter or {})
    years = filter.pop("range", None)
    path = path.replace("YEAR", str(year)).replace("NEXT", str(year + 1))
    route, _, query = path.partition("?")
    pairs = [kv.partition("=")[::2] for kv in query.split("&") if kv]
    ranged = years and any(key == "R" for key, _ in pairs)
    params = []
    for key, value in pairs:
        if key == "filter":
            blocks = {"$building": {}, "$instrument": {}, "$space": {}, "$dataset": {}}
            for block, criteria in filter.items():
                blocks[block] = dict(criteria)
            if tag:
                blocks["$dataset"][f"bust_{tag}"] = None
            params.append(("filter", json.dumps(blocks, separators=(",", ":"))))
        elif key == "R":
            if years:
                params += [("from", years[0]), ("to", years[1])]
        elif key in ("from", "to") and ranged:
            continue  # the year range of the filter replaces it
        else:
            params.append((key, value))
    return base.rstrip("/") + route + ("?" + urlencode(params) if params else "")


def timing_of(header: str | None) -> tuple[str, float | None]:
    """Where the body came from, and the compute time if the server computed
    it for this request."""
    if not header or 'desc="' not in header:
        return "-", None
    source = header.split('desc="', 1)[1].split('"', 1)[0]
    compute = None
    if source == "computed" and "compute;dur=" in header:
        compute = float(header.split("compute;dur=", 1)[1].split(",", 1)[0])
    return source, compute


class Bench:
    def __init__(self, client: httpx.AsyncClient, args, filter: dict):
        self.client = client
        self.args = args
        self.filter = filter
        self.aborted = 0

    async def hit(self, line: Line, tag: str | None) -> Row:
        url = url_of(self.args.base, line.path, self.args.year, tag, self.filter)
        started = time.perf_counter()
        try:
            response = await self.client.get(url)
            status, size = response.status_code, response.num_bytes_downloaded
            source, compute = timing_of(response.headers.get("server-timing"))
        except asyncio.CancelledError:
            # the next click aborts it: the client closes the connection
            self.aborted += 1
            raise
        except httpx.HTTPError as e:
            status, size, source, compute = type(e).__name__, 0, "-", None
        ms = (time.perf_counter() - started) * 1000
        return Row(line, status, ms, compute, source, size)

    async def page(self, lines: list[Line], tag: str | None) -> list[Row]:
        figures: dict[str, list[Line]] = {}
        for line in lines:
            figures.setdefault(line.figure, []).append(line)

        async def rounds(own: list[Line]) -> list[Row]:
            rows = []
            for step in sorted({line.round for line in own}):
                batch = [line for line in own if line.round == step]
                rows += await asyncio.gather(*(self.hit(line, tag) for line in batch))
            return rows

        done = await asyncio.gather(*(rounds(own) for own in figures.values()))
        return [row for rows in done for row in rows]

    async def seq(self, lines: list[Line], tag: str | None) -> list[Row]:
        rows = []
        for line in lines:
            rows.append(await self.hit(line, tag))
            print(format_row(rows[-1]), flush=True)
        return rows

    async def clicks(self, lines: list[Line], cold: bool) -> tuple[list[Row], float]:
        """Click Apply `--clicks` times, each with a new filter, and abort
        the requests of the click before. The rows and the time of the last
        click."""
        previous = None
        for click in range(self.args.clicks):
            if previous is not None:
                previous.cancel()
                await asyncio.gather(previous, return_exceptions=True)
            tag = uuid.uuid4().hex[:8] if cold or click else None
            started = time.perf_counter()
            previous = asyncio.ensure_future(self.page(lines, tag))
            if click < self.args.clicks - 1:
                await asyncio.sleep(self.args.gap / 1000)
        rows = await previous
        return rows, (time.perf_counter() - started) * 1000


def format_row(row: Row) -> str:
    compute = "-" if row.compute is None else f"{row.compute:.0f}"
    return "\t".join(
        str(v)
        for v in (
            row.line.label,
            row.line.name,
            row.status,
            round(row.ms),
            compute,
            row.source,
            row.size,
        )
    )


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(share * (len(ordered) - 1)))]


def summary(label: str, values: list[float]) -> str:
    if not values:
        return f"{label}: none"
    return (
        f"{label}: median {statistics.median(values):.0f} ms,"
        f" p95 {percentile(values, 0.95):.0f} ms, max {max(values):.0f} ms"
    )


async def run(args) -> None:
    filter = FILTERS[args.filter or "none"]
    lines = selected(
        read_lines(args.requests), filter, args.filter is not None, args.chapter
    )
    # no proxy: a proxy from the environment adds its own time to each request
    limits = httpx.Limits(
        max_connections=args.connections, max_keepalive_connections=args.connections
    )
    async with httpx.AsyncClient(
        limits=limits,
        timeout=600,
        trust_env=False,
        headers={"Accept-Encoding": "gzip"},
    ) as client:
        bench = Bench(client, args, filter)
        if args.clicks > 1:
            rows, total = await bench.clicks(lines, args.cold)
        else:
            started = time.perf_counter()
            tag = uuid.uuid4().hex[:8] if args.cold else None
            if args.mode == "seq":
                rows = await bench.seq(lines, tag)
            else:
                rows = await bench.page(lines, tag)
            total = (time.perf_counter() - started) * 1000
    if args.mode != "seq" or args.clicks > 1:
        for row in sorted(rows, key=lambda r: -r.ms):
            print(format_row(row))
    computed = [row.compute for row in rows if row.compute is not None]
    print(
        f"TOTAL {total:.0f} ms, {len(rows)} requests,"
        f" {sum(row.size for row in rows) / 1024:.0f} KiB"
        + (f", {bench.aborted} aborted" if args.clicks > 1 else "")
    )
    print(summary("time", [row.ms for row in rows]))
    print(summary(f"compute ({len(computed)} computed)", computed))
    failed = [row.line.name for row in rows if row.status != 200]
    if failed:
        raise SystemExit(f"{len(failed)} requests failed: {', '.join(failed)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--mode", choices=("page", "seq"), default="page")
    parser.add_argument("--cold", action="store_true", help="miss every cache")
    parser.add_argument(
        "--filter", choices=sorted(FILTERS), help="a filter change with this filter"
    )
    parser.add_argument(
        "--chapter", type=int, choices=sorted(CHAPTERS), help="the chapter in view"
    )
    parser.add_argument("--clicks", type=int, default=1, help="clicks on Apply")
    parser.add_argument("--gap", type=int, default=300, help="ms between clicks")
    parser.add_argument("--year", type=int, default=2019, help="year of the pattern")
    parser.add_argument(
        "--connections",
        type=int,
        default=64,
        help="requests in flight at most; a browser on HTTP/1.1 opens 6",
    )
    parser.add_argument("--requests", type=Path, default=REQUESTS)
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()

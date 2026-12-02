"""Load time of the Explore page (docs/199-explore-load-performance.md).

Sends the requests of the default page, listed in explore_requests.txt as
`wave|name|path`, to a running backend. `--mode waves` (the default) sends
each wave at once and starts the next wave when the last answer of the
previous one arrives, as the page does. `--mode seq` sends the requests one
after the other: the cost of each request alone.

`--cold` adds an unused key to the filter of the /stats routes, so that no
tier of the cache holds the answer. The filter code drops empty keys: the
results stay the same. The cold rows stay in the `explore_cache` table until
nobody reads them for 30 days.

Each line shows the wave, the name, the status, the time in ms, the bytes
received, and where the server found the body (memory, table, computed).

Usage:

    python -m api.scripts.explore_bench --base http://127.0.0.1:8000 --cold
"""

import argparse
import concurrent.futures as cf
import json
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

REQUESTS = Path(__file__).with_name("explore_requests.txt")
# no proxy: a proxy from the environment adds its own time to each connection
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def url_of(base: str, path: str, year: int, tag: str | None) -> str:
    path = path.replace("YEAR", str(year)).replace("NEXT", str(year + 1))
    route, _, query = path.partition("?")
    pairs = [kv.split("=", 1) for kv in query.split("&") if kv]
    filter = {"$building": {}, "$instrument": {}, "$space": {}, "$dataset": {}}
    if tag:
        filter["$dataset"][f"bust_{tag}"] = None
    filtered = route.startswith("/stats/") and route != "/stats/schema"
    pairs = [(k, v) for k, v in pairs if k != "filter"]
    if filtered:
        pairs.append(("filter", json.dumps(filter, separators=(",", ":"))))
    return (
        base.rstrip("/")
        + route
        + ("?" + urllib.parse.urlencode(pairs) if pairs else "")
    )


def source_of(timing: str | None) -> str:
    if not timing or 'desc="' not in timing:
        return "-"
    return timing.split('desc="', 1)[1].split('"', 1)[0]


def hit(url: str) -> tuple[int | str, float, int, str]:
    request = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
    started = time.perf_counter()
    try:
        with OPENER.open(request, timeout=600) as response:
            body = response.read()
            status, timing = response.status, response.headers.get("Server-Timing")
    except urllib.error.HTTPError as e:
        body, status, timing = b"", e.code, None
    except Exception as e:
        body, status, timing = b"", str(e)[:60], None
    return status, (time.perf_counter() - started) * 1000, len(body), source_of(timing)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--mode", choices=("waves", "seq"), default="waves")
    parser.add_argument("--cold", action="store_true", help="miss every cache")
    parser.add_argument("--year", type=int, default=2019, help="year of the pattern")
    parser.add_argument(
        "--connections",
        type=int,
        default=64,
        help="requests in flight at most; a browser on HTTP/1.1 opens 6",
    )
    parser.add_argument("--requests", type=Path, default=REQUESTS)
    args = parser.parse_args()

    tag = uuid.uuid4().hex[:8] if args.cold else None
    items = [
        line.strip().split("|", 2)
        for line in args.requests.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    rows = []
    started = time.perf_counter()

    def run(item):
        wave, name, path = item
        return (wave, name, *hit(url_of(args.base, path, args.year, tag)))

    if args.mode == "seq":
        for item in items:
            rows.append(run(item))
            print(
                *rows[-1][:3], round(rows[-1][3]), *rows[-1][4:], sep="\t", flush=True
            )
    else:
        with cf.ThreadPoolExecutor(args.connections) as pool:
            for wave in sorted({item[0] for item in items}):
                wave_started = time.perf_counter()
                batch = list(pool.map(run, [i for i in items if i[0] == wave]))
                rows += batch
                slowest = max(batch, key=lambda r: r[3])
                elapsed = (time.perf_counter() - wave_started) * 1000
                print(
                    f"wave {wave}: {elapsed:.0f} ms, slowest {slowest[1]}", flush=True
                )
        for row in sorted(rows, key=lambda r: -r[3]):
            print(*row[:3], round(row[3]), *row[4:], sep="\t")
    times = sorted(row[3] for row in rows)
    p95 = times[min(len(times) - 1, round(0.95 * (len(times) - 1)))]
    failed = [row[1] for row in rows if row[2] != 200]
    print(
        f"TOTAL {(time.perf_counter() - started) * 1000:.0f} ms, "
        f"median {statistics.median(times):.0f} ms, p95 {p95:.0f} ms, "
        f"{sum(row[4] for row in rows) / 1024:.0f} KiB"
    )
    if failed:
        raise SystemExit(f"{len(failed)} requests failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()

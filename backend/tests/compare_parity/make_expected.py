"""Write the parity fixture of "Compare my data" (#234, docs/234-compare-my-data.md).

`readings.csv` is a wide file, as a reader loads it in the browser. `mapping.json`
maps its columns as the reader would. `expected.json` holds the levels of the
file, computed here in plain Python with the rules of the data upload
(`api/services/measurement.py`) and of the explore SQL
(`api/services/explore/measurements.py`).

Two tests read these files: `tests/test_compare_parity.py` checks that the
backend gives these values, and `frontend/src/utils/compare/levels.spec.ts`
checks that the browser does. Run this script again only on purpose, from
`backend/`: `.venv/bin/python -m tests.compare_parity.make_expected`.
"""

import csv
import json
import math
import re
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).parent
PARAMETERS_CSV = HERE.parent.parent / "api/data/parameters.csv"

TIMESTAMP = "Timestamp"
ROOM_1 = "CO2 room 1 [ppb]"
ROOM_2 = "CO2 room 2 [ppb]"
TEMPERATURE = "Temperature [°F]"
SERIES = [
    {"column": ROOM_1, "parameter": "co2", "unit": "ppb", "space": "S1"},
    {"column": ROOM_2, "parameter": "co2", "unit": "ppb", "space": "S2"},
    {
        "column": TEMPERATURE,
        "parameter": "air_temperature",
        "unit": "°F",
        "space": "S1",
    },
]
THRESHOLDS = {"co2": 1000.0, "air_temperature": 22.0}
# the backend period: it cuts a month, so grain=hour reads `measurement_hour`
PERIOD = {"from": "2024-02-27", "to": "2024-06-02"}

# the rules of api/services/measurement.py
MISSING_VALUES = ("", "NA", "N/A", "NAN", "NULL", "NONE")
TZ_SUFFIX = re.compile(r"(\d{2}:\d{2}(:\d{2}(\.\d+)?)?)(Z|[+-]\d{2}:?\d{2})$")
DECIMAL_COMMA = re.compile(r"^-?\d+,\d+$")
ISO = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?)?$"
)

SHARES = {"p05": 0.05, "p25": 0.25, "p50": 0.5, "p75": 0.75, "p95": 0.95}
NORTH_SEASONS = {
    12: "winter", 1: "winter", 2: "winter",
    3: "spring", 4: "spring", 5: "spring",
    6: "summer", 7: "summer", 8: "summer",
    9: "autumn", 10: "autumn", 11: "autumn",
}  # fmt: skip


# ---- the file ---------------------------------------------------------------


def co2_ppb(t: datetime, room: int) -> str:
    hours = (t - datetime(2024, 2, 28)).total_seconds() / 3600
    base = 420 if room == 1 else 520
    return f"{(base + 380 * (1 + math.sin(hours / 24 * 2 * math.pi))) * 1000:.1f}"


def fahrenheit(t: datetime) -> str:
    hours = (t - datetime(2024, 2, 28)).total_seconds() / 3600
    return f"{70 + 4 * math.cos(hours / 6):.2f}"


def room_2(t: datetime) -> str:
    """Every 10 minutes, one reading in the hour of 13:00 on the first day,
    nothing on 1 March."""
    if t.minute % 10 or t.date() == datetime(2024, 3, 1).date():
        return ""
    if t.date() == datetime(2024, 2, 28).date() and t.hour == 13 and t.minute != 20:
        return ""
    return co2_ppb(t, 2)


def temperature(t: datetime) -> str:
    special = {
        datetime(2024, 2, 29, 3, 0): "NA",
        datetime(2024, 2, 29, 3, 5): "na",
        datetime(2024, 2, 29, 4, 0): "abc",
        datetime(2024, 2, 29, 5, 0): "70,5",
    }
    return special.get(t, fahrenheit(t))


def stamp(t: datetime) -> str:
    """Two ISO spellings: a space in winter, a T and a Z in June."""
    if t.month == 6:
        return t.strftime("%Y-%m-%dT%H:%M:%SZ")
    return t.strftime("%Y-%m-%d %H:%M:%S")


def readings() -> list[dict]:
    days = [datetime(2024, 2, 28) + timedelta(days=d) for d in range(3)]
    days.append(datetime(2024, 6, 1))
    rows = []
    for day in days:
        for step in range(288):
            t = day + timedelta(minutes=5 * step)
            rows.append(
                {
                    TIMESTAMP: stamp(t),
                    ROOM_1: co2_ppb(t, 1),
                    ROOM_2: room_2(t),
                    TEMPERATURE: temperature(t),
                }
            )
            if t == datetime(2024, 2, 29, 12, 0):
                # a row whose time does not read as ISO 8601
                rows.append(
                    {
                        TIMESTAMP: "29.02.2024 12:02",
                        ROOM_1: "800000",
                        ROOM_2: "800000",
                        TEMPERATURE: "70",
                    }
                )
    return rows


def write_readings(rows: list[dict]) -> None:
    with (HERE / "readings.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=[TIMESTAMP, *(s["column"] for s in SERIES)]
        )
        writer.writeheader()
        writer.writerows(rows)


# ---- the data upload rules ---------------------------------------------------


def conversions() -> dict:
    with PARAMETERS_CSV.open(encoding="utf-8") as stream:
        return {
            row["slug"]: json.loads(row["conversions"])
            for row in csv.DictReader(stream)
        }


def parse_value(text: str) -> float | None:
    text = text.strip()
    if DECIMAL_COMMA.match(text):
        text = text.replace(",", ".")
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def parse_time(text: str) -> datetime | None:
    text = TZ_SUFFIX.sub(r"\1", text.strip())
    match = ISO.match(text)
    if not match:
        return None
    year, month, day, hour, minute, second, _ = match.groups()
    try:
        return datetime(
            int(year),
            int(month),
            int(day),
            int(hour or 0),
            int(minute or 0),
            int(second or 0),
        )
    except ValueError:
        return None


def classify(rows: list[dict], factors: dict) -> tuple[dict, dict]:
    """The bins of each column, and its loaded readings in the canonical unit,
    in the order of `measurement.py`: missing, then the value, then the time."""
    bins, points = {}, {}
    for series in SERIES:
        column = series["column"]
        count = dict.fromkeys(
            ("loaded", "missing", "unparseable_value", "unparseable_timestamp"), 0
        )
        conversion = factors[series["parameter"]][series["unit"]]
        found = []
        for row in rows:
            text = row[column].strip()
            value = parse_value(text)
            t = parse_time(row[TIMESTAMP])
            if text.upper() in MISSING_VALUES:
                count["missing"] += 1
            elif value is None:
                count["unparseable_value"] += 1
            elif t is None:
                count["unparseable_timestamp"] += 1
            else:
                count["loaded"] += 1
                found.append(
                    (t, value * conversion["factor"] + conversion.get("offset", 0.0))
                )
        bins[column] = count
        points[column] = found
    return bins, points


# ---- the explore SQL ----------------------------------------------------------


def grouped(points: list[tuple[datetime, float]], key) -> dict:
    out: dict = {}
    for t, v in points:
        out.setdefault(key(t), []).append(v)
    return out


def hours(points) -> list[tuple[datetime, float, int]]:
    """measurement_hour: avg(value) by hour, with its count."""
    by_hour = grouped(points, lambda t: t.replace(minute=0, second=0))
    return [(h, sum(vs) / len(vs), len(vs)) for h, vs in sorted(by_hour.items())]


def days(points) -> list[tuple[datetime, float, int]]:
    """measurement_day: sum(mean * n) / sum(n) of the hours of the day."""
    by_day = grouped(
        [(h, (m, n)) for h, m, n in hours(points)], lambda t: t.replace(hour=0)
    )
    return [
        (d, sum(m * n for m, n in hn) / sum(n for _, n in hn), sum(n for _, n in hn))
        for d, hn in sorted(by_day.items())
    ]


def space(points) -> list[tuple[None, float, int]]:
    """SpaceFact: sum(mean * n) / sum(n) of the days."""
    dn = days(points)
    return [
        (
            None,
            sum(m * n for _, m, n in dn) / sum(n for _, _, n in dn),
            sum(n for _, _, n in dn),
        )
    ]


GRAINS = {"hour": hours, "day": days, "space": space}


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    position = share * (len(ordered) - 1)
    lo = math.floor(position)
    return ordered[lo] + (ordered[math.ceil(position)] - ordered[lo]) * (position - lo)


def stats(means: list[tuple[float, int]]) -> dict:
    values = [m for m, _ in means]
    records = sum(n for _, n in means)
    average = sum(values) / len(values)
    sd = (
        math.sqrt(sum((v - average) ** 2 for v in values) / (len(values) - 1))
        if len(values) > 1
        else None
    )
    return {
        "n": len(values),
        "n_records": records,
        "mean": sum(m * n for m, n in means) / records,
        "sd": sd,
        "min": min(values),
        **{name: percentile(values, share) for name, share in SHARES.items()},
        "max": max(values),
    }


def exceedance(means: list[tuple[float, int]], threshold: float) -> dict:
    above = sum(1 for m, _ in means if m > threshold)
    return {"n": len(means), "n_above": above, "share": above / len(means)}


def levels(points_by_column: dict) -> dict:
    out = {}
    for slug in THRESHOLDS:
        columns = [s["column"] for s in SERIES if s["parameter"] == slug]
        out[slug] = {}
        for grain, of in GRAINS.items():
            means = [(m, n) for c in columns for _, m, n in of(points_by_column[c])]
            out[slug][grain] = {
                "stats": stats(means),
                "exceedance": exceedance(means, THRESHOLDS[slug]),
            }
    return out


PATTERN_KEYS = {
    "month_of_year": lambda d: str(d.month),
    "month": lambda d: d.replace(day=1).date().isoformat(),
    "season": lambda d: NORTH_SEASONS[d.month],
}


def pattern(points_by_column: dict) -> dict:
    """stats at grain=day by each pattern dimension."""
    out = {}
    for slug in THRESHOLDS:
        columns = [s["column"] for s in SERIES if s["parameter"] == slug]
        day_means = [
            (d, m, n) for c in columns for d, m, n in days(points_by_column[c])
        ]
        out[slug] = {
            by: {
                key: stats([(m, n) for _, m, n in group])
                for key, group in sorted(grouped_days(day_means, key_of).items())
            }
            for by, key_of in PATTERN_KEYS.items()
        }
    return out


def grouped_days(day_means, key_of) -> dict:
    out: dict = {}
    for d, m, n in day_means:
        out.setdefault(key_of(d), []).append((d, m, n))
    return out


def main() -> None:
    rows = readings()
    write_readings(rows)
    factors = conversions()
    mapping = {
        "timestamp": {"column": TIMESTAMP, "format": "iso"},
        "series": [
            {
                **s,
                **{
                    "factor": factors[s["parameter"]][s["unit"]]["factor"],
                    "offset": factors[s["parameter"]][s["unit"]].get("offset", 0.0),
                },
            }
            for s in SERIES
        ],
        "thresholds": THRESHOLDS,
        "hemisphere": "north",
        "period": PERIOD,
    }
    (HERE / "mapping.json").write_text(
        json.dumps(mapping, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    with (HERE / "readings.csv").open(encoding="utf-8", newline="") as stream:
        written = list(csv.DictReader(stream))
    bins, points = classify(written, factors)
    expected = {"bins": bins, "levels": levels(points), "pattern": pattern(points)}
    (HERE / "expected.json").write_text(
        json.dumps(expected, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

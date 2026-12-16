"""The statistics and the exceedance of the hourly means from
`measurement_hour_bin` (docs/199-explore-filter-change-latency.md, phase 3),
and of the daily means from `measurement_day_bin` (phase 7).

A view keeps, for each series, month and bin, the number of means, their
sums, and the lowest and the highest of them. Bin k of a parameter of width w
holds the means in (k * w, (k + 1) * w]. From these rows:

- the counts, the mean, the standard deviation, the minimum, the maximum and
  the sample are exact;
- the exceedance is exact for a threshold on a bin edge, and the query goes
  to `measurement_hour` or `measurement_day` for any other threshold;
- each percentile is within one width of the exact one: a rank inside a bin
  is read on a straight line from the lowest to the highest mean of the bin.

The views have no hours and no days: a time dimension or a period that cuts
a month also goes to the live query."""

import math
from bisect import bisect_right
from itertools import accumulate

from api.models.explore import ExploreQuery
from api.services.explore.dimensions import DimensionSpec
from api.services.explore.facts import whole_months
from api.services.explore.tables import BIN_WIDTHS, DAY_BIN_WIDTHS

# the time dimensions that the month of a row gives
MONTH_DIMENSIONS = ("year", "month", "month_of_year", "season", "season_year")


def bin_of(mean: float, width: int) -> int:
    """The bin of an hourly mean, with the float8 arithmetic of the view."""
    return math.ceil(mean / width) - 1


def first_bin_above(threshold: float, width: int) -> int | None:
    """The first bin above a threshold on a bin edge: a mean is above the
    threshold if and only if its bin is this one or a higher one. None for a
    threshold inside a bin.

    `bin_of` never goes down when the mean goes up. So if the threshold and
    the next float above it are in two bins, every mean up to the threshold
    is in a lower bin, and every mean above it is in this bin or higher."""
    if not math.isfinite(threshold):
        return None
    above = bin_of(math.nextafter(threshold, math.inf), width)
    return above if bin_of(threshold, width) < above else None


def widths_of(grain: str) -> dict[str, int]:
    """The bin widths of the view of a grain, none for a grain without one."""
    return {"hour": BIN_WIDTHS, "day": DAY_BIN_WIDTHS}.get(grain, {})


def width_for(agg: str, grain: str, query: ExploreQuery, specs) -> int | None:
    """The bin width of the query if a view can answer it, else None: the
    query reads `measurement_hour` or `measurement_day`."""
    if agg not in ("stats", "exceedance"):
        return None
    # a view has some parameters only; a query of several parameters pools
    # their bins, which needs one width
    by_parameter = widths_of(grain)
    widths = {by_parameter.get(parameter) for parameter in query.parameters}
    if len(widths) != 1 or None in widths:
        return None
    if not all(month_exact(spec) for spec in specs):
        return None
    if not whole_months(query):
        return None
    width = widths.pop()
    if agg == "exceedance":
        if query.threshold is None or first_bin_above(query.threshold, width) is None:
            return None
    return width


def month_sample_for(grain: str, query: ExploreQuery, specs) -> bool:
    """Whether `measurement_month` gives the sample of the hourly groups, as
    for the bin path: whole months and no time dimension finer than one."""
    return (
        grain == "hour" and all(month_exact(s) for s in specs) and whole_months(query)
    )


def month_exact(spec: DimensionSpec) -> bool:
    return spec.entity != "time" or spec.key in MONTH_DIMENSIONS


def standard_deviation(hours: int, total: float, squares: float) -> float | None:
    """`stddev_samp` of the hourly means, from their count, sum and sum of
    squares; None for fewer than two."""
    if hours < 2:
        return None
    variance = (squares - total * total / hours) / (hours - 1)
    return math.sqrt(max(variance, 0.0))


def percentiles(bins: list[tuple[int, float, float]], shares) -> list[float]:
    """`percentile_cont` of the hourly means at each share, from their bins
    in bin order: (hours, low, high) each. Exact at the ends of a bin, and
    within one width inside it."""
    ends = list(accumulate(hours for hours, _, _ in bins))

    def at(rank: int) -> float:
        """The mean of this rank, from 0, in ascending order."""
        index = bisect_right(ends, rank)
        hours, low, high = bins[index]
        inside = rank - (ends[index] - hours)
        return low if hours == 1 else low + (high - low) * inside / (hours - 1)

    values = []
    for share in shares:
        # as percentile_cont: between the two ranks around share * (n - 1)
        position = share * (ends[-1] - 1)
        below = math.floor(position)
        value = at(below)
        if position > below:
            value += (position - below) * (at(below + 1) - value)
        values.append(value)
    return values

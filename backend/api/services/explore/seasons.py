"""The hemisphere of a building, and the season and season year of a reading (#232).

Seasons flip between the hemispheres: January is winter in Zurich and summer
in Sydney. A plot by calendar month mixes them, a plot by season does not."""

from typing import Any

from sqlalchemy import case, extract

# fmt: off
# ISO codes of the countries with their capital south of the equator: the
# hemisphere of a building without a latitude
SOUTHERN_COUNTRIES = (
    # Africa
    "AO", "BI", "BW", "CD", "CG", "KE", "KM", "LS", "MG", "MU", "MW", "MZ",
    "NA", "RE", "RW", "SC", "SH", "SZ", "TZ", "YT", "ZA", "ZM", "ZW",
    # Americas
    "AR", "BO", "BR", "CL", "EC", "FK", "GS", "PE", "PY", "UY",
    # Asia and Oceania
    "AS", "AU", "CC", "CK", "CX", "FJ", "ID", "IO", "NC", "NF", "NR", "NU",
    "NZ", "PF", "PG", "PN", "SB", "TK", "TL", "TO", "TV", "VU", "WF", "WS",
    # Antarctica
    "AQ", "BV", "HM", "TF",
)

# meteorological seasons, three calendar months each, as the north has them
NORTH_SEASONS = {
    12: "winter", 1: "winter", 2: "winter",
    3: "spring", 4: "spring", 5: "spring",
    6: "summer", 7: "summer", 8: "summer",
    9: "autumn", 10: "autumn", 11: "autumn",
}
# fmt: on
# the season the south has while the north has the key
SOUTH_OF_NORTH = {
    "winter": "summer",
    "spring": "autumn",
    "summer": "winter",
    "autumn": "spring",
}


def hemisphere_of(building: Any) -> Any:
    """`north` or `south` from the latitude, else from the country; null for a
    building with neither."""
    return case(
        (building.lat < 0, "south"),
        (building.lat >= 0, "north"),
        (building.country.in_(SOUTHERN_COUNTRIES), "south"),
        (building.country.is_not(None), "north"),
    )


def season_of(time: Any, building: Any) -> Any:
    """The season of the reading's month where the building is; null for a
    building without a hemisphere."""
    north = case(NORTH_SEASONS, value=extract("month", time))
    hemisphere = hemisphere_of(building)
    return case(
        (hemisphere == "north", north),
        (hemisphere == "south", case(SOUTH_OF_NORTH, value=north)),
    )


def season_year_of(time: Any) -> Any:
    """The year of the reading's seasons, 1 December to 30 November, named by
    the year it ends in: a December is in the winter (or southern summer) of
    the next year, as in the season view of one year."""
    month = extract("month", time)
    return extract("year", time) + case((month == 12, 1), else_=0)

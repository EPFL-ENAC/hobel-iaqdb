"""ASHRAE Standard 169 climate zones (see docs/235-ashrae-climate-zones.md).

A zone is a thermal number, 0 (extremely hot) to 8 (subarctic), from the
degree-days, and for the numbers 0 to 6 a moisture letter: A (moist),
B (dry) or C (marine). The functions take numpy arrays, so the build script
classifies a whole grid at once; scalars work as well."""

import numpy as np

# the codes that occur, in the order of their raster values (index + 1);
# the marine letter C occurs only in zones 3 to 5
ASHRAE_ZONES = [
    "0A",
    "0B",
    "1A",
    "1B",
    "2A",
    "2B",
    "3A",
    "3B",
    "3C",
    "4A",
    "4B",
    "4C",
    "5A",
    "5B",
    "5C",
    "6A",
    "6B",
    "7",
    "8",
]

# Table A-2 of ASHRAE 169, in SI: the CDD10 lower bounds of zones 0 to 2,
# then the HDD18 upper bounds of zones 3 to 7 (a bound belongs to the
# cooler zone below it, as "CDD10 <= 3500 and HDD18 <= 2000" is zone 3)
CDD10_BOUNDS = (6000.0, 5000.0, 3500.0)
HDD18_BOUNDS = (2000.0, 3000.0, 4000.0, 5000.0, 7000.0)
MARINE_ZONES = (3, 4, 5)


def thermal_zone(hdd18, cdd10):
    """The thermal number, 0 to 8. HDD18 is the heating degree-days at base
    18.3 °C (65 °F), CDD10 the cooling degree-days at base 10 °C (50 °F),
    both as yearly means in °C·days."""
    hdd18 = np.asarray(hdd18, dtype=float)
    cdd10 = np.asarray(cdd10, dtype=float)
    return np.select(
        [
            cdd10 > CDD10_BOUNDS[0],
            cdd10 > CDD10_BOUNDS[1],
            cdd10 > CDD10_BOUNDS[2],
            hdd18 <= HDD18_BOUNDS[0],
            hdd18 <= HDD18_BOUNDS[1],
            hdd18 <= HDD18_BOUNDS[2],
            hdd18 <= HDD18_BOUNDS[3],
            hdd18 <= HDD18_BOUNDS[4],
        ],
        [0, 1, 2, 3, 4, 5, 6, 7],
        default=8,
    )


def _cold_season(lat):
    """Per month (axis 0), whether it is in the cold season: October to
    March in the northern hemisphere, April to September in the southern."""
    north = np.array(
        [True, True, True, False, False, False, False, False, False, True, True, True]
    )
    lat = np.asarray(lat, dtype=float)
    shape = (12,) + (1,) * lat.ndim
    north = north.reshape(shape)
    return np.where(lat >= 0, north, ~north)


def is_marine(t_months, p_months, lat):
    """The marine criteria: the coldest month between -3 and 18 °C, the
    warmest below 22 °C, at least four months above 10 °C, and a dry summer:
    the wettest month of the cold season has at least three times the
    precipitation of the driest month of the rest of the year. Months on
    axis 0, temperatures in °C, precipitation in mm."""
    t = np.asarray(t_months, dtype=float)
    p = np.asarray(p_months, dtype=float)
    cold = _cold_season(lat)
    wettest_cold = np.max(np.where(cold, p, -np.inf), axis=0)
    driest_warm = np.min(np.where(cold, np.inf, p), axis=0)
    return (
        (t.min(axis=0) > -3)
        & (t.min(axis=0) < 18)
        & (t.max(axis=0) < 22)
        & ((t > 10).sum(axis=0) >= 4)
        & (wettest_cold >= 3 * driest_warm)
    )


def is_dry(t_months, p_months, lat=None):
    """The dry criterion: P < 2.0 × (T + 7), with P the yearly
    precipitation in cm and T the yearly mean temperature in °C. With a
    latitude, the threshold follows the season of the rain, as in the
    Köppen B group: 2.0 × (T + 14) when 70 % of it falls in the warm half of
    the year, 2.0 × T when 70 % falls in the cold half."""
    t = np.asarray(t_months, dtype=float).mean(axis=0)
    p = np.asarray(p_months, dtype=float)
    p_cm = p.sum(axis=0) / 10
    offset = 7.0
    if lat is not None:
        cold = _cold_season(lat)
        with np.errstate(invalid="ignore", divide="ignore"):
            warm_share = np.where(cold, 0, p).sum(axis=0) / p.sum(axis=0)
        offset = np.where(
            warm_share >= 0.7, 14.0, np.where(warm_share <= 0.3, 0.0, 7.0)
        )
    return p_cm < 2.0 * (t + offset)


def classify(hdd18, cdd10, t_months, p_months, lat, seasonal_dry=True):
    """The zone codes as indices into ASHRAE_ZONES. Zones 7 and 8 take no
    letter, and C applies only to zones 3 to 5. The seasonal dry threshold
    agrees better with the ASHRAE station table (95 % of the letters against
    93 %, see docs/235-ashrae-climate-zones.md)."""
    number = thermal_zone(hdd18, cdd10)
    marine = is_marine(t_months, p_months, lat) & np.isin(number, MARINE_ZONES)
    dry = is_dry(t_months, p_months, lat if seasonal_dry else None) & ~marine
    letter = np.where(marine, "C", np.where(dry, "B", "A"))
    codes = np.where(
        number >= 7, number.astype(str), np.char.add(number.astype(str), letter)
    )
    index = {code: i for i, code in enumerate(ASHRAE_ZONES)}
    return np.vectorize(index.__getitem__, otypes=[np.int16])(codes)

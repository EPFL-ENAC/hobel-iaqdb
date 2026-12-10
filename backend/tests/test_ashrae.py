"""The ASHRAE 169 rules on a few climates, at the bounds of the table."""

import numpy as np
import pytest
from api.services.ashrae import ASHRAE_ZONES, classify, is_dry, is_marine, thermal_zone

# monthly means, January first: Seattle (marine, dry summer), Phoenix (hot,
# dry), Atlanta (mixed, humid), Melbourne (southern hemisphere, marine)
SEATTLE_T = [5.4, 6.2, 8.2, 10.4, 13.7, 16.4, 19.3, 19.6, 16.8, 12.2, 8.1, 5.4]
SEATTLE_P = [140, 89, 95, 69, 48, 38, 16, 23, 38, 89, 164, 141]
PHOENIX_T = [13.6, 15.4, 18.6, 22.6, 27.4, 32.7, 34.9, 34.3, 31.4, 24.9, 17.9, 13.1]
PHOENIX_P = [23, 24, 24, 7, 3, 1, 27, 25, 16, 15, 17, 23]
ATLANTA_T = [6.9, 9.1, 13.0, 17.4, 21.9, 25.6, 27.1, 26.6, 23.4, 17.6, 12.1, 8.0]
ATLANTA_P = [109, 121, 120, 91, 96, 102, 121, 94, 100, 85, 103, 112]
# a climate with a wet winter and dry summer, as Seattle's, half a year later
MELBOURNE_T = SEATTLE_T[6:] + SEATTLE_T[:6]
MELBOURNE_P = SEATTLE_P[6:] + SEATTLE_P[:6]


@pytest.mark.parametrize(
    ("hdd18", "cdd10", "number"),
    [
        (0, 6001, 0),
        (0, 6000, 1),
        (0, 5001, 1),
        (0, 5000, 2),
        (0, 3501, 2),
        (2000, 3500, 3),
        (2001, 3000, 4),
        (3000, 3000, 4),
        (3001, 2000, 5),
        (4000, 2000, 5),
        (4001, 1000, 6),
        (5000, 1000, 6),
        (5001, 500, 7),
        (7000, 500, 7),
        (7001, 100, 8),
    ],
)
def test_thermal_zone(hdd18, cdd10, number):
    assert thermal_zone(hdd18, cdd10) == number


def months(*series):
    """Months on axis 0, one column per place."""
    return np.array(series, dtype=float).T


def test_marine():
    t = months(SEATTLE_T, PHOENIX_T, ATLANTA_T, MELBOURNE_T, SEATTLE_T)
    p = months(SEATTLE_P, PHOENIX_P, ATLANTA_P, MELBOURNE_P, SEATTLE_P)
    lat = np.array([47.6, 33.4, 33.7, -37.8, -37.8])
    # Seattle's months in the south: its wet season is the warm one there
    assert is_marine(t, p, lat).tolist() == [True, False, False, True, False]


def test_dry():
    t = months(SEATTLE_T, PHOENIX_T, ATLANTA_T)
    p = months(SEATTLE_P, PHOENIX_P, ATLANTA_P)
    assert is_dry(t, p).tolist() == [False, True, False]


def test_seasonal_dry():
    # 30 cm a year at 15 °C: dry with the rain in summer (30 < 58),
    # not with the rain in winter (30 < 30 is false)
    summer = [0, 0, 0, 50, 50, 50, 50, 50, 50, 0, 0, 0]
    winter = [50, 50, 50, 0, 0, 0, 0, 0, 0, 50, 50, 50]
    t = months([15] * 12, [15] * 12)
    p = months(summer, winter)
    assert is_dry(t, p).tolist() == [True, True]
    assert is_dry(t, p, lat=np.array([40.0, 40.0])).tolist() == [True, False]


def classify_one(hdd18, cdd10, t, p, lat):
    index = classify(
        np.array([hdd18]), np.array([cdd10]), months(t), months(p), np.array([lat])
    )
    return ASHRAE_ZONES[int(index[0])]


def test_classify():
    assert classify_one(2600, 2000, SEATTLE_T, SEATTLE_P, 47.6) == "4C"
    assert classify_one(500, 5500, PHOENIX_T, PHOENIX_P, 33.4) == "1B"
    assert classify_one(1500, 3000, ATLANTA_T, ATLANTA_P, 33.7) == "3A"
    assert classify_one(2600, 2000, MELBOURNE_T, MELBOURNE_P, -37.8) == "4C"


def test_marine_only_in_zones_3_to_5():
    # Seattle's months, but as warm or as cold as zone 2 or 6: no C
    assert classify_one(0, 4000, SEATTLE_T, SEATTLE_P, 47.6) == "2A"
    assert classify_one(4500, 800, SEATTLE_T, SEATTLE_P, 47.6) == "6A"


def test_no_letter_in_zones_7_and_8():
    assert classify_one(6000, 300, PHOENIX_T, PHOENIX_P, 65.0) == "7"
    assert classify_one(9000, 100, ATLANTA_T, ATLANTA_P, 65.0) == "8"

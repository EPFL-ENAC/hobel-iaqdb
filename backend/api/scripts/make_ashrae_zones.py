"""Make api/data/ashrae_169_0p25.tif and api/data/ashrae_169.geojson.gz, the
ASHRAE 169 climate zones of the buildings and of the map
(see docs/235-ashrae-climate-zones.md).

    python -m api.scripts.make_ashrae_zones MISTRY_DIR CRU_DIR
    python -m api.scripts.make_ashrae_zones --check stations.csv

The inputs are open data, downloaded by hand because they weigh 4 GB:

- MISTRY_DIR holds four annual GeoTIFF files of Mistry, M. N. (2019),
  "Historical global gridded degree-days: a high-spatial resolution database
  of CDD and HDD", PANGAEA, https://doi.org/10.1594/PANGAEA.903123, CC BY 4.0:
  gldas_0p25_deg_{hdd_base_T_10C,hdd_base_T_18C,cdd_base_T_18C,
  cdd_base_T_18p3C}_1970_2018_ann.tif, from HDD_GeoTIFF.tar.gz and
  CDD_GeoTIFF.tar.gz at https://hs.pangaea.de/model/MistryM_2019a/.
  0.25 degree, one band per year from 1970.
- CRU_DIR holds the monthly mean temperature and precipitation of CRU TS
  4.10 (Harris et al. 2020, https://doi.org/10.1038/s41597-020-0453-3,
  Open Database License): cru_ts4.10.{1991.2000,2001.2010,2011.2020}.
  {tmp,pre}.dat.nc, gunzipped, from
  https://crudata.uea.ac.uk/cru/data/hrg/cru_ts_4.10/. 0.5 degree.

The period is 1991 to 2018, the years both sources cover. ASHRAE 169 counts
the heating degree-days at 18.3 °C and the cooling degree-days at 10 °C;
both follow from the annual sums of Mistry, which add the same daily means,
with N days in the year:

    CDD10   = HDD10 + CDD18 - HDD18 + 8 N
    HDD18.3 = HDD18 - CDD18 + CDD18.3 + 0.3 N

The raster is uint8, value = index in api.services.ashrae.ASHRAE_ZONES + 1,
0 = sea or no data. The GeoJSON has one feature per zone, the cells merged,
simplified and rounded, for the map.

--check reads a CSV with the columns name, lat, lon, zone (such as the
station tables of ASHRAE 169, which may not be redistributed: keep that file
out of the repository) and prints how often the raster of the --out folder
agrees with it. --plain-dry builds with the dry rule of IECC alone, to compare
it with the default seasonal rule."""

import argparse
import calendar
import csv
import gzip
import json
import warnings
from collections import Counter
from importlib.resources import files
from pathlib import Path

import numpy as np
import rasterio
from api.services.ashrae import ASHRAE_ZONES, classify
from rasterio import features
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

FIRST_YEAR, LAST_YEAR = 1991, 2018
MISTRY_FIRST_YEAR = 1970
CRU_FILES = ("1991.2000", "2001.2010", "2011.2020")
TOLERANCE = 0.05  # degrees, a fifth of a cell
DECIMALS = 3
DATA = Path(str(files("api") / "data"))
RASTER = "ashrae_169_0p25.tif"
GEOJSON = "ashrae_169.geojson.gz"


def _mistry(folder: Path, name: str) -> tuple[np.ndarray, dict]:
    """The yearly mean over the period of one Mistry file, NaN at sea."""
    path = folder / f"gldas_0p25_deg_{name}_1970_2018_ann.tif"
    with rasterio.open(path) as src:
        bands = list(
            range(FIRST_YEAR - MISTRY_FIRST_YEAR + 1, LAST_YEAR - MISTRY_FIRST_YEAR + 2)
        )
        data = src.read(bands, masked=True).astype(float).filled(np.nan)
        profile = src.profile
    return data.mean(axis=0), profile


def degree_days(folder: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    """HDD18.3 and CDD10, the yearly means of 1991 to 2018."""
    hdd10, profile = _mistry(folder, "hdd_base_T_10C")
    hdd18, _ = _mistry(folder, "hdd_base_T_18C")
    cdd18, _ = _mistry(folder, "cdd_base_T_18C")
    cdd18p3, _ = _mistry(folder, "cdd_base_T_18p3C")
    days = np.mean(
        [366 if calendar.isleap(y) else 365 for y in range(FIRST_YEAR, LAST_YEAR + 1)]
    )
    cdd10 = hdd10 + cdd18 - hdd18 + 8 * days
    hdd18p3 = hdd18 - cdd18 + cdd18p3 + 0.3 * days
    return hdd18p3, cdd10, profile


def _cru(folder: Path, variable: str) -> np.ndarray:
    """The monthly means of 1991 to 2018, (12, rows, cols), NaN at sea."""
    months = []
    for decade in CRU_FILES:
        start = int(decade[:4])
        path = folder / f"cru_ts4.10.{decade}.{variable}.dat.nc"
        with rasterio.open(f"netcdf:{path}:{variable}") as src:
            years = [y for y in range(start, start + 10) if y <= LAST_YEAR]
            bands = list(range(1, 12 * len(years) + 1))
            data = src.read(bands, masked=True).astype(float).filled(np.nan)
        months.append(data.reshape(len(years), 12, *data.shape[1:]))
    return np.concatenate(months).mean(axis=0)


def _fill(data: np.ndarray, passes: int = 2) -> np.ndarray:
    """Fill NaN cells (axis -2 and -1) from the mean of their valid
    neighbors, a few cells deep, so a coastal cell of the 0.25 grid finds the
    0.5 cell next to it."""
    data = data.copy()
    for _ in range(passes):
        missing = np.isnan(data)
        if not missing.any():
            break
        padded = np.pad(
            data, [(0, 0)] * (data.ndim - 2) + [(1, 1), (1, 1)], constant_values=np.nan
        )
        rows, cols = data.shape[-2:]
        stack = np.stack(
            [
                padded[..., 1 + dr : 1 + dr + rows, 1 + dc : 1 + dc + cols]
                for dr in (-1, 0, 1)
                for dc in (-1, 0, 1)
            ]
        )
        with warnings.catch_warnings():
            # a cell with no valid neighbor stays NaN, for the next pass
            warnings.simplefilter("ignore", RuntimeWarning)
            means = np.nanmean(stack, axis=0)
        data = np.where(missing, means, data)
    return data


def climate(folder: Path, shape_0p25: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """Monthly temperature (°C) and precipitation (mm) on the 0.25 grid: each
    0.5 cell of CRU covers 2 x 2 cells of Mistry, with the same origin."""
    out = []
    for variable in ("tmp", "pre"):
        data = _fill(_cru(folder, variable))
        data = data.repeat(2, axis=-2).repeat(2, axis=-1)
        out.append(data[:, : shape_0p25[0], : shape_0p25[1]])
    return out[0], out[1]


def build(
    mistry: Path, cru: Path, seasonal_dry: bool = True
) -> tuple[np.ndarray, dict]:
    hdd18, cdd10, profile = degree_days(mistry)
    t, p = climate(cru, hdd18.shape)
    lat = profile["transform"].f + profile["transform"].e * (
        np.arange(hdd18.shape[0]) + 0.5
    )
    lat = np.broadcast_to(lat[:, None], hdd18.shape)
    land = (
        ~np.isnan(hdd18)
        & ~np.isnan(cdd10)
        & ~np.isnan(t).any(axis=0)
        & ~np.isnan(p).any(axis=0)
    )
    zones = np.zeros(hdd18.shape, dtype=np.uint8)
    zones[land] = (
        classify(
            hdd18[land], cdd10[land], t[:, land], p[:, land], lat[land], seasonal_dry
        )
        + 1
    )
    print(f"{land.sum()} land cells, {(~np.isnan(hdd18)).sum()} with degree-days")
    return zones, profile


def write_raster(zones: np.ndarray, profile: dict, path: Path) -> None:
    profile = {
        "driver": "GTiff",
        "dtype": "uint8",
        "count": 1,
        "width": zones.shape[1],
        "height": zones.shape[0],
        "crs": profile["crs"],
        "transform": profile["transform"],
        "nodata": 0,
        "compress": "deflate",
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(zones, 1)


def _round(coords):
    if isinstance(coords[0], (int, float)):
        return [round(c, DECIMALS) for c in coords]
    return [_round(c) for c in coords]


def write_geojson(zones: np.ndarray, profile: dict, path: Path) -> None:
    by_zone: dict[int, list] = {}
    for geometry, value in features.shapes(
        zones, mask=zones > 0, transform=profile["transform"]
    ):
        by_zone.setdefault(int(value), []).append(shape(geometry))
    out = []
    for value in sorted(by_zone):
        geometry = unary_union(by_zone[value]).simplify(
            TOLERANCE, preserve_topology=True
        )
        geojson = mapping(geometry)
        out.append(
            {
                "type": "Feature",
                "properties": {"zone": ASHRAE_ZONES[value - 1]},
                "geometry": {
                    "type": geojson["type"],
                    "coordinates": _round(geojson["coordinates"]),
                },
            }
        )
    text = json.dumps(
        {"type": "FeatureCollection", "features": out}, separators=(",", ":")
    )
    with gzip.open(path, "wt", compresslevel=9) as f:
        f.write(text)


def check(csv_path: Path, folder: Path) -> None:
    """Print how often the zones of the stations agree with the raster of the folder."""
    from api.services import geo as geo_module

    geo_module.ASHRAE_RASTER = folder / RASTER
    geo_module._ashrae_raster.cache_clear()
    geo = geo_module.GeoService()
    rows = list(csv.DictReader(open(csv_path)))
    counts: Counter = Counter()
    per_zone: dict[str, Counter] = {}
    confusion: Counter = Counter()
    for row in rows:
        expected = row["zone"]
        found = geo.readAshraeZone(float(row["lon"]), float(row["lat"]))
        stats = per_zone.setdefault(expected, Counter())
        stats["n"] += 1
        counts["n"] += 1
        if found is None:
            counts["none"] += 1
            stats["none"] += 1
            continue
        same_number = found[0] == expected[0]
        counts["number"] += same_number
        stats["number"] += same_number
        counts["near"] += abs(int(found[0]) - int(expected[0])) <= 1
        counts["zone"] += found == expected
        stats["zone"] += found == expected
        if same_number and len(expected) == 2:
            counts["letter_n"] += 1
            counts["letter"] += found == expected
        if found != expected:
            confusion[(expected, found)] += 1
    n = counts["n"]
    found_n = n - counts["none"]
    print(f"{n} stations, {counts['none']} outside the raster")
    print(
        f"number: {counts['number'] / found_n:.1%},"
        f" within one: {counts['near'] / found_n:.1%}"
    )
    print(f"zone: {counts['zone'] / found_n:.1%}")
    print(
        f"letter, where the number agrees: {counts['letter'] / counts['letter_n']:.1%}"
    )
    for zone in ASHRAE_ZONES:
        stats = per_zone.get(zone)
        if stats:
            got = stats["n"] - stats["none"]
            print(
                f"  {zone:>2}: {stats['n']:5} stations,"
                f" number {stats['number'] / got:.0%},"
                f" zone {stats['zone'] / got:.0%}"
            )
    print("most frequent differences (expected -> found):")
    for (expected, found), count in confusion.most_common(12):
        print(f"  {expected} -> {found}: {count}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "mistry", nargs="?", type=Path, help="folder of the Mistry GeoTIFF files"
    )
    parser.add_argument(
        "cru", nargs="?", type=Path, help="folder of the CRU TS NetCDF files"
    )
    parser.add_argument(
        "--check", type=Path, help="CSV of stations: name, lat, lon, zone"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DATA,
        help="output folder, and the raster --check reads",
    )
    parser.add_argument(
        "--plain-dry",
        action="store_true",
        help="the dry threshold of IECC alone, not after the season of the rain"
        " (see api.services.ashrae.is_dry)",
    )
    args = parser.parse_args()
    if args.mistry and args.cru:
        zones, profile = build(args.mistry, args.cru, seasonal_dry=not args.plain_dry)
        write_raster(zones, profile, args.out / RASTER)
        write_geojson(zones, profile, args.out / GEOJSON)
        counts = Counter(ASHRAE_ZONES[v - 1] for v in zones[zones > 0].ravel())
        print({zone: counts[zone] for zone in ASHRAE_ZONES})
    if args.check:
        check(args.check, args.out)


if __name__ == "__main__":
    main()

import gzip
import json
import logging
import threading
import time
from functools import lru_cache
from importlib.resources import files

import rasterio
import rasterio.windows
import requests
from api.config import config
from api.models.geo import ClimateZone, Elevation, Location
from api.services.ashrae import ASHRAE_ZONES
from shapely import Point, STRtree
from shapely.geometry import shape
from timezonefinder import TimezoneFinder

logger = logging.getLogger(__name__)

CLIMATE_ZONES = [
    "Af",
    "Am",
    "Aw",
    "BWh",
    "BWk",
    "BSh",
    "BSk",
    "Csa",
    "Csb",
    "Csc",
    "Cwa",
    "Cwb",
    "Cwc",
    "Cfa",
    "Cfb",
    "Cfc",
    "Dsa",
    "Dsb",
    "Dsc",
    "Dsd",
    "Dwa",
    "Dwb",
    "Dwc",
    "Dwd",
    "Dfa",
    "Dfb",
    "Dfc",
    "Dfd",
    "ET",
    "EF",
]


@lru_cache(maxsize=2)
def _climate_raster(precise: bool):
    name = (
        "koppen_geiger_1991_2020_0p00833333.tif"
        if precise
        else "koppen_geiger_1991_2020_0p1.tif"
    )
    # opened once, only the requested cell is read (raster is EPSG:4326)
    return rasterio.open(str(files("api") / "data" / name))


# ASHRAE 169 zones at 0.25 degree, made by api/scripts/make_ashrae_zones.py
ASHRAE_RASTER = files("api") / "data" / "ashrae_169_0p25.tif"
# how far a point in the sea looks for land, in cells (2 cells, about 50 km:
# the Shanghai city point of the local data lies 2 cells off the grid's land)
ASHRAE_MAX_CELLS = 2
# the cell offsets within ASHRAE_MAX_CELLS, the nearest first
_ASHRAE_NEIGHBORS = sorted(
    (
        (r, c)
        for r in range(-ASHRAE_MAX_CELLS, ASHRAE_MAX_CELLS + 1)
        for c in range(-ASHRAE_MAX_CELLS, ASHRAE_MAX_CELLS + 1)
    ),
    key=lambda rc: rc[0] ** 2 + rc[1] ** 2,
)


@lru_cache(maxsize=1)
def _ashrae_raster():
    # value = index in ASHRAE_ZONES + 1, 0 = sea or no data
    return rasterio.open(str(ASHRAE_RASTER))


@lru_cache(maxsize=1)
def ashrae_zones_geojson() -> bytes:
    """The gzip-compressed GeoJSON of the ASHRAE zones, for the map."""
    return (files("api") / "data" / "ashrae_169.geojson.gz").read_bytes()


# a point this far from every region of its country has no region (degrees,
# about 20 km): it covers coasts, the simplified edges of admin1.geojson.gz,
# and a city located by the center of its box, which can fall in the sea
# (San Francisco, Shanghai, Singapore lie 0.08 to 0.17 off their coast)
REGION_MAX_DISTANCE = 0.2


@lru_cache(maxsize=1)
def _regions() -> tuple[dict[str, tuple[list[str], STRtree]], STRtree]:
    """The first administrative level of each country (ISO2): its region
    names and a spatial index of their shapes, in the same order; then one
    index of every region, the land (built by api/scripts/make_admin1.py,
    see docs/235-region-level.md)."""
    with gzip.open(str(files("api") / "data" / "admin1.geojson.gz"), "rt") as f:
        features = json.load(f)["features"]
    by_country: dict[str, tuple[list[str], list]] = {}
    land = []
    for feature in features:
        names, shapes = by_country.setdefault(feature["properties"]["cc"], ([], []))
        names.append(feature["properties"]["name"])
        shapes.append(shape(feature["geometry"]))
        land.append(shapes[-1])
    countries = {
        cc: (names, STRtree(shapes)) for cc, (names, shapes) in by_country.items()
    }
    return countries, STRtree(land)


# GDAL datasets are not thread-safe
_raster_lock = threading.Lock()

_tf = TimezoneFinder()

# Nominatim usage policy: max 1 request/s, identifying User-Agent, cache results
# ponytail: per-process throttle and cache, a shared store if several backend pods
_nominatim_lock = threading.Lock()
_nominatim_last = 0.0


def _nominatim_search(city: str, country: str) -> tuple[float, float] | None:
    global _nominatim_last
    with _nominatim_lock:
        wait = 1 - (time.monotonic() - _nominatim_last)
        if wait > 0:
            time.sleep(wait)
        try:
            resp = requests.get(
                config.GEOCODER_URL,
                params={
                    "q": city,
                    "countrycodes": country,
                    "format": "jsonv2",
                    "limit": 1,
                },
                headers={"User-Agent": f"iaqdb ({config.APP_URL})"},
                timeout=10,
            )
        finally:
            _nominatim_last = time.monotonic()
    resp.raise_for_status()
    results = resp.json()
    if not results:
        return None
    return float(results[0]["lon"]), float(results[0]["lat"])


class GeoService:
    def readClimateZone(
        self, lon: float = 0, lat: float = 0, precise: bool = True
    ) -> ClimateZone:
        with _raster_lock:
            value = int(next(_climate_raster(precise).sample([(lon, lat)]))[0])
        name = "NA"
        if value > 0 and value <= 30:
            name = CLIMATE_ZONES[value - 1]
        return ClimateZone(id=value, name=name, lon=lon, lat=lat)

    def readAshraeZone(self, lon: float | None, lat: float | None) -> str | None:
        """The ASHRAE 169 climate zone of a point (4A, 7), None without a
        point. A 0.25 degree cell without land (a coast, an estuary, a city
        box center in the sea) takes the zone of the nearest land cell within
        ASHRAE_MAX_CELLS cells, else None."""
        if lon is None or lat is None:
            return None
        k = ASHRAE_MAX_CELLS
        with _raster_lock:
            raster = _ashrae_raster()
            row, col = raster.index(lon, lat)
            window = rasterio.windows.Window(col - k, row - k, 2 * k + 1, 2 * k + 1)
            cells = raster.read(1, window=window, boundless=True, fill_value=0)
        for r, c in _ASHRAE_NEIGHBORS:
            value = int(cells[k + r, k + c])
            if 0 < value <= len(ASHRAE_ZONES):
                return ASHRAE_ZONES[value - 1]
        return None

    def readRegion(
        self, lon: float | None, lat: float | None, country: str | None
    ) -> str | None:
        """The region (first administrative level: state, province, canton)
        of a point in a country (ISO2), None without a point or a country.
        Only a region of that country counts, so a wrong coordinate gives no
        region, not one of a neighbor. A point in the sea (coast, simplified
        edge, city box center) takes the nearest region of the country within
        REGION_MAX_DISTANCE, else None. A point on the land of another
        country gives None."""
        if lon is None or lat is None or not country:
            return None
        countries, land = _regions()
        regions = countries.get(country.strip().upper())
        if regions is None:
            return None
        names, tree = regions
        point = Point(lon, lat)
        inside = tree.query(point, predicate="intersects")
        if len(inside):
            return names[int(inside[0])]
        if len(land.query(point, predicate="intersects")):
            return None
        nearest = tree.query_nearest(point, max_distance=REGION_MAX_DISTANCE)
        if len(nearest):
            return names[int(nearest[0])]
        return None

    def queryElevation(self, lon: float = 0, lat: float = 0) -> Elevation:
        resp = requests.get(
            f"{config.ELEVATION_URL}",
            params={"locations": f"{lat},{lon}"},
            timeout=10,
        )
        content = resp.json()
        place = content["results"][0]
        return Elevation(altitude=place["elevation"], lon=lon, lat=lat)

    def locate(self, city: str | None, country: str | None) -> Location | None:
        """Geolocate a city in a country (ISO2), None when not found or when
        the geocoder fails. Buildings often share the same location, so
        external lookups are cached (failures are not, to be retried)."""
        if not city or not country:
            return None
        try:
            coords = _geocode(city.strip().lower(), country.strip().lower())
        except Exception as e:
            logger.warning(f"Geocoding '{city}, {country}' failed: {e}")
            return None
        if coords is None:
            return None
        lon, lat = coords
        altitude = None
        try:
            altitude = _elevation(lon, lat)
        except Exception as e:
            logger.warning(f"Elevation of '{city}, {country}' failed: {e}")
        zone = self.readClimateZone(lon, lat)
        return Location(
            long=lon,
            lat=lat,
            altitude=altitude,
            climate_zone=zone.name if zone.name != "NA" else None,
            timezone=_tf.timezone_at(lng=lon, lat=lat),
        )


@lru_cache(maxsize=4096)
def _geocode(city: str, country: str) -> tuple[float, float] | None:
    return _nominatim_search(city, country)


@lru_cache(maxsize=4096)
def _elevation(lon: float, lat: float) -> int:
    return round(GeoService().queryElevation(lon, lat).altitude)

from api.db import AsyncSession, get_session
from api.models.geo import (
    BuildingFeatures,
    ClimateZone,
    Elevation,
    Location,
    LocationQuery,
    TimeZone,
)
from api.services.catalog_version import CatalogVersionService
from api.services.explore.cache import respond
from api.services.geo import GeoService, ashrae_zones_geojson
from fastapi import APIRouter, Body, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from timezonefinder import TimezoneFinder

router = APIRouter()
tf = TimezoneFinder()


@router.get("/buildings", response_model=BuildingFeatures)
async def getBuildings(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Response:
    """The buildings of the data hub map, as GeoJSON points, without a
    geometry when a building has no coordinates. They change only with the
    catalog: they are cached under the catalog version, gzip compressed, and
    a browser that has them gets a 304."""
    version = await CatalogVersionService(session).get()
    return await respond(request, session, "map-buildings", {}, version)


@router.get("/climate-zone")
async def getClimateZone(
    lon: float = Query(0), lat: float = Query(0), precise: bool = Query(True)
) -> ClimateZone:
    service = GeoService()
    return service.readClimateZone(lon, lat, precise)


@router.get("/ashrae-zones", response_class=Response)
async def getAshraeZones() -> Response:
    """The ASHRAE 169 zones as GeoJSON polygons, one feature per zone with
    the property `zone` (docs/235-ashrae-climate-zones.md). The file is sent
    as it is stored, gzip-compressed; it changes only with a deploy."""
    return Response(
        content=ashrae_zones_geojson(),
        media_type="application/geo+json",
        headers={
            "Content-Encoding": "gzip",
            "Cache-Control": "public, max-age=86400",
        },
    )


@router.get("/elevation")
async def getElevation(lon: float = Query(0), lat: float = Query(0)) -> Elevation:
    service = GeoService()
    return service.queryElevation(lon, lat)


@router.get("/locate")
async def getLocation(
    city: str = Query(), country: str = Query(description="ISO2 country code")
) -> Location | None:
    return await run_in_threadpool(GeoService().locate, city, country)


@router.post("/locate")
async def getLocations(
    queries: list[LocationQuery] = Body(max_length=500),
) -> list[Location | None]:
    """Geolocate several city/country pairs, results in the same order"""
    service = GeoService()
    return await run_in_threadpool(
        lambda: [service.locate(q.city, q.country) for q in queries]
    )


@router.get("/timezone")
async def getTimezone(lon: float = Query(0), lat: float = Query(0)) -> TimeZone:
    return TimeZone(name=tf.timezone_at(lng=lon, lat=lat), lon=lon, lat=lat)

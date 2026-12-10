from api.db import AsyncSession, get_session
from api.models.geo import (
    BuildingFeature,
    BuildingFeatures,
    BuildingProperties,
    ClimateZone,
    Elevation,
    Geometry,
    Location,
    LocationQuery,
    TimeZone,
)
from api.services.building import BuildingService
from api.services.geo import GeoService
from api.utils.http import gzip_json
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
    """All the buildings that have coordinates, as GeoJSON points. The body is about
    0.6 MB for 1000 buildings and gzip makes it 15 times smaller: the map shows its
    markers only once it has the body"""
    features = [
        BuildingFeature(
            geometry=Geometry(coordinates=[building.long, building.lat], type="Point"),
            properties=BuildingProperties(
                id=str(building.id),
                identifier=str(building.identifier),
                country=building.country,
                city=building.city,
                climate_zone=building.climate_zone,
                altitude=building.altitude,
                age_group=building.age_group,
                socioeconomic_status=building.socioeconomic_status,
                building_type=building.type,
                construction_year=building.construction_year,
                outdoor_env=building.outdoor_env,
                mechanical_ventilation=building.mechanical_ventilation,
                mechanical_ventilation_types=ventilation_types or "",
                spaces_count=spaces_count,
                study_id=study_identifier,
                study_name=study_name,
            ),
            type="Feature",
        )
        for (
            building,
            study_identifier,
            study_name,
            spaces_count,
            ventilation_types,
        ) in await BuildingService(session).map_rows()
    ]
    body = BuildingFeatures(features=features, type="FeatureCollection")
    return gzip_json(request, body.model_dump_json().encode())


@router.get("/climate-zone")
async def getClimateZone(
    lon: float = Query(0), lat: float = Query(0), precise: bool = Query(True)
) -> ClimateZone:
    service = GeoService()
    return service.readClimateZone(lon, lat, precise)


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

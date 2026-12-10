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
from api.services.geo import GeoService, ashrae_zones_geojson
from api.services.study import StudyService
from fastapi import APIRouter, Body, Depends, Query, Response
from fastapi.concurrency import run_in_threadpool
from timezonefinder import TimezoneFinder

router = APIRouter()
tf = TimezoneFinder()


@router.get("/buildings")
async def getBuildings(
    session: AsyncSession = Depends(get_session),
) -> BuildingFeatures:
    studyResults = await StudyService(session).find({}, [], [])
    buildingsResult = await BuildingService(session).find({}, [], [])

    studies = {study.id: study for study in studyResults.data}

    features = []
    for building in buildingsResult.data:
        mechanical_ventilation_types = "|".join(
            set(
                [
                    space.mechanical_ventilation_type
                    for space in building.spaces
                    if space.mechanical_ventilation_type is not None
                ]
            )
        )
        if building.long is None or building.lat is None:
            continue
        geometry = Geometry(coordinates=[building.long, building.lat], type="Point")
        properties = BuildingProperties(
            id=str(building.id),
            identifier=str(building.identifier),
            country=building.country,
            city=building.city,
            climate_zone=building.climate_zone,
            ashrae_zone=building.ashrae_zone,
            altitude=building.altitude,
            age_group=building.age_group,
            socioeconomic_status=building.socioeconomic_status,
            building_type=building.type,
            construction_year=building.construction_year,
            outdoor_env=building.outdoor_env,
            mechanical_ventilation=building.mechanical_ventilation,
            mechanical_ventilation_types=mechanical_ventilation_types,
            spaces_count=len(building.spaces),
            study_id=studies[building.study_id].identifier,
            study_name=studies[building.study_id].name,
        )
        feature = BuildingFeature(
            geometry=geometry, properties=properties, type="Feature"
        )
        features.append(feature)
    return BuildingFeatures(features=features, type="FeatureCollection")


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

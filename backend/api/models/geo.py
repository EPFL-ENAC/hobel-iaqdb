from typing import List, Literal

from pydantic import BaseModel


class Geometry(BaseModel):
    coordinates: List[float]
    type: Literal["Point"]


class BuildingProperties(BaseModel):
    id: str
    identifier: str
    country: str | None = None
    city: str | None = None
    altitude: int | None = None
    climate_zone: str | None = None
    ashrae_zone: str | None = None
    age_group: str | None = None
    socioeconomic_status: str | None = None
    building_type: str | None = None
    construction_year: int | None = None
    outdoor_env: str | None = None
    mechanical_ventilation: str | None = None
    mechanical_ventilation_types: str | None = None
    spaces_count: int
    study_id: str
    study_name: str


class BuildingFeature(BaseModel):
    # None for a building without coordinates: the map counts it in its country
    geometry: Geometry | None
    properties: BuildingProperties
    type: Literal["Feature"]


class BuildingFeatures(BaseModel):
    features: List[BuildingFeature]
    type: Literal["FeatureCollection"]


class ClimateZone(BaseModel):
    id: int
    name: str
    lon: float
    lat: float


class Elevation(BaseModel):
    altitude: float
    lon: float
    lat: float


class TimeZone(BaseModel):
    name: str
    lon: float
    lat: float


class Location(BaseModel):
    long: float
    lat: float
    altitude: int | None = None
    climate_zone: str | None = None
    timezone: str | None = None


class LocationQuery(BaseModel):
    city: str | None = None
    country: str | None = None

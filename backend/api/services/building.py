from api.db import AsyncSession
from api.models.catalog import Building, BuildingsResult, Space, Study
from api.models.geo import (
    BuildingFeature,
    BuildingFeatures,
    BuildingProperties,
    Geometry,
)
from enacit4r_sql.utils.query import QueryBuilder
from fastapi import HTTPException
from sqlalchemy import distinct, func, literal
from sqlalchemy.orm import selectinload
from sqlalchemy.sql import text
from sqlmodel import col, select


class BuildingQueryBuilder(QueryBuilder):
    def build_count_query_with_joins(self, filter):
        query = self.build_count_query()
        query = self._apply_joins(query, filter)
        return query

    def build_query_with_joins(self, total_count, filter):
        start, end, query = self.build_query(total_count)
        query = self._apply_joins(query, filter)
        query = query.options(
            selectinload(Building.certifications),
            selectinload(Building.spaces),
            selectinload(Building.study),
        )
        return start, end, query

    def _apply_joins(self, query, filter):
        if "$study" in filter:
            query = query.join(Study, Study.id == Building.study_id)
        if "$space" in filter:
            query = query.join(Space, Building.id == Space.building_id)
        query = query.distinct()
        return query


class BuildingService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def count(self) -> int:
        """Count all buildings"""
        count = (
            await self.session.exec(text("select count(id) from building"))
        ).scalar()
        return count

    async def map_features(self) -> BuildingFeatures:
        """The buildings of the data hub map, their study and a summary of
        their spaces: a point each, or no geometry for a building without
        coordinates, which the map counts in its city or its country. One
        query, with the spaces grouped in the database: no study, dataset or
        space row is loaded."""
        spaces = (
            select(
                col(Space.building_id).label("building_id"),
                func.count().label("spaces_count"),
                # the distinct ventilation types, joined by "|": NULL types are left out
                func.string_agg(
                    distinct(Space.mechanical_ventilation_type), literal("|")
                ).label("ventilation_types"),
            )
            .group_by(col(Space.building_id))
            .subquery()
        )
        rows = await self.session.exec(
            select(
                Building,
                Study.identifier,
                Study.name,
                spaces.c.spaces_count,
                spaces.c.ventilation_types,
            )
            .join(Study, col(Study.id) == col(Building.study_id))
            .outerjoin(spaces, spaces.c.building_id == col(Building.id))
            .order_by(col(Building.id))
        )
        features = [
            BuildingFeature(
                geometry=Geometry(
                    coordinates=[building.long, building.lat], type="Point"
                )
                if building.long is not None and building.lat is not None
                else None,
                properties=BuildingProperties(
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
                    mechanical_ventilation_types=ventilation_types or "",
                    spaces_count=spaces_count or 0,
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
            ) in rows.all()
        ]
        return BuildingFeatures(features=features, type="FeatureCollection")

    async def get(self, building_id: int) -> Building:
        """Get a building by id"""
        res = await self.session.exec(
            select(Building)
            .where(Building.id == building_id)
            .options(
                selectinload(Building.certifications), selectinload(Building.spaces)
            )
        )
        building = res.one_or_none()
        if not building:
            raise HTTPException(status_code=404, detail="Building not found")

        return building

    async def delete(self, building_id: int) -> Building:
        """Delete a building by id"""
        res = await self.session.exec(
            select(Building).where(Building.id == building_id)
        )
        building = res.one_or_none()
        if not building:
            raise HTTPException(status_code=404, detail="Building not found")
        await self.session.delete(building)
        await self.session.commit()
        return building

    async def find(self, filter: dict, sort: list, range: list) -> BuildingsResult:
        """Get all buildings matching filter and range"""
        builder = BuildingQueryBuilder(
            Building, filter, sort, range, {"$study": Study, "$space": Space}
        )

        # Do a query to satisfy total count
        count_query = builder.build_count_query_with_joins(filter)
        total_count_query = await self.session.exec(count_query)
        total_count = total_count_query.one()

        # Main query
        start, end, query = builder.build_query_with_joins(total_count, filter)
        if total_count == 0:
            return BuildingsResult(
                total=total_count, skip=start, limit=end - start + 1, data=[]
            )

        # Execute query
        results = await self.session.exec(query)
        buildings = results.all()

        return BuildingsResult(
            total=total_count, skip=start, limit=end - start + 1, data=buildings
        )

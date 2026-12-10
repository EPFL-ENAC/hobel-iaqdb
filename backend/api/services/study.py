import json
import logging
import os
import tempfile
from collections import defaultdict

from api.db import AsyncSession
from api.models.catalog import (
    Building,
    Certification,
    Dataset,
    Instrument,
    InstrumentParameter,
    Person,
    PersonRead,
    Space,
    StudiesResult,
    Study,
    StudyDraft,
    StudySummariesResult,
    StudySummary,
    Variable,
)
from api.services.geo import GeoService
from api.services.s3 import copy_objects, delete_objects, s3_client
from api.services.study_file import StudyFileService
from enacit4r_sql.utils.query import QueryBuilder
from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import selectinload
from sqlalchemy.sql import text
from sqlmodel import col, select


class StudyQueryBuilder(QueryBuilder):
    def build_count_query_with_joins(self, filter):
        query = self.build_count_query()
        query = self._apply_joins(query, filter)
        return query

    def build_query_with_joins(self, total_count, filter):
        start, end, query = self.build_query(total_count)
        query = self._apply_joins(query, filter)
        return start, end, query

    def _apply_joins(self, query, filter):
        if "$building" in filter:
            query = query.join(Building, Study.id == Building.study_id)
        if "$space" in filter:
            # through the building when both are filtered, otherwise the rows are
            # the product of the study's buildings and spaces
            on = (
                Building.id == Space.building_id
                if "$building" in filter
                else Study.id == Space.study_id
            )
            query = query.join(Space, on)
        query = query.distinct()
        return query


class StudyService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def count(self) -> int:
        """Count all studies"""
        count = (await self.session.exec(text("select count(id) from study"))).scalar()
        return count

    async def get(self, study_id: int) -> Study:
        """Get a study by id"""
        res = await self.session.exec(
            select(Study)
            .where(Study.id == study_id)
            .options(
                selectinload(Study.contributors),
                selectinload(Study.buildings),
                selectinload(Study.instruments),
                selectinload(Study.datasets),
            )
        )
        study = res.one_or_none()
        if not study:
            raise HTTPException(status_code=404, detail="Study not found")

        return study

    async def get_by_identifier(self, study_identifier: str) -> Study:
        """Get a study by id"""
        res = await self.session.exec(
            select(Study)
            .where(Study.identifier == study_identifier)
            .options(
                selectinload(Study.contributors),
                selectinload(Study.buildings),
                selectinload(Study.instruments),
                selectinload(Study.datasets),
            )
        )
        study = res.one_or_none()
        if not study:
            raise HTTPException(status_code=404, detail="Study not found")

        return study

    async def delete(self, study_id: int) -> Study:
        """Delete a study by id"""
        res = await self.session.exec(select(Study).where(Study.id == study_id))
        study = res.one_or_none()
        return await self.delete_study(study)

    async def delete_by_identifier(self, study_identifier: str) -> Study:
        """Delete a study by identifier"""
        res = await self.session.exec(
            select(Study).where(Study.identifier == study_identifier)
        )
        study = res.one_or_none()
        return await self.delete_study(study)

    async def delete_study(self, study: Study) -> Study:
        """Delete a study and all its related data"""
        if not study:
            raise HTTPException(status_code=404, detail="Study not found")

        # Delete the study and its public files
        await self.session.delete(study)
        keys = await StudyFileService(self.session).remove(study.identifier, "pub")
        await self.session.commit()
        await delete_objects(
            keys + [s3_client.to_s3_key(f"pub/{study.identifier}/study.json")]
        )

        return study

    async def _page(self, filter: dict, sort: list, range: list, *options):
        """Count the studies matching filter, then get the page that range asks for,
        loading the relations that options name"""
        builder = StudyQueryBuilder(
            Study, filter, sort, range, {"$building": Building, "$space": Space}
        )

        # Do a query to satisfy total count
        count_query = builder.build_count_query_with_joins(filter)
        total_count_query = await self.session.exec(count_query)
        total_count = total_count_query.one()

        # Main query
        start, end, query = builder.build_query_with_joins(total_count, filter)
        if total_count == 0:
            return total_count, start, end - start + 1, []

        # Execute query
        results = await self.session.exec(query.options(*options))
        return total_count, start, end - start + 1, results.all()

    async def find(self, filter: dict, sort: list, range: list) -> StudiesResult:
        """Get all studies matching filter and range"""
        total, skip, limit, studies = await self._page(
            filter,
            sort,
            range,
            selectinload(Study.contributors),
            selectinload(Study.buildings),
            selectinload(Study.instruments),
            selectinload(Study.datasets),
        )
        return StudiesResult(total=total, skip=skip, limit=limit, data=studies)

    async def find_summaries(
        self, filter: dict, sort: list, range: list
    ) -> StudySummariesResult:
        """Get the summaries of the studies matching filter and range. The places
        and the counts come from grouped queries on the page's studies: no building
        or dataset row is loaded, the data hub lists all the studies at once"""
        total, skip, limit, studies = await self._page(filter, sort, range)
        ids = [study.id for study in studies]

        buildings_counts = dict(
            (
                await self.session.exec(
                    select(Building.study_id, func.count())
                    .where(col(Building.study_id).in_(ids))
                    .group_by(Building.study_id)
                )
            ).all()
        )
        datasets_counts = dict(
            (
                await self.session.exec(
                    select(Dataset.study_id, func.count())
                    .where(col(Dataset.study_id).in_(ids))
                    .group_by(Dataset.study_id)
                )
            ).all()
        )
        # a building without a country names no place, nor its city
        places = await self.session.exec(
            select(Building.study_id, Building.country, Building.city)
            .where(col(Building.study_id).in_(ids), col(Building.country).is_not(None))
            .distinct()
        )
        countries: dict[int, set[str]] = defaultdict(set)
        cities: dict[int, set[str]] = defaultdict(set)
        for study_id, country, city in places.all():
            countries[study_id].add(country)
            if city:
                cities[study_id].add(f"{city}, {country}")

        summaries = [
            StudySummary(
                id=study.id,
                identifier=study.identifier,
                name=study.name,
                description=study.description,
                countries=sorted(countries[study.id]),
                cities=sorted(cities[study.id]),
                start_year=study.start_year,
                end_year=study.end_year,
                buildings_count=buildings_counts.get(study.id, 0),
                datasets_count=datasets_counts.get(study.id, 0),
            )
            for study in studies
        ]
        return StudySummariesResult(total=total, skip=skip, limit=limit, data=summaries)

    async def save(self, study_draft: StudyDraft) -> Study:
        """Save the study draft in the database, replacing the existing study
        if one with same identifier exists."""

        files = StudyFileService(self.session)
        pub_folder = f"pub/{study_draft.identifier}"

        contributor_drafts = study_draft.contributors
        study_draft.contributors = []
        building_drafts = study_draft.buildings
        study_draft.buildings = []
        instrument_drafts = study_draft.instruments
        study_draft.instruments = []
        datasets_drafts = study_draft.datasets
        study_draft.datasets = []

        res = await self.session.exec(
            select(Study).where(Study.identifier == study_draft.identifier)
        )
        existing_study = res.one_or_none()
        if existing_study:
            # delete existing study
            await self.session.delete(existing_study)
            keys = await files.remove(study_draft.identifier, "pub")
            await self.session.commit()
            await delete_objects(keys)

        study = Study(**study_draft.model_dump())
        study.id = None
        self.session.add(study)
        await self.session.commit()
        await self.session.refresh(study)
        study_dict = study.model_dump()

        # Copy all study draft files to pub folder
        pairs = [
            (key, key.replace("/draft/", "/pub/"))
            for key in await files.keys(study_draft.identifier, "draft")
        ]
        await copy_objects(pairs)
        await files.add(study_draft.identifier, "pub", [pub for _, pub in pairs])
        await self.session.commit()

        # Contributors
        study_dict["contributors"] = []
        contributors = [
            Person(
                **contributor_draft.model_dump(exclude={"id", "study_id"}),
                id=None,
                study_id=study.id,
            )
            for contributor_draft in contributor_drafts
        ]
        self.session.add_all(contributors)
        await self.session.commit()
        for person in contributors:
            await self.session.refresh(person)
            study_dict["contributors"].append(
                PersonRead.model_validate(person).model_dump()
            )

        # Buildings
        study_dict["buildings"] = []
        geo = GeoService()
        for building_draft in building_drafts:
            space_drafts = building_draft.spaces
            building_draft.spaces = []
            certification_drafts = building_draft.certifications
            building_draft.certifications = []
            building = Building(**building_draft.model_dump())
            building.study_id = study.id
            building.id = None
            # derived from the final coordinates, never from the draft, so a
            # building moved in the contribute form gets the right region
            building.region = geo.readRegion(
                building.long, building.lat, building.country
            )
            building.ashrae_zone = geo.readAshraeZone(building.long, building.lat)

            self.session.add(building)
            await self.session.commit()
            await self.session.refresh(building)
            building_dict = building.model_dump()

            # Spaces
            building_dict["spaces"] = []
            spaces = []
            for space_draft in space_drafts:
                space = Space(**space_draft.model_dump())
                space.id = None
                space.study_id = study.id
                space.building_id = building.id
                self.session.add(space)
                spaces.append(space)
            await self.session.commit()
            for space in spaces:
                await self.session.refresh(space)
                building_dict["spaces"].append(space.model_dump())

            # Certifications
            building_dict["certifications"] = []
            certifications = []
            for certification_draft in certification_drafts:
                certification = Certification(**certification_draft.model_dump())
                certification.id = None
                certification.building_id = building.id
                self.session.add(certification)
                certifications.append(certification)
            await self.session.commit()
            for certification in certifications:
                await self.session.refresh(certification)
                building_dict["certifications"].append(certification.model_dump())

            study_dict["buildings"].append(building_dict)

        # Instruments
        study_dict["instruments"] = []
        for instrument_draft in instrument_drafts:
            parameters_drafts = instrument_draft.parameters
            instrument_draft.parameters = []
            instrument = Instrument(**instrument_draft.model_dump())
            instrument.id = None
            instrument.study_id = study.id
            self.session.add(instrument)
            await self.session.commit()
            await self.session.refresh(instrument)
            instrument_dict = instrument.model_dump()

            # Parameters
            instrument_dict["parameters"] = []
            for param_draft in parameters_drafts:
                param = InstrumentParameter(**param_draft.model_dump())
                param.id = None
                param.instrument_id = instrument.id
                self.session.add(param)
                await self.session.commit()
                await self.session.refresh(param)
                instrument_dict["parameters"].append(param.model_dump())

            study_dict["instruments"].append(instrument_dict)

        # Datasets
        study_dict["datasets"] = []
        for dataset_draft in datasets_drafts:
            variable_drafts = dataset_draft.variables
            dataset_draft.variables = []
            dataset = Dataset(**dataset_draft.model_dump())
            dataset.id = None
            dataset.study_id = study.id

            # Files
            if dataset_draft.folder:
                new_folder = dataset_draft.folder["path"].replace("/draft/", "/pub/")
                dataset.folder["path"] = new_folder
                children = []
                for child in dataset_draft.folder["children"]:
                    new_child = child.copy()
                    new_child["path"] = new_child["path"].replace("/draft/", "/pub/")
                    children.append(new_child)
                dataset.folder["children"] = children

            self.session.add(dataset)
            await self.session.commit()
            await self.session.refresh(dataset)
            dataset_dict = dataset.model_dump()

            # Variables
            dataset_dict["variables"] = []
            variables = []
            for variable_draft in variable_drafts:
                variable_draft.dataset_id = dataset.id
                variable = Variable(**variable_draft.model_dump())
                variable.id = None
                self.session.add(variable)
                variables.append(variable)
            await self.session.commit()
            for variable in variables:
                await self.session.refresh(variable)
                dataset_dict["variables"].append(variable.model_dump())
            study_dict["datasets"].append(dataset_dict)

        # Dump full study in JSON format
        with tempfile.TemporaryDirectory() as temp_dir:
            logging.debug(f"Temporary directory created at: {temp_dir}")
            temp_file_path = os.path.join(temp_dir, "study.json")
            with open(temp_file_path, "w") as temp_file:
                json.dump(study_dict, temp_file, indent=2)
            await s3_client.upload_local_file(
                temp_dir, "study.json", s3_folder=pub_folder
            )

        return await self.get(study.id)

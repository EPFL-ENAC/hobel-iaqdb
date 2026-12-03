from api.auth import User, kc_service
from api.db import AsyncSession, get_engine, get_session
from api.models.catalog import (
    Building,
    BuildingRead,
    BuildingsResult,
    DatasetRead,
    DatasetsResult,
    Instrument,
    InstrumentsResult,
    Space,
    SpacesResult,
    StudiesResult,
    Study,
    StudyRead,
    StudySummariesResult,
)
from api.services.building import BuildingService
from api.services.catalog_version import CatalogVersionService
from api.services.dataset import DatasetService
from api.services.explore.cache import respond
from api.services.instrument import InstrumentService
from api.services.publish import refresh_after_delete
from api.services.space import SpaceService
from api.services.study import StudyService
from api.services.study_readme import study_readme
from enacit4r_sql.utils.query import paramAsArray, paramAsDict
from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncEngine

router = APIRouter()


async def _published_data_changed(
    session: AsyncSession, engine: AsyncEngine, background_tasks: BackgroundTasks
) -> None:
    """Invalidate the explore caches for the catalog change now; the
    background task brings the continuous aggregates in line with the
    cascaded measurement deletes and bumps the version again after."""
    await CatalogVersionService(session).bump()
    await session.commit()
    background_tasks.add_task(refresh_after_delete, engine)


@router.get("/study-summaries", response_model=StudySummariesResult)
async def get_study_summaries(
    request: Request,
    filter: str = Query(None),
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
) -> StudySummariesResult:
    """Get the summaries of the studies: their places, years and counts.
    Every change of a published study bumps the catalog version: the
    summaries are cached under it, as the explore responses are."""
    version = await CatalogVersionService(session).get()
    params = {"filter": filter, "sort": sort, "range": range}
    params = {name: value for name, value in params.items() if value is not None}
    return await respond(request, session, "study-summaries", params, version)


@router.get("/studies", response_model=StudiesResult)
async def get_studies(
    filter: str = Query(None),
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
) -> StudiesResult:
    """Get all studies"""
    service = StudyService(session)
    res = await service.find(
        paramAsDict(filter), paramAsArray(sort), paramAsArray(range)
    )
    return res


@router.get("/study/{id}", response_model=StudyRead)
async def get_study(
    session: AsyncSession = Depends(get_session),
    *,
    id: str,
) -> Study:
    """Get a study by id or identifier"""
    service = StudyService(session)
    if id.isdigit():
        res = await service.get(int(id))
    else:
        res = await service.get_by_identifier(id)
    return res


@router.get("/study/{id}/readme", response_class=PlainTextResponse)
async def get_study_readme(
    session: AsyncSession = Depends(get_session),
    *,
    id: str,
) -> PlainTextResponse:
    """The README of a study's files, in Markdown, built from the catalog"""
    service = StudyService(session)
    if id.isdigit():
        study = await service.get(int(id))
    else:
        study = await service.get_by_identifier(id)
    return PlainTextResponse(study_readme(study), media_type="text/markdown")


@router.delete("/study/{id}")
async def delete_study(
    id: str,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    engine: AsyncEngine = Depends(get_engine),
    user: User = Depends(kc_service.require_admin()),
) -> None:
    """Delete study by id or identifier"""
    service = StudyService(session)
    if id.isdigit():
        await service.delete(int(id))
    else:
        await service.delete_by_identifier(id)
    await _published_data_changed(session, engine, background_tasks)


@router.get("/study/{id}/buildings", response_model=BuildingsResult)
async def get_study_buildings(
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
    *,
    id: int,
) -> BuildingsResult:
    """Get a study buildings by id"""
    service = BuildingService(session)
    res = await service.find({"study_id": id}, paramAsArray(sort), paramAsArray(range))
    return res


@router.get("/study/{id}/spaces", response_model=SpacesResult)
async def get_study_spaces(
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
    *,
    id: int,
) -> SpacesResult:
    """Get a study spaces by id"""
    service = SpaceService(session)
    res = await service.find({"study_id": id}, paramAsArray(sort), paramAsArray(range))
    return res


@router.get("/study/{id}/building/{building_id}/spaces", response_model=SpacesResult)
async def get_study_building_spaces(
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
    *,
    id: int,
    building_id: int,
) -> SpacesResult:
    """Get a study spaces by id"""
    service = SpaceService(session)
    res = await service.find(
        {"study_id": id, "building_id": building_id},
        paramAsArray(sort),
        paramAsArray(range),
    )
    return res


@router.get("/study/{id}/instruments", response_model=InstrumentsResult)
async def get_study_instruments(
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
    *,
    id: int,
) -> InstrumentsResult:
    """Get a study instruments by id"""
    service = InstrumentService(session)
    res = await service.find({"study_id": id}, paramAsArray(sort), paramAsArray(range))
    return res


@router.get("/study/{id}/datasets", response_model=DatasetsResult)
async def get_study_datasets(
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
    *,
    id: int,
) -> DatasetsResult:
    """Get a study instruments by id"""
    service = DatasetService(session)
    res = await service.find({"study_id": id}, paramAsArray(sort), paramAsArray(range))
    return res


@router.get("/buildings", response_model=BuildingsResult)
async def get_buildings(
    filter: str = Query(None),
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
) -> BuildingsResult:
    """Get all buildings"""
    service = BuildingService(session)
    res = await service.find(
        paramAsDict(filter), paramAsArray(sort), paramAsArray(range)
    )
    return res


@router.get("/building/{id}", response_model=BuildingRead)
async def get_building(
    session: AsyncSession = Depends(get_session),
    *,
    id: int,
) -> Building:
    """Get a building by id"""
    service = BuildingService(session)
    res = await service.get(id)
    return res


@router.delete("/building/{id}")
async def delete_building(
    id: int,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    engine: AsyncEngine = Depends(get_engine),
    user: User = Depends(kc_service.require_admin()),
) -> None:
    """Delete building by id"""
    service = BuildingService(session)
    await service.delete(id)
    await _published_data_changed(session, engine, background_tasks)


@router.get("/spaces", response_model=SpacesResult)
async def get_spaces(
    filter: str = Query(None),
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
) -> SpacesResult:
    """Get all spaces"""
    service = SpaceService(session)
    res = await service.find(
        paramAsDict(filter), paramAsArray(sort), paramAsArray(range)
    )
    return res


@router.get("/space/{id}", response_model=Space)
async def get_space(
    session: AsyncSession = Depends(get_session),
    *,
    id: int,
) -> Space:
    """Get a space by id"""
    service = SpaceService(session)
    res = await service.get(id)
    return res


@router.delete("/space/{id}")
async def delete_space(
    id: int,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    engine: AsyncEngine = Depends(get_engine),
    user: User = Depends(kc_service.require_admin()),
) -> None:
    """Delete space by id"""
    service = SpaceService(session)
    await service.delete(id)
    await _published_data_changed(session, engine, background_tasks)


@router.get("/instruments", response_model=InstrumentsResult)
async def get_instruments(
    filter: str = Query(None),
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
) -> InstrumentsResult:
    """Get all instruments"""
    service = InstrumentService(session)
    res = await service.find(
        paramAsDict(filter), paramAsArray(sort), paramAsArray(range)
    )
    return res


@router.get("/instrument/{id}", response_model=Instrument)
async def get_instrument(
    session: AsyncSession = Depends(get_session),
    *,
    id: int,
) -> Instrument:
    """Get an instrument by id"""
    service = InstrumentService(session)
    res = await service.get(id)
    return res


@router.get("/datasets", response_model=DatasetsResult)
async def get_datasets(
    filter: str = Query(None),
    sort: str = Query(None),
    range: str = Query(None),
    session: AsyncSession = Depends(get_session),
) -> DatasetsResult:
    """Get all datasets"""
    service = DatasetService(session)
    res = await service.find(
        paramAsDict(filter), paramAsArray(sort), paramAsArray(range)
    )
    return res


@router.get("/dataset/{id}", response_model=DatasetRead)
async def get_dataset(
    session: AsyncSession = Depends(get_session),
    *,
    id: int,
) -> DatasetRead:
    """Get a dataset by id"""
    service = DatasetService(session)
    res = await service.get(id)
    return res

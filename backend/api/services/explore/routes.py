"""The routes the explore cache computes, by name. The views and the warm-up
job compute a response from the same stored parameters, so a row of
`explore_cache` can be computed again without its request."""

from dataclasses import dataclass
from typing import Awaitable, Callable

from api.models.explore import ExploreQuery
from api.services.building import BuildingService
from api.services.explore.filters import canonical_filter
from api.services.explore.measurements import MeasurementQueryService
from api.services.explore.metadata import MetadataService
from api.services.explore.relationships import RelationshipService
from api.services.explore.schema import explore_schema
from api.services.study import StudyService
from enacit4r_sql.utils.query import paramAsArray, paramAsDict
from pydantic import BaseModel
from sqlmodel.ext.asyncio.session import AsyncSession

Compute = Callable[[AsyncSession, dict, int], Awaitable[BaseModel]]


@dataclass(frozen=True)
class Route:
    compute: Compute
    # the explore envelope leaves out the null fields, the catalog keeps them
    exclude_none: bool = True
    # a chart may be 5 minutes old in the browser; a list of studies the
    # admin just changed may not: it asks each time, a 304 is cheap
    cache_control: str = "private, max-age=300"
    # the parameters in the form the views store: the warm-up drops a row
    # stored in an older form, as no request reads its key again
    form: Callable[[dict], dict] = lambda params: params


def explore_params(query: ExploreQuery) -> dict:
    """The parameters of a query in one form: keys in another order or an
    equivalent filter give the same dict. `ExploreQuery` reads it back. An
    empty entity block filters nothing: the page sends `"$space": {}`, a
    script can leave it out, and both give the same dict."""
    params = query.model_dump(mode="json", by_alias=True, exclude_none=True)
    params.pop("filter", None)
    filter = canonical_filter(query.filter)
    if filter:
        params["filter"] = filter
    return params


def _explore_form(params: dict) -> dict:
    return explore_params(ExploreQuery.model_validate(params))


def _explore(service) -> Compute:
    async def compute(session: AsyncSession, params: dict, version: int):
        query = ExploreQuery.model_validate(params)
        return await service(session).query(query, version)

    return compute


async def _schema(session: AsyncSession, params: dict, version: int):
    return await explore_schema(session, version)


async def _study_summaries(session: AsyncSession, params: dict, version: int):
    return await StudyService(session).find_summaries(
        paramAsDict(params.get("filter")),
        paramAsArray(params.get("sort")),
        paramAsArray(params.get("range")),
    )


async def _map_buildings(session: AsyncSession, params: dict, version: int):
    return await BuildingService(session).map_features()


ROUTES: dict[str, Route] = {
    "schema": Route(_schema),
    "metadata": Route(_explore(MetadataService), form=_explore_form),
    "measurements": Route(_explore(MeasurementQueryService), form=_explore_form),
    "relationships": Route(_explore(RelationshipService), form=_explore_form),
    "study-summaries": Route(
        _study_summaries, exclude_none=False, cache_control="no-cache"
    ),
    "map-buildings": Route(
        _map_buildings, exclude_none=False, cache_control="no-cache"
    ),
}

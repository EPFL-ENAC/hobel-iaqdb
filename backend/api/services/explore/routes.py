"""The routes the explore cache computes, by name. The views and the warm-up
job compute a response from the same stored parameters, so a row of
`explore_cache` can be computed again without its request."""

import json
from dataclasses import dataclass
from typing import Awaitable, Callable

from api.models.explore import ExploreQuery
from api.services.explore.filters import parse_filter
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


def explore_params(query: ExploreQuery) -> dict:
    """The parameters of a query in one form: keys in another order or an
    equivalent filter give the same dict. `ExploreQuery` reads it back."""
    params = query.model_dump(mode="json", by_alias=True, exclude_none=True)
    params.pop("filter", None)
    filter = parse_filter(query.filter)
    if filter:
        params["filter"] = json.dumps(filter, sort_keys=True, separators=(",", ":"))
    return params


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


ROUTES: dict[str, Route] = {
    "schema": Route(_schema),
    "metadata": Route(_explore(MetadataService)),
    "measurements": Route(_explore(MeasurementQueryService)),
    "relationships": Route(_explore(RelationshipService)),
    "study-summaries": Route(
        _study_summaries, exclude_none=False, cache_control="no-cache"
    ),
}

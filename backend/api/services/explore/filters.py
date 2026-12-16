"""The catalog filter dialect (enacit4r-sql JSON, shared with /catalog/*),
anchored on the study: `{ ...study criteria, "$building": {...},
"$space": {...}, "$dataset": {...}, "$instrument": {...} }`.

Metadata queries apply the criteria on joined catalog tables; measurement
queries turn each block into an `id IN (...)` on the fact table, so the
fact scan never joins the catalog for filtering. `resolve_fact_filter`
reads the ids of each block first: with a literal list Postgres uses the
index of the fact column, with a subquery it reads every row of the
parameter (259 ms against 130 ms for the CO2 statistics of one country,
docs/199-explore-filter-change-latency.md). The small views without an index
on the id columns take the subquery: there a list of a few hundred ids adds
40 to 70 ms of planning and no speed."""

import json

from api.models.catalog import Building, Dataset, Instrument, Space, Study
from api.models.measurement import DatasetParameter
from api.services.explore.dimensions import (
    ASHRAE_GROUPS,
    ASHRAE_ZONE_GROUPS,
    BUILDING_CATEGORIES,
    KOPPEN_GROUPS,
    OTHER_CATEGORY,
    STUDY_DURATION,
    TIME_RESOLUTION,
    ZONE_GROUPS,
    Frame,
)
from enacit4r_sql.utils.query import QueryBuilder, paramAsDict
from fastapi import HTTPException
from sqlalchemy import bindparam, func, or_, tuple_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

NESTED = {
    "$building": "building",
    "$space": "space",
    "$dataset": "dataset",
    "$instrument": "instrument",
}
MODELS = {
    "study": Study,
    "building": Building,
    "space": Space,
    "dataset": Dataset,
    "instrument": Instrument,
}


def _group_clause(zone, groups: list[str | None], by_group: dict, by_zone: dict):
    """Buildings with a zone of one of the groups; None, with no zone of the
    mapping (null or "NA"), as the group dimensions bucket them."""
    unknown = [
        g
        for g in groups
        if g is not None and (not isinstance(g, str) or g not in by_group)
    ]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"unknown climate group {unknown}, expected one of"
            f" {sorted(by_group)}",
        )
    zones = [z for g in groups if g is not None for z in by_group[g]]
    clauses = [zone.in_(zones)] if zones else []
    if None in groups:
        clauses.append(or_(zone.is_(None), zone.not_in(list(by_zone))))
    return or_(*clauses)


def climate_group_clause(model, groups: list[str | None]):
    """Buildings with a Köppen-Geiger zone of one of the groups."""
    return _group_clause(model.climate_zone, groups, KOPPEN_GROUPS, ZONE_GROUPS)


def ashrae_group_clause(model, groups: list[str | None]):
    """Buildings with an ASHRAE 169 zone of one of the thermal numbers."""
    return _group_clause(model.ashrae_zone, groups, ASHRAE_GROUPS, ASHRAE_ZONE_GROUPS)


def building_category_clause(model, categories: list[str | None]):
    """Buildings with a type of one of the categories, as
    dimensions.building_category_of groups them; None, with no type or
    "unknown"."""
    known = [*BUILDING_CATEGORIES, OTHER_CATEGORY]
    unknown = [
        c
        for c in categories
        if c is not None and (not isinstance(c, str) or c not in known)
    ]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"unknown building category {unknown}, expected one of {known}",
        )
    kind = func.lower(model.type)
    mapped = [k for kinds in BUILDING_CATEGORIES.values() for k in kinds]
    kinds = [
        k
        for c in categories
        if c in BUILDING_CATEGORIES
        for k in BUILDING_CATEGORIES[c]
    ]
    clauses = [kind.in_(kinds)] if kinds else []
    if OTHER_CATEGORY in categories:
        clauses.append(kind.not_in([*mapped, "unknown"]))
    if None in categories:
        clauses.append(or_(kind.is_(None), kind == "unknown"))
    return or_(*clauses)


# filter fields that are no column of the model: a clause per list of values
DERIVED_FIELDS = {
    Building: {
        "building_category": building_category_clause,
        "climate_group": climate_group_clause,
        "ashrae_group": ashrae_group_clause,
    },
    Study: {
        "study_duration": lambda model, keys: STUDY_DURATION.clause(
            model.duration, keys
        )
    },
}

# Filter fields of a block read on `dataset_parameter`, by block and field:
# the clause per list of values. A dataset has a time step per parameter, so
# the criterion keeps its parameters in the band: the joined rows of a
# metadata count, the (dataset, parameter) readings of a measurement query.
PARAMETER_FIELDS = {
    ("dataset", "time_resolution"): lambda model, keys: TIME_RESOLUTION.clause(
        model.time_step, keys
    ),
}


def parse_filter(raw: str | None) -> dict:
    try:
        parsed = paramAsDict(raw)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=f"filter is not JSON: {e}")
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=422, detail="filter must be a JSON object")
    return parsed


def canonical_filter(raw: str | None) -> str | None:
    """The filter in one form: keys in another order or an equivalent filter
    give the same text. An empty entity block filters nothing: the page
    sends `"$space": {}`, a script can leave it out, and both give the same
    text. None for no filter."""
    filter = {
        name: value
        for name, value in parse_filter(raw).items()
        if not (name.startswith("$") and value == {})
    }
    if not filter:
        return None
    return json.dumps(filter, sort_keys=True, separators=(",", ":"))


def criteria_of(filter: dict) -> dict[str, dict]:
    """Non-empty criteria per entity: study (top level) and the nested blocks."""
    criteria = {}
    study = {k: v for k, v in filter.items() if k not in NESTED and v is not None}
    if study:
        criteria["study"] = study
    for key, entity in NESTED.items():
        block = filter.get(key)
        if isinstance(block, dict):
            block = {k: v for k, v in block.items() if v is not None}
            if block:
                criteria[entity] = block
    return criteria


def apply_criteria(statement, model, criteria: dict):
    derived = DERIVED_FIELDS.get(model, {})
    for field in [f for f in criteria if f in derived]:
        value = criteria[field]
        values = value if isinstance(value, list) else [value]
        statement = statement.where(derived[field](model, values))
    criteria = {f: v for f, v in criteria.items() if f not in derived}
    if not criteria:
        return statement
    builder = QueryBuilder(model, {}, [], [])
    try:
        return builder._apply_model_filter(statement, model, criteria)
    except AttributeError as e:
        raise HTTPException(
            status_code=422, detail=f"unknown filter field for {model.__name__}: {e}"
        )


def split_parameter_fields(entity: str, criteria: dict) -> tuple[dict, list]:
    """The criteria of the entity itself, and the clauses of its fields read
    on `dataset_parameter` (PARAMETER_FIELDS), each a function of the model."""
    own, clauses = {}, []
    for field, value in criteria.items():
        clause = PARAMETER_FIELDS.get((entity, field))
        if clause is None:
            own[field] = value
            continue
        values = value if isinstance(value, list) else [value]
        clauses.append(
            lambda model, clause=clause, values=values: clause(model, values)
        )
    return own, clauses


def apply_dataset_criteria(statement, criteria: dict):
    """The `$dataset` criteria on a statement over `dataset_parameter` joined
    to `dataset`, as the raw cap and the download read it: a field read on
    `dataset_parameter` keeps the rows that match, the others apply to
    `Dataset`."""
    own, clauses = split_parameter_fields("dataset", criteria)
    for clause in clauses:
        statement = statement.where(clause(DatasetParameter))
    return apply_criteria(statement, Dataset, own)


def apply_joined_filter(frame: Frame, statement, filter: dict):
    """Metadata: WHERE clauses on the joined catalog entities."""
    for entity, criteria in criteria_of(filter).items():
        own, clauses = split_parameter_fields(entity, criteria)
        for clause in clauses:
            statement = statement.where(clause(frame.use("parameter")))
        if own:
            statement = apply_criteria(statement, frame.use(entity), own)
    return statement


def id_subquery(entity: str, criteria: dict):
    model = MODELS[entity]
    return apply_criteria(select(model.id), model, criteria)


# above this many ids a block stays a subquery: such a filter keeps most rows,
# so the index does not help, and the statement text stays small
MAX_LITERAL_IDS = 2000


class FactFilter(dict):
    """A parsed filter with the ids of its blocks, by entity, as
    `resolve_fact_filter` read them. It is the filter itself for every other
    use."""

    def __init__(self, filter: dict, ids: dict[str, list[int]]):
        super().__init__(filter)
        self.ids = ids


async def resolve_fact_filter(session: AsyncSession, filter: dict) -> FactFilter:
    """The filter with the ids of each block that matches at most
    MAX_LITERAL_IDS rows. The ids come from the same criteria as the
    subquery of `apply_fact_filter`, read once for all the statements of the
    request."""
    ids = {}
    for entity, criteria in criteria_of(filter).items():
        own, _ = split_parameter_fields(entity, criteria)
        if not own:
            continue
        statement = id_subquery(entity, own).limit(MAX_LITERAL_IDS + 1)
        found = list((await session.exec(statement)).all())
        if len(found) <= MAX_LITERAL_IDS:
            ids[entity] = sorted(found)
    return FactFilter(filter, ids)


def apply_fact_filter(fact, statement, filter: dict, literal: bool = True):
    """Measurements: `column IN (ids matching the block)` on the fact table,
    as a literal list when `resolve_fact_filter` read the ids and `literal`
    is true (the table has an index on the column), else as a subquery."""
    return apply_id_filter(fact, statement, filter, [fact.c.parameter], literal)


def apply_id_filter(table, statement, filter: dict, parameters: list, literal: bool):
    """`apply_fact_filter` on any table with the `<entity>_id` columns the
    filter names. A field read on `dataset_parameter` keeps the rows whose
    (dataset, parameter) matches, for each of the parameter columns: a pair
    table keeps a pair only when both of its parameters match."""
    ids = getattr(filter, "ids", {})
    for entity, criteria in criteria_of(filter).items():
        column = table.c[f"{entity}_id"]
        own, clauses = split_parameter_fields(entity, criteria)
        for clause in clauses:
            pairs = select(DatasetParameter.dataset_id, DatasetParameter.parameter)
            pairs = pairs.where(clause(DatasetParameter))
            for parameter in parameters:
                statement = statement.where(
                    tuple_(table.c.dataset_id, parameter).in_(pairs)
                )
        if literal and entity in ids:
            # literal: the plan of a prepared statement does not see bound ids
            match = bindparam(f"{entity}_ids", ids[entity], expanding=True, unique=True)
            statement = statement.where(column.in_(match.render_literal_execute()))
        elif own:
            statement = statement.where(column.in_(id_subquery(entity, own)))
    return statement

"""Direct and queued ZIP exports of matched observations from relationship
charts (`observations.csv` + `README.md` + `metadata.json`), excluding
embargoed studies."""

import asyncio
import json
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from api.config import config
from api.models.catalog import Building, Dataset, Space, Study
from api.models.download import DownloadSelection, RelationshipDownloadSelection
from api.models.explore import ExploreQuery
from api.services.catalog_version import CATALOG_VERSION_ID
from api.services.explore.envelope import check_parameters
from api.services.explore.facts import Fact
from api.services.explore.filters import parse_filter
from api.services.explore.schema import METRICS
from fastapi import HTTPException
from sqlalchemy import Text, and_, cast, func, literal
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

# max rows served directly; larger exports go through the email queue
RELATIONSHIP_DIRECT_LIMIT = 500_000

METRIC_MODELS = {"space": Space, "building": Building}

# building columns exported dynamically from the SQLModel schema
BUILDING_META_COLS = [
    c
    for c in Building.__table__.columns
    if c.name not in ("id", "study_id", "identifier")
]

OBS_FIELDS = {
    "study_id": "Public study identifier.",
    "dataset": "Dataset name within the study.",
    "building_id": "Building identifier within the study.",
    "space_id": "Space identifier within the building.",
    "timestamp": "Hourly local wall-clock bucket (pollutant pairs only).",
    "x_variable": "X-axis variable slug (metric or pollutant).",
    "x_value": "Numeric X-axis value.",
    "y_variable": "Y-axis pollutant slug.",
    "y_value": "Numeric Y-axis value (space mean or hourly mean).",
    "y_unit": "Canonical unit of the Y-axis pollutant.",
    "building_*": "Building metadata columns from the catalog schema.",
}


def _query(sel: DownloadSelection | RelationshipDownloadSelection) -> ExploreQuery:
    return ExploreQuery(parameters=[], **{"from": sel.from_}, to=sel.to)


async def validate_vars(session: AsyncSession, x: str | None, y: str | None) -> None:
    if not x or not y:
        raise HTTPException(status_code=422, detail="relationship needs x and y")
    if y in METRICS:
        raise HTTPException(
            status_code=422,
            detail="a metric goes in x: y is fitted as a function of x",
        )
    if x == y:
        raise HTTPException(status_code=422, detail="x and y must be different")
    slugs = ([] if x in METRICS else [x]) + [y]
    await check_parameters(session, sorted(set(slugs)))


def _metric_base(query: ExploreQuery, flt: dict, x: str, y: str):
    entity, attr = x.split(".")
    fact = Fact("hour")
    inner = select(
        fact.c.dataset_id.label("dataset_id"),
        fact.c.space_id.label("space_id"),
        fact.c.building_id.label("building_id"),
        fact.c.study_id.label("study_id"),
        (func.sum(fact.value * fact.n) / func.sum(fact.n)).label("y"),
    )
    inner = fact.where(inner, query, flt, [y]).where(fact.c.space_id.isnot(None))
    sub = inner.group_by(
        fact.c.dataset_id, fact.c.space_id, fact.c.building_id, fact.c.study_id
    ).subquery("per_space")
    joined = (
        sub.join(Study, col(Study.id) == sub.c.study_id)
        .join(Dataset, col(Dataset.id) == sub.c.dataset_id)
        .join(Space, col(Space.id) == sub.c.space_id)
        .outerjoin(Building, col(Building.id) == sub.c.building_id)
    )
    return sub, joined, col(getattr(METRIC_MODELS[entity], attr))


def _pair_base():
    a, b = Fact("hour", "a"), Fact("hour", "b")
    joined = (
        a.table.join(
            b.table,
            and_(
                a.c.dataset_id == b.c.dataset_id,
                a.c.space_id == b.c.space_id,
                a.time == b.time,
            ),
        )
        .join(Study, col(Study.id) == a.c.study_id)
        .join(Dataset, col(Dataset.id) == a.c.dataset_id)
        .join(Space, col(Space.id) == a.c.space_id)
        .outerjoin(Building, col(Building.id) == a.c.building_id)
    )
    return a, b, joined


def relationship_datasets_statement(
    sel: DownloadSelection | RelationshipDownloadSelection,
):
    flt, query = parse_filter(sel.filter), _query(sel)
    assert sel.x and sel.y
    cols = (
        col(Dataset.id).label("dataset_id"),
        col(Dataset.name).label("dataset"),
        col(Study.id).label("study_id"),
        col(Study.identifier).label("study"),
        col(Study.name).label("study_name"),
        func.count().label("n_records"),
    )
    group = (Dataset.id, Dataset.name, Study.id, Study.identifier, Study.name)
    if sel.x in METRICS:
        _, joined, metric_col = _metric_base(query, flt, sel.x, sel.y)
        return (
            select(*cols)
            .select_from(joined)
            .where(metric_col.isnot(None))
            .group_by(*group)
            .order_by(Study.identifier, Dataset.id)
        )
    a, b, joined = _pair_base()
    stmt = (
        select(*cols)
        .select_from(joined)
        .group_by(*group)
        .order_by(Study.identifier, Dataset.id)
    )
    return a.where(stmt, query, flt, [sel.x]).where(
        b.c.parameter == sel.y, a.c.space_id.isnot(None)
    )


def observations_statement(
    sel: DownloadSelection | RelationshipDownloadSelection,
    y_unit: str,
    embargoed: set[int],
):
    flt, query = parse_filter(sel.filter), _query(sel)
    assert sel.x and sel.y
    b_cols = [c.label(f"building_{c.name}") for c in BUILDING_META_COLS]
    if sel.x in METRICS:
        sub, joined, metric_col = _metric_base(query, flt, sel.x, sel.y)
        stmt = (
            select(
                col(Study.identifier).label("study_id"),
                col(Dataset.name).label("dataset"),
                col(Building.identifier).label("building_id"),
                col(Space.identifier).label("space_id"),
                cast(literal(sel.x), Text).label("x_variable"),
                metric_col.label("x_value"),
                cast(literal(sel.y), Text).label("y_variable"),
                sub.c.y.label("y_value"),
                cast(literal(y_unit), Text).label("y_unit"),
                *b_cols,
            )
            .select_from(joined)
            .where(metric_col.isnot(None))
            .order_by(Study.identifier, Dataset.id, Space.identifier)
        )
    else:
        a, b, joined = _pair_base()
        stmt = (
            select(
                col(Study.identifier).label("study_id"),
                col(Dataset.name).label("dataset"),
                col(Building.identifier).label("building_id"),
                col(Space.identifier).label("space_id"),
                a.time.label("timestamp"),
                cast(literal(sel.x), Text).label("x_variable"),
                a.value.label("x_value"),
                cast(literal(sel.y), Text).label("y_variable"),
                b.value.label("y_value"),
                cast(literal(y_unit), Text).label("y_unit"),
                *b_cols,
            )
            .select_from(joined)
            .order_by(Study.identifier, Dataset.id, Space.identifier, a.time)
        )
        stmt = a.where(stmt, query, flt, [sel.x]).where(
            b.c.parameter == sel.y, a.c.space_id.isnot(None)
        )
    if embargoed:
        stmt = stmt.where(col(Study.id).notin_(sorted(embargoed)))
    return stmt


async def write_relationship_zip(
    pg,
    sel: DownloadSelection | RelationshipDownloadSelection,
    path: Path,
    *,
    title: str,
    description: str,
    created_at: datetime,
    direct_limit: int | None = None,
) -> int:
    from api.services.download import EMBARGOED_STUDIES, compile_query

    assert sel.x and sel.y
    async with pg.transaction(isolation="repeatable_read", readonly=True):
        version = await pg.fetchval(
            "SELECT version FROM catalog_version WHERE id = $1",
            CATALOG_VERSION_ID,
        )
        c_sql, c_args = compile_query(relationship_datasets_statement(sel))
        rows = await pg.fetch(c_sql, *c_args)
        emb_ids = {r["id"] for r in await pg.fetch(str(EMBARGOED_STUDIES))}
        kept = [r for r in rows if r["study_id"] not in emb_ids]
        embargoed = sorted({r["study"] for r in rows if r["study_id"] in emb_ids})
        total = sum(int(r["n_records"]) for r in kept)
        if total == 0:
            raise HTTPException(
                status_code=422, detail="no downloadable observations match"
            )
        if direct_limit is not None and total > direct_limit:
            raise HTTPException(
                status_code=413,
                detail=f"{total} observations exceed direct limit {direct_limit}",
            )
        slugs = sorted(set(([] if sel.x in METRICS else [sel.x]) + [sel.y]))
        params = [
            dict(r)
            for r in await pg.fetch(
                "SELECT slug, label, reference, unit FROM parameter"
                " WHERE slug = ANY($1::text[]) ORDER BY slug",
                slugs,
            )
        ]
        y_unit = next((p["unit"] or "" for p in params if p["slug"] == sel.y), "")
        study_ids = sorted({r["study_id"] for r in kept})
        studies = [
            dict(r)
            for r in await pg.fetch(
                "SELECT identifier, name, license, citation, doi FROM study"
                " WHERE id = ANY($1::int[]) ORDER BY identifier",
                study_ids,
            )
        ]
        sql, args = compile_query(observations_statement(sel, y_unit, emb_ids))
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            with zf.open("observations.csv", "w", force_zip64=True) as entry:

                async def write(data: bytes) -> None:
                    await asyncio.to_thread(entry.write, data)

                status = await pg.copy_from_query(
                    sql, *args, output=write, format="csv", header=True
                )
            exported = int(status.split()[-1])
            fields = {
                k: v
                for k, v in OBS_FIELDS.items()
                if k != "timestamp" or sel.x not in METRICS
            }
            meta = {
                "title": title,
                "description": description,
                "created_at": created_at.isoformat(),
                "database_version": version,
                "relationship": {
                    "x": sel.x,
                    "y": sel.y,
                    "grain": "space" if sel.x in METRICS else "hour",
                },
                "selection": {
                    "from": sel.from_.isoformat() if sel.from_ else None,
                    "to_excluded": sel.to.isoformat() if sel.to else None,
                    "filter": parse_filter(sel.filter),
                },
                "files": {"observations.csv": exported},
                "parameters": params,
                "field_definitions": fields,
                "studies": studies,
                "excluded_embargoed_studies": embargoed,
            }
            zf.writestr("metadata.json", json.dumps(meta, indent=2))
            zf.writestr(
                "README.md",
                _readme(meta, studies, params, fields, embargoed, exported),
            )
    return exported


def _readme(
    meta: dict,
    studies: list[dict],
    params: list[dict],
    fields: dict[str, str],
    embargoed: list[str],
    exported: int,
) -> str:
    rel = meta["relationship"]
    sel = meta["selection"]
    lines = [
        f"# {meta['title']}",
        "",
        meta["description"],
        "",
        f"Database version: {meta['database_version']}",
        "",
        "## Selection",
        "",
        f"- X: `{rel['x']}`",
        f"- Y: `{rel['y']}`",
        f"- Aggregation: {rel['grain']}",
        f"- From: {sel['from'] or '-'}",
        f"- To (excluded): {sel['to_excluded'] or '-'}",
        f"- Filter: `{json.dumps(sel['filter'])}`",
        f"- Observations: {exported}",
        "",
        "## Parameters and units",
        "",
        "| Parameter | Label | Unit |",
        "|---|---|---|",
        *[f"| `{p['slug']}` | {p['label']} | {p['unit'] or '-'} |" for p in params],
        "",
        "## Field definitions (`observations.csv`)",
        "",
        *[f"- `{k}`: {v}" for k, v in fields.items()],
        "",
        "## Studies, licenses and citations",
        "",
    ]
    for s in studies:
        lines += [
            f"### {s['name'] or s['identifier']} (`{s['identifier']}`)",
            f"- License: {s['license'] or '-'}",
            f"- Citation: {s['citation'] or '-'}",
            f"- DOI: {s['doi'] or '-'}",
            "",
        ]
    if embargoed:
        lines += ["## Excluded studies (embargo)", ""]
        lines += [f"- `{ident}`" for ident in embargoed]
    return "\n".join(lines)


async def build_relationship_download(
    session: AsyncSession,
    engine: AsyncEngine,
    sel: RelationshipDownloadSelection,
) -> tuple[tempfile.TemporaryDirectory, Path, str]:
    from api.services.download import safe_name

    await validate_vars(session, sel.x, sel.y)
    tmp_dir = tempfile.TemporaryDirectory(dir=config.DOWNLOAD_TMP_DIR or None)
    try:
        path = Path(tmp_dir.name) / "observations.zip"
        async with engine.connect() as conn:
            pg = (await conn.get_raw_connection()).driver_connection
            await write_relationship_zip(
                pg,
                sel,
                path,
                title=f"Matched observations: {sel.x} vs {sel.y}",
                description="Exported from IAQDB Explore relationship chart.",
                created_at=datetime.now(timezone.utc),
                direct_limit=RELATIONSHIP_DIRECT_LIMIT,
            )
        return tmp_dir, path, safe_name(f"iaqdb-relationships-{sel.x}-{sel.y}")
    except BaseException:
        tmp_dir.cleanup()
        raise

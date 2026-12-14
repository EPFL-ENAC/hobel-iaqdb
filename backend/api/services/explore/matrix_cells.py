"""The stored cells of the correlation matrix
(docs/266-correlation-matrix-pair-cells.md).

A cell is one pair of parameters, by one method, over one scope: the
canonical filter, period, qualifier and grain of the request. The parameters
of the request are not part of the scope, so a matrix with one more pollutant
reads the cells it shares with the last one and computes only its new pairs.
A cell is valid at one catalog version and one code version, as an entry of
`explore_cache`: a data change or new code makes it stale.

A split cell is the cell of one bucket of a Custom Pair split: its scope is
the scope of the request, narrowed to the bucket (`split_scope`). The sums of
a pair give the n and the fit of each bucket at once, but not a Spearman r:
that needs the ranks of every row. The fill job stores the split cells of
the unfiltered scope (`warmup.fill_split_cells`)."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import cache as once

from api.models.explore import ExploreQuery
from api.models.measurement import ExploreMatrixCell
from api.services.explore.filters import canonical_filter, criteria_of
from sqlalchemy import delete, or_, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

Pair = tuple[str, str]

# the code a cell depends on, under `api/`: a deploy that changes none of
# these files keeps the cells, so the fill job does not start over
CELL_FILES = (
    "services/explore/relationships.py",
    "services/explore/matrix_cells.py",
    "services/explore/pair_moments.py",
    "services/explore/pair_points.py",
    "services/explore/ranks.py",
    "services/explore/facts.py",
    "services/explore/filters.py",
    "services/explore/tables.py",
)


@once
def _source() -> str:
    from api.services.explore.cache import source_version

    return source_version(CELL_FILES)


def cell_code() -> str:
    """The code version of a cell. `cache.clear()` (the tests) bumps the
    generation, so it forgets the cells too. The cache module imports the
    routes, so it is imported here, not at the top."""
    from api.services.explore.cache import cache

    return f"{_source()}.{cache.generation}"


@dataclass
class Cell:
    """n co-timed hours over n_spaces spaces, their r (None for a constant
    variable or no hours), and the (study_id, n, n_spaces, r) of each study
    with co-timed hours."""

    n: int
    n_spaces: int
    r: float | None
    studies: list[tuple[int, int, int, float | None]] = field(default_factory=list)

    def of_study(self, study: int) -> "Cell":
        """The cell of one study alone. Its ranks are those of the study
        (relationships._ranked), so it equals the cell of a filter on the
        study."""
        for entry in self.studies:
            if entry[0] == study:
                return Cell(entry[1], entry[2], entry[3], [entry])
        return EMPTY_CELL()


def EMPTY_CELL() -> Cell:
    return Cell(0, 0, None, [])


def scope_of(query: ExploreQuery, grain: str) -> tuple[str, dict]:
    """The key of the scope of a query and its parameters."""
    dumped = query.model_dump(mode="json", by_alias=True)
    params = {
        "filter": canonical_filter(query.filter),
        "from": dumped["from"],
        "to": dumped["to"],
        "qualifier": dumped["qualifier"],
        "grain": grain,
    }
    params = {name: value for name, value in params.items() if value}
    from api.services.explore.cache import key_of

    return key_of("matrix-cell", params), params


def split_scope(
    query: ExploreQuery, grain: str, by: list[str], key: tuple
) -> tuple[str, dict]:
    """The scope of one bucket of a split: the scope of the query, the
    dimensions of the split and the key of the bucket."""
    _, params = scope_of(query, grain)
    params = {**params, "by": list(by), "key": list(key)}
    from api.services.explore.cache import key_of

    return key_of("matrix-cell", params), params


def unfiltered_scope() -> tuple[str, dict]:
    """The scope the fill job computes: no filter, no period, hourly means."""
    return scope_of(ExploreQuery(), "hour")


def single_study(grain: str, query: ExploreQuery, filter: dict) -> int | None:
    """The study of a filter that keeps exactly one study and nothing else,
    over the whole period at the hourly grain: its cells are the study
    entries of the unfiltered cells. None for any other filter."""
    if grain != "hour" or query.from_ or query.to:
        return None
    if set(criteria_of(filter)) != {"study"}:
        return None
    ids = getattr(filter, "ids", {}).get("study")
    return ids[0] if ids is not None and len(ids) == 1 else None


class CellStore:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def read(
        self, scope: str, method: str, pairs: list[Pair], version: int, code: str
    ) -> dict[Pair, Cell]:
        """The valid cells of the scope among `pairs`, by pair."""
        if not pairs:
            return {}
        table = ExploreMatrixCell
        statement = select(
            table.a, table.b, table.n, table.n_spaces, table.r, table.studies
        ).where(
            col(table.scope) == scope,
            col(table.method) == method,
            tuple_(col(table.a), col(table.b)).in_(pairs),
            col(table.catalog_version) == version,
            col(table.code_version) == code,
        )
        rows = (await self.session.exec(statement)).all()
        return {
            (a, b): Cell(n, n_spaces, r, [tuple(s) for s in studies])
            for a, b, n, n_spaces, r, studies in rows
        }

    async def read_scopes(
        self, scopes: list[str], method: str, pair: Pair, version: int, code: str
    ) -> dict[str, Cell]:
        """The valid cells of `pair` among `scopes`, by scope: the split
        cells of the buckets of a split."""
        if not scopes:
            return {}
        table = ExploreMatrixCell
        statement = select(
            table.scope, table.n, table.n_spaces, table.r, table.studies
        ).where(
            col(table.scope).in_(scopes),
            col(table.method) == method,
            col(table.a) == pair[0],
            col(table.b) == pair[1],
            col(table.catalog_version) == version,
            col(table.code_version) == code,
        )
        rows = (await self.session.exec(statement)).all()
        return {
            scope: Cell(n, n_spaces, r, [tuple(s) for s in studies])
            for scope, n, n_spaces, r, studies in rows
        }

    async def write(
        self,
        scope: str,
        params: dict,
        method: str,
        cells: dict[Pair, Cell],
        version: int,
        code: str,
    ) -> None:
        """Store the cells. The caller commits: the response cache commits
        after the computation, the fill job after each pair."""
        entries = [(scope, params, pair, cell) for pair, cell in cells.items()]
        await self.write_many(method, entries, version, code)

    async def write_many(
        self,
        method: str,
        entries: list[tuple[str, dict, Pair, Cell]],
        version: int,
        code: str,
    ) -> None:
        """Store (scope, params, pair, cell) entries: the cells of several
        scopes, as the buckets of a split. The caller commits."""
        if not entries:
            return
        table = ExploreMatrixCell.__table__
        now = datetime.now(timezone.utc)
        statement = insert(table).values(
            [
                {
                    "scope": scope,
                    "method": method,
                    "a": a,
                    "b": b,
                    "params": params,
                    "catalog_version": version,
                    "code_version": code,
                    "n": cell.n,
                    "n_spaces": cell.n_spaces,
                    "r": cell.r,
                    "studies": [list(s) for s in cell.studies],
                    "computed_at": now,
                }
                # in the order of the key: concurrent writes lock in one order
                for scope, params, (a, b), cell in sorted(
                    entries, key=lambda entry: (entry[0], entry[2])
                )
            ]
        )
        new = statement.excluded
        statement = statement.on_conflict_do_update(
            index_elements=[table.c.scope, table.c.method, table.c.a, table.c.b],
            set_={
                name: new[name]
                for name in (
                    "params",
                    "catalog_version",
                    "code_version",
                    "n",
                    "n_spaces",
                    "r",
                    "studies",
                    "computed_at",
                )
            },
            # a slow request of an older version keeps a newer cell
            where=table.c.catalog_version <= new.catalog_version,
        )
        await self.session.exec(statement)

    async def drop_stale(self, version: int, code: str) -> None:
        table = ExploreMatrixCell
        await self.session.exec(
            delete(table).where(
                or_(
                    col(table.catalog_version) != version,
                    col(table.code_version) != code,
                )
            )
        )

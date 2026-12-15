"""Spearman fits ranked in the backend, not in SQL.

A Spearman r ranks x and y inside each bucket, and inside each bucket and
study: four window sorts over every paired row in SQL. They spill to disk,
and on the largest pairs they took half of a 15 s request (CO2 and
temperature by building type, 1.6 million hourly pairs, measured on
2026-12-14). Here the paired rows come once through COPY, as CSV, and pandas
ranks them: the same r in about a tenth of the time.

The rows carry their ids, not their bucket keys: `bucket_keys` reads the
keys of each distinct (dataset, building, space, study) in one small query,
so a row costs four integers and two floats, and one scan serves several
splits (the fill job of `warmup.py`).

`fit_rows` gives the rows of `relationships.fit_statement`, so the callers
read them as they read the SQL fit."""

import asyncio
import tempfile

import numpy as np
import pandas as pd
from api.services.explore.envelope import key_text
from api.services.explore.pair_points import id_frame
from sqlalchemy import ARRAY, Integer, bindparam, func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

IDS = ["dataset_id", "building_id", "space_id", "study_id"]
COLUMNS = [*IDS, "x", "y"]
# a row with no space is one of its building: NA, not 0
DTYPES = {
    "dataset_id": "int64",
    "building_id": "Int64",
    "space_id": "Int64",
    "study_id": "int64",
    "x": "float64",
    "y": "float64",
}


async def copy_frame(
    session: AsyncSession, statement, max_rows: int | None = None
) -> pd.DataFrame | None:
    """The rows of `statement`, a select of COLUMNS, as a DataFrame. COPY in
    CSV keeps 1.6 million rows to about 90 MB of text in a temporary file,
    and pandas parses it in C: SQLAlchemy rows of the same took 1.1 GB and
    3 s more. The values of the statement stay bound parameters. It runs in
    the session's transaction. With `max_rows`, None when the statement has
    more rows: the file stops growing there and pandas never parses it. The
    parse runs in a thread, so the event loop keeps answering."""
    conn = await session.connection()
    compiled = statement.compile(
        dialect=conn.dialect, compile_kwargs={"render_postcompile": True}
    )
    args = [compiled.params[name] for name in compiled.positiontup or ()]
    raw = (await conn.get_raw_connection()).driver_connection
    with tempfile.TemporaryFile() as file:
        rows = 0

        async def write(chunk: bytes) -> None:
            nonlocal rows
            if max_rows is not None and rows > max_rows:
                return
            # one line per row: the values are numbers, never quoted text
            rows += chunk.count(b"\n")
            file.write(chunk)

        await raw.copy_from_query(compiled.string, *args, output=write, format="csv")
        if max_rows is not None and rows > max_rows:
            return None
        if file.tell() == 0:
            return pd.DataFrame(
                {name: pd.Series(dtype=t) for name, t in DTYPES.items()}
            )
        file.seek(0)
        return await asyncio.to_thread(
            pd.read_csv, file, names=COLUMNS, dtype=DTYPES
        )


async def bucket_keys(
    session: AsyncSession, frame: pd.DataFrame, splits: list[list]
) -> list[tuple[np.ndarray, list[tuple]]]:
    """For each split (a list of dimension specs over catalog entities), the
    bucket of each row of `frame` and the key of each bucket: (codes, keys),
    codes[i] the index in keys of row i's bucket. The keys are those of the
    SQL fit (`key_text` of each spec's column)."""
    if frame.empty:
        return [(np.zeros(0, dtype=np.int64), []) for _ in splits]
    grouped = frame.groupby(IDS, dropna=False, sort=False)
    # both in the order of first appearance: group i is distinct[i]
    of_row = grouped.ngroup().to_numpy()
    distinct = grouped.head(1)[IDS]

    def ids(name: str) -> list:
        return [None if pd.isna(v) else int(v) for v in distinct[name]]

    table = (
        func.unnest(*(bindparam(name, ids(name), type_=ARRAY(Integer)) for name in IDS))
        .table_valued(*IDS, with_ordinality="i")
        .render_derived(name="ids")
    )
    frame_ids = id_frame(table)
    specs = [spec for split in splits for spec in split]
    columns = [spec.column(frame_ids) for spec in specs]
    statement = select(table.c.i, *columns).select_from(frame_ids.select_from)
    # one key per distinct ids, ordinality from 1
    keyed = [()] * len(distinct)
    if specs:
        for row in (await session.exec(statement)).all():
            keyed[int(row[0]) - 1] = tuple(key_text(v) for v in row[1:])
    result = []
    start = 0
    for split in splits:
        width = len(split)
        keys: list[tuple] = []
        index: dict[tuple, int] = {}
        code_of_group = np.empty(len(distinct), dtype=np.int64)
        for group, key in enumerate(keyed):
            key = key[start : start + width]
            code_of_group[group] = index.setdefault(key, len(keys))
            if code_of_group[group] == len(keys):
                keys.append(key)
        result.append((code_of_group[of_row], keys))
        start += width
    return result


def _moments(frame: pd.DataFrame, by: list[str], a: str, b: str) -> pd.DataFrame:
    """Per group of `by`: n, the means of a and b, and the centered sums
    saa, sbb, sab. A constant column gets exact zero sums, as in Postgres:
    the mean of equal floats can differ from them in the last bit."""
    grouped = frame.groupby(by, sort=False)
    da = frame[a] - grouped[a].transform("mean")
    db = frame[b] - grouped[b].transform("mean")
    sums = pd.DataFrame(
        {"aa": da * da, "bb": db * db, "ab": da * db}, index=frame.index
    )
    for name in by:
        sums[name] = frame[name]
    out = sums.groupby(by, sort=False).sum()
    out["n"] = grouped.size()
    out["ma"] = grouped[a].mean()
    out["mb"] = grouped[b].mean()
    constant_a = grouped[a].min() == grouped[a].max()
    constant_b = grouped[b].min() == grouped[b].max()
    out.loc[constant_a, ["aa", "ab"]] = 0.0
    out.loc[constant_b, ["bb", "ab"]] = 0.0
    return out


def _corr(saa: float, sbb: float, sab: float) -> float | None:
    """Postgres `corr`: null when a side is constant."""
    if saa == 0 or sbb == 0:
        return None
    return float(np.clip(sab / np.sqrt(saa * sbb), -1.0, 1.0))


def fit_rows(frame: pd.DataFrame, codes: np.ndarray, keys: list[tuple]) -> list[tuple]:
    """The rows of `relationships.fit_statement` for Spearman, from the
    paired rows of `frame` (x, y, space_id, study_id) and the bucket of each
    row: per bucket, (*key, n, slope, intercept, r2, r, n_spaces, None, 1)
    with the least-squares fit of the values and the r of their ranks in the
    bucket; then per study in it, (*key, n, None, None, None, r, n_spaces,
    study_id, 0) with the r of the ranks in the bucket and the study."""
    if frame.empty:
        return []
    rows = pd.DataFrame(
        {
            "bucket": codes,
            "study": frame["study_id"].to_numpy(),
            "space": frame["space_id"],
            "x": frame["x"].to_numpy(),
            "y": frame["y"].to_numpy(),
        }
    )
    # average ranks for ties, as Spearman's rho requires
    pooled = rows.groupby("bucket", sort=False)
    rows["rx"] = pooled["x"].rank(method="average")
    rows["ry"] = pooled["y"].rank(method="average")
    values = _moments(rows, ["bucket"], "x", "y")
    ranks = _moments(rows, ["bucket"], "rx", "ry")
    spaces = pooled["space"].nunique()

    by_study = rows.groupby(["bucket", "study"], sort=False)
    rows["rx"] = by_study["x"].rank(method="average")
    rows["ry"] = by_study["y"].rank(method="average")
    study_ranks = _moments(rows, ["bucket", "study"], "rx", "ry")
    study_spaces = by_study["space"].nunique()

    out = []
    for bucket, v in values.iterrows():
        key = keys[bucket]
        slope = intercept = r2 = None
        if v.aa != 0:
            slope = float(v.ab / v.aa)
            intercept = float(v.mb - slope * v.ma)
            r2 = 1.0 if v.bb == 0 else float(v.ab * v.ab / (v.aa * v.bb))
        rank = ranks.loc[bucket]
        r = _corr(rank.aa, rank.bb, rank.ab)
        out.append(
            (*key, int(v.n), slope, intercept, r2, r, int(spaces[bucket]), None, 1)
        )
    for (bucket, study), s in study_ranks.iterrows():
        r = _corr(s.aa, s.bb, s.ab)
        n_spaces = int(study_spaces[(bucket, study)])
        out.append(
            (*keys[bucket], int(s.n), None, None, None, r, n_spaces, int(study), 0)
        )
    return out

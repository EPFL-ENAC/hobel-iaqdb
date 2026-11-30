"""Fill the time steps of the data loaded before migration 5c1e7a9b3f20
(see docs/228-coverage-views.md).

    make fill-time-steps

The migration adds `dataset_parameter.time_step` and leaves it empty, so the
backend starts without reading every reading. A data upload fills it for the
datasets it loads. This script fills it for the others, from their readings:
run it once after the deploy that brings the migration. The database is the
one DB_HOST, DB_PORT and DB_NAME name, so a port-forward reaches dev or prod.

Each dataset is one transaction. If you stop the script, run it again: it
continues with the datasets that still have no time step. A dataset without
the readings to compute one stays without, and the next run reads it again."""

import argparse
import asyncio
import time

from api.config import config
from api.services.measurement import MeasurementService
from sqlalchemy.ext.asyncio import create_async_engine


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--allow-prod",
        action="store_true",
        help="write even when S3_PATH_PREFIX points at production",
    )
    args = parser.parse_args()
    asyncio.run(run(args.allow_prod))


async def run(allow_prod: bool = False) -> None:
    if not allow_prod and "prod" in config.S3_PATH_PREFIX:
        raise RuntimeError(
            f"Refusing to write into S3_PATH_PREFIX={config.S3_PATH_PREFIX}"
            " (pass --allow-prod to write to production on purpose)"
        )
    target = f"{config.DB_NAME} on {config.DB_HOST}:{config.DB_PORT}"
    engine = create_async_engine(config.DB_URL)
    try:
        service = MeasurementService(engine)
        ids = await service.datasets_without_time_step()
        print(f"{len(ids)} datasets without a time step in {target}")
        for n, dataset_id in enumerate(ids, start=1):
            started = time.monotonic()
            await service.fill_time_steps(dataset_id)
            elapsed = time.monotonic() - started
            print(f"[{n}/{len(ids)}] dataset {dataset_id}: {elapsed:.1f} s", flush=True)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    main()

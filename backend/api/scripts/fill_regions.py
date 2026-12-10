"""Fill the regions of the buildings loaded before migration 5e8a1c3d9f27
(see docs/235-region-level.md).

    make fill-regions

The migration adds `building.region` and leaves it empty. Publishing a study
fills it for the buildings of that study. This script fills it for the
others, from their coordinates and country: run it once after the deploy
that brings the migration. The database is the one DB_HOST, DB_PORT and
DB_NAME name, so a port-forward reaches dev or prod.

All buildings are one transaction, and the catalog version goes up with
them, so Explore drops the answers it cached before. A building without
coordinates, or out of every region of its country, stays without a region,
and the next run reads it again."""

import argparse
import asyncio

from api.config import config
from api.models.catalog import Building
from api.services.catalog_version import CatalogVersionService
from api.services.geo import GeoService
from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession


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
        async with AsyncSession(engine) as session:
            found = await fill_regions(session)
            print(f"{found} buildings got a region in {target}")
    finally:
        await engine.dispose()


async def fill_regions(session: AsyncSession) -> int:
    """Set the region of the buildings without one, commit, and return how
    many got one. Those left without are printed by country."""
    buildings = (
        await session.exec(select(Building).where(Building.region.is_(None)))
    ).all()
    geo = GeoService()
    found = 0
    missing: dict[str, int] = {}
    for building in buildings:
        building.region = geo.readRegion(building.long, building.lat, building.country)
        if building.region is None:
            key = building.country or "no country"
            missing[key] = missing.get(key, 0) + 1
        else:
            found += 1
            session.add(building)
    if found:
        await CatalogVersionService(session).bump()
    await session.commit()
    for country, count in sorted(missing.items()):
        print(f"{country}: {count} buildings without a region")
    return found


if __name__ == "__main__":
    main()

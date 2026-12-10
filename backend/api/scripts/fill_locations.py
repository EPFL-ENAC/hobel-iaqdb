"""Fill the region and the ASHRAE zone of the buildings loaded before
migrations 5e8a1c3d9f27 and a3c9e5b71d42 (see docs/235-region-level.md and
docs/235-ashrae-climate-zones.md).

    make fill-locations

The migrations add `building.region` and `building.ashrae_zone` and leave
them empty. Publishing a study fills them for the buildings of that study.
This script fills them for the others, from their coordinates and country:
run it once after the deploy that brings the migrations. The database is the
one DB_HOST, DB_PORT and DB_NAME name, so a port-forward reaches dev or prod.

All buildings are one transaction, and the catalog version goes up with
them, so Explore drops the answers it cached before. A building without
coordinates, or out of every region of its country, stays without a value,
and the next run reads it again."""

import argparse
import asyncio

from api.config import config
from api.models.catalog import Building
from api.services.catalog_version import CatalogVersionService
from api.services.geo import GeoService
from sqlalchemy import or_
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
            found = await fill_locations(session)
            print(f"{found} buildings got a region or an ASHRAE zone in {target}")
    finally:
        await engine.dispose()


async def fill_locations(session: AsyncSession) -> int:
    """Set the region and the ASHRAE zone of the buildings without one,
    commit, and return how many changed. The buildings left without a region
    or a zone are printed by country."""
    buildings = (
        await session.exec(
            select(Building).where(
                or_(Building.region.is_(None), Building.ashrae_zone.is_(None))
            )
        )
    ).all()
    geo = GeoService()
    changed = 0
    missing: dict[tuple[str, str], int] = {}
    for building in buildings:
        before = (building.region, building.ashrae_zone)
        if building.region is None:
            building.region = geo.readRegion(
                building.long, building.lat, building.country
            )
        if building.ashrae_zone is None:
            building.ashrae_zone = geo.readAshraeZone(building.long, building.lat)
        for field in ("region", "ashrae_zone"):
            if getattr(building, field) is None:
                key = (field, building.country or "no country")
                missing[key] = missing.get(key, 0) + 1
        if (building.region, building.ashrae_zone) != before:
            changed += 1
            session.add(building)
    if changed:
        await CatalogVersionService(session).bump()
    await session.commit()
    for (field, country), count in sorted(missing.items()):
        print(f"{country}: {count} buildings without {field.replace('_', ' ')}")
    return changed


if __name__ == "__main__":
    main()

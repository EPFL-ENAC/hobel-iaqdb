env_path=../.env

install:
	uv sync

run:
	uv run dotenv -f "$(env_path)" run uvicorn api.main:app

lint:
	uv run pre-commit run --all-files

# Tests run against a throwaway TimescaleDB on port 5433 (`make test-db`)
test_db_port := 5433
test_db_name := iaqdb-timescale-test

test-db:
	docker rm -f $(test_db_name) >/dev/null 2>&1 || true
	docker run -d --name $(test_db_name) -p $(test_db_port):5432 \
		-e POSTGRES_USER=$$(grep '^DB_USER=' $(env_path) | cut -d= -f2-) \
		-e POSTGRES_PASSWORD=$$(grep '^DB_PASSWORD=' $(env_path) | cut -d= -f2-) \
		-e POSTGRES_DB=$$(grep '^DB_NAME=' $(env_path) | cut -d= -f2-) \
		timescale/timescaledb:latest-pg18

test:
	DB_PORT=$(test_db_port) uv run dotenv -f "$(env_path)" run --no-override pytest $(args)

db-upgrade:
	uv run dotenv -f "$(env_path)" run alembic upgrade head

db-downgrade:
	uv run dotenv -f "$(env_path)" run alembic downgrade -1

db-revision:
	uv run dotenv -f "$(env_path)" run alembic revision --autogenerate -m "$(name)"

# `make import-benchmarks` replaces the reference values of the database that env_path names with
# data/benchmarks.csv at the repository root (`csv=...` reads another file); `make import-benchmarks-check`
# validates only; add ALLOW_PROD=1 to write when S3_PATH_PREFIX is production
csv ?= ../data/benchmarks.csv

import-benchmarks:
	uv run dotenv -f "$(env_path)" run python -m api.scripts.import_benchmarks $(if $(ALLOW_PROD),--allow-prod) "$(csv)"

import-benchmarks-check:
	uv run dotenv -f "$(env_path)" run python -m api.scripts.import_benchmarks --check "$(csv)"

# `make fill-time-steps` fills dataset_parameter.time_step for the data loaded before migration 5c1e7a9b3f20,
# one dataset per transaction (run it again to continue); add ALLOW_PROD=1 when S3_PATH_PREFIX is production
fill-time-steps:
	uv run dotenv -f "$(env_path)" run python -m api.scripts.fill_time_steps $(if $(ALLOW_PROD),--allow-prod)

# `make fill-locations` fills building.region and building.ashrae_zone for the buildings loaded before
# migrations 5e8a1c3d9f27 and a3c9e5b71d42, from their coordinates (docs/235-region-level.md,
# docs/235-ashrae-climate-zones.md); add ALLOW_PROD=1 when S3_PATH_PREFIX is production
fill-locations:
	uv run dotenv -f "$(env_path)" run python -m api.scripts.fill_locations $(if $(ALLOW_PROD),--allow-prod)

# `make explore-bench` times the requests of the default Explore page against a running backend
# (docs/199-explore-load-performance.md); args="--cold" misses every cache, args="--mode seq" runs them one by one
explore-bench:
	uv run python -m api.scripts.explore_bench $(args)

# `make data-upload` uploads all of UPLOAD_DATA, `make data-upload <identifier>...` only those studies,
# `make data-upload 27 87` positions 27 to 87 (as printed in [n/total]), `make data-upload 27` 27 to the end;
# add ALLOW_PROD=1 to upload when S3_PATH_PREFIX is production
upload_studies := $(filter-out data-upload data-upload-check,$(MAKECMDGOALS))

data-upload:
	uv run dotenv -f "$(env_path)" run python -m api.scripts.data_upload $(if $(ALLOW_PROD),--allow-prod) $(upload_studies)

data-upload-check:
	uv run dotenv -f "$(env_path)" run python -m api.scripts.data_upload --check $(upload_studies)

ifneq ($(filter data-upload data-upload-check,$(MAKECMDGOALS)),)
$(upload_studies):
	@:
endif

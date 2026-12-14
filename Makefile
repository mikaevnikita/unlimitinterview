# Project commands.

UV  ?= uv
RUN := $(UV) run --frozen

.PHONY: sync build lint format contract types arch audit test test-fast autotests run up down

sync:         ## install the pinned dependencies (Python 3.13 via uv)
	$(UV) sync --frozen

build:        ## build the service image
	docker build -t chargebacks:local .

lint:         ## lint + format check
	$(RUN) ruff check .
	$(RUN) ruff format --check .

format:       ## apply the formatter
	$(RUN) ruff format .

contract:     ## validate api/openapi.yaml
	$(RUN) openapi-spec-validator api/openapi.yaml

types:        ## strict type check
	$(RUN) mypy

arch:         ## layer contracts
	PYTHONPATH=src $(RUN) lint-imports

audit:        ## known vulnerabilities in the locked dependencies
	$(UV) export --frozen --format requirements-txt --no-hashes > .audit-requirements.txt
	$(RUN) pip-audit --strict -r .audit-requirements.txt; status=$$?; rm -f .audit-requirements.txt; exit $$status

test:         ## unit tests; the domain needs 100 % line + branch coverage
	$(RUN) pytest --cov --cov-report=
	$(RUN) coverage report --include='*/chargebacks/domain/*' --fail-under=100

test-fast:    ## unit tests only, stop at the first failure
	$(RUN) pytest -q -x

autotests:    ## build the image, then black-box tests against the service in Docker
	docker build -t chargebacks:local .
	$(RUN) pytest autotests

run:          ## start locally with the task's files on http://127.0.0.1:8000
	PAYMENTS_FILE=$${PAYMENTS_FILE:-PSP_Transactions.xlsx} COMPLAINTS_FILE=$${COMPLAINTS_FILE:-Fraud_Complaints.xlsx} \
	$(RUN) uvicorn chargebacks.main:create_app --factory --app-dir src --host 127.0.0.1 --port 8000

up:           ## start in Docker (http://127.0.0.1:8000)
	docker compose up --build -d --wait

down:
	docker compose down -v --remove-orphans

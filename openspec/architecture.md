# Architecture

## Components

| Name | Path | Profile | What it is |
|---|---|---|---|
| chargebacks | `.` | backend | One Python 3.13 service: reads the payments and complaints spreadsheets at start-up, processes complaints, serves the operations pages (FastAPI + Jinja2). |

## Layout

```
src/chargebacks/
  domain/          business rules: value objects, matching, checks, invariants (stdlib only)
  application/     use cases and ports (Protocols): store, network, clock, spreadsheet source
  infrastructure/  adapters: spreadsheet reader (openpyxl), in-memory store, simulated network, settings, logging
  interface/       FastAPI app: pages, form posts, error mapping, request id; start-up processing in a background thread (ADR 0006)
  main.py          composition root: wires adapters into use cases and builds the app
tests/             unit tests of the domain (pytest)
autotests/         black-box tests against the service in Docker (pytest + httpx, `make autotests`)
api/openapi.yaml   the HTTP contract (pages, form posts) — ADR 0003, ADR 0006
```

## Layers

Dependencies point inwards: `main → interface | infrastructure → application → domain`;
`interface` and `infrastructure` do not import each other. `domain` and `application` import no
framework or I/O library. Checked by import-linter (`make arch`, `.importlinter`).

## Start-up and data

At start the service reads both files and checks every row; any problem stops it with the file,
row and column in the log. Then the HTTP port opens and the complaints are processed in one
background thread, in `received_time_utc` order: each is matched to a payment (by transaction id
and ARN, or by details when both are empty) and either charged back through the network port,
closed as withdrawn, or left waiting with its reasons. Pages show what is processed so far.
Payments live in a read-only `PaymentCatalog`; complaint cases and chargebacks in the
`CaseStore`. Nothing survives a restart (ADR 0002). No health endpoints (ADR 0006); the log line
`startup_done` marks the end of processing.

## Conventions

- Money is `decimal.Decimal` with two places inside `Money(amount, currency)`; never `float`.
- Times are timezone-aware UTC `datetime`s.
- Value objects and entities are frozen dataclasses; a decision returns a new object.
- State lives in one in-memory store behind the `CaseStore` port; one lock makes each decision
  atomic (ADR 0002).
- Logs: stdlib `logging`, one key=value line per event; never personal data.
- Configuration: environment variables only (`PAYMENTS_FILE`, `COMPLAINTS_FILE`,
  `NETWORK_REFUSAL_PERCENT`, `NETWORK_SEED`).
- Tests carry their scenario ID: `@pytest.mark.scenario("<capability>/<requirement>/<scenario>")`.

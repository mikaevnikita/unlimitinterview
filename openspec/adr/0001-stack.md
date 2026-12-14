# Stack: Python 3.13, FastAPI with server-rendered pages, openpyxl, uv

The service is written in Python 3.13 (stdlib `decimal` gives exact money, the shortest path to a
working demo), served by FastAPI on uvicorn with Jinja2 pages for the operations team, and reads
the input spreadsheets with openpyxl. Dependencies are pinned with uv (`uv.lock`); the service
runs in Docker on `python:3.13-slim`. Quality tools: ruff, mypy --strict, import-linter,
pip-audit, pytest with pytest-cov and httpx, openapi-spec-validator. Configuration comes from
environment variables, logs from stdlib `logging` as key=value lines. No database, metrics,
tracing or feature-flag tool.

## Considered Options

- TypeScript / Node 22 and Go 1.23: no decimal type in the standard library, more code for
  spreadsheets and HTML.
- Flask or bare Starlette: form validation and typing by hand.
- pandas or python-calamine for spreadsheets: heavier or less common; pandas guesses types,
  which fights the strict row validation the specs require.

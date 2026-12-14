# Autotests (black box)

Pytest + httpx against the service running in Docker. Nothing from `src/` is imported: the
service is reached only through HTTP and its container log (`docker logs`, key=value lines of
`design.md` -> Observability).

## Run

```
make build                              # docker build -t chargebacks:local .
uv run --frozen pytest autotests        # what `make autotests` runs after the build
```

Needs Docker and the image `chargebacks:local` (override with `SERVICE_IMAGE`). The harness
(`conftest.py`, `harness.py`) writes the spreadsheets a test needs with openpyxl, starts a
container per test (or per module for the task's files) with `docker run`, the files mounted
read-only, the environment set and a free port published on `127.0.0.1`, waits until `GET /` answers 200 and then (unless a test needs the window) for the
`startup_done` log line,
and always removes the container (also a final sweep of containers labelled
`autotests=chargebacks`).

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `SERVICE_IMAGE` | `chargebacks:local` | image to test |
| `AUTOTEST_READY_TIMEOUT` | `30` | seconds to wait until `GET /` answers 200 |
| `AUTOTEST_DONE_TIMEOUT` | `60` | seconds to wait for the `startup_done` log line |

`BASE_URL` is not read: every test starts its own container and gets its own URL. There is no
database (`AUTOTEST_DB_URL` not used).

## Markers

`@pytest.mark.scenario("<capability>/<requirement>/<scenario>")` names the scenario in
`openspec/specs/` that the test proves.

## Files

- `test_start_up_processing.py`, `test_file_loading.py`, `test_manual_review.py`,
  `test_overview_and_logs.py` — the scenarios of `openspec/specs/`.
- `test_http_hardening.py` — request ids, input and cross-site refusal, required settings,
  contract conformance.

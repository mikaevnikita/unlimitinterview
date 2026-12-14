# Chargeback automation

A small service for the operations team. At start-up it reads two spreadsheets — payments
(`PSP_Transactions.xlsx`) and fraud complaints (`Fraud_Complaints.xlsx`) — matches every
complaint to its payment and initiates a chargeback automatically when the case is clean. The
card network is simulated. Everything else waits for a person on the operations pages, with the
reasons why; the operator initiates a chargeback (amount editable, never above what remains on
the payment) or cancels the complaint with a comment.

- **Waiting** tab (`/`) — complaints that need a person, oldest first, with their reasons.
- **Processed** tab (`/processed`) — automatic and manual chargebacks, withdrawn complaints,
  cancelled ones and skipped duplicate rows, most recent first.
- **Complaint page** (`/complaints/<id>`) — the complaint, its payment or candidate payments,
  the remaining amount, and the two actions.

Pages open as soon as the files are loaded and checked; complaints appear as they are processed.
A file with any invalid row stops the service with the file, row and column in the log. State is
kept in memory: a restart processes the files again from a clean slate, so new files are picked
up by restarting with them.

## Run

Requires Docker, or [uv](https://docs.astral.sh/uv/) for a local run (it installs Python 3.13).

```sh
make up        # Docker Compose on http://127.0.0.1:8000 with the task's files
make down

make sync && make run   # the same without Docker
```

Settings (environment variables):

| Variable | Default | Meaning |
|---|---|---|
| `PAYMENTS_FILE`, `COMPLAINTS_FILE` | the task's files (`make run`, `make up`) | the spreadsheets to load; required |
| `NETWORK_REFUSAL_PERCENT` | `10` | share of chargebacks the simulated network refuses (0–100) |
| `NETWORK_SEED` | `20261214` | seed of the simulation; the same seed gives the same refusals |

With `NETWORK_REFUSAL_PERCENT=0` the task's files give 82 automatic chargebacks, 16 complaints
waiting, 1 withdrawn and 1 duplicate row skipped (log line `startup_done`).

## Check

```sh
make lint types arch test   # ruff, mypy --strict, import-linter, domain unit tests (100 % coverage)
make autotests              # builds the image, black-box tests against the container
```

Design notes: `openspec/architecture.md`, `openspec/security-model.md`, decisions in
`openspec/adr/`, behaviour in `openspec/specs/`, the HTTP contract in `api/openapi.yaml`.

# Security model

## Assets

- Chargeback decisions and amounts (money moves once a real network replaces the simulation).
- Cardholder personal data from the payments file (name, email, phone).

## Trust boundaries

- The two input spreadsheets, provided by operations staff at start-up.
- Every HTTP request to the service (bound to 127.0.0.1).
- The operator's browser, which may also visit hostile sites (cross-site requests to localhost).

## Invariants

- **INV-1** Chargebacks this service initiates on a payment never sum above its remaining amount
  (`amount − refunded − charged_back`).
- **INV-2** A complaint changes outcome only while waiting for review, and at most once.
- **INV-3** A chargeback is recorded only after the network accepted it.
- **INV-4** A chargeback is in the payment's currency, above 0, with two decimals.
- **INV-5** An automatic chargeback is initiated only for a complaint that passes every check.
- **INV-6** No cardholder name, email, phone or cancel comment reaches a log line.

## Mitigations

- Cross-site form posts refused (`Sec-Fetch-Site` / `Origin`), service bound to 127.0.0.1.
- Jinja2 autoescape on every page; no raw HTML from data.
- Decisions run under one store lock (INV-1, INV-2).
- Strict validation of every input row (start refused) and of every form field.
- Request bodies above 16 KiB refused.
- Operator decisions may run while start-up processing still runs; both go through the same
  store lock, and complaints sharing a payment are found before any is decided (INV-5).

## Accepted risks

- No sign-in: anyone with local access to the machine can decide complaints (to close before
  production).
- No health endpoints (ADR 0006): nothing outside can tell a hung process from a busy one.

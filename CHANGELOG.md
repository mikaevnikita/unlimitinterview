# Changelog

## Unreleased

### Added
- Chargeback automation: loads payments and fraud complaints from spreadsheets at start-up,
  matches complaints to payments and initiates chargebacks automatically through a simulated
  card network.
- Operations pages: waiting and processed tabs, a complaint page to initiate a chargeback
  (editable amount, never above the remaining amount) or cancel with a comment; the first
  decision wins.
- Strict validation of the input files: any invalid row stops the start with file, row and column.
- Key=value logs of outcomes and decisions, without personal data.

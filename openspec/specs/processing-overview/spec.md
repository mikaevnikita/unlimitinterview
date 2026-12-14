# processing-overview Specification

## Purpose

Show the operations team what is still waiting for a person and what has already been
processed, and give the people who run the service a log of every outcome and decision without
personal data.

## Requirements

### Requirement: Waiting tab
The system SHALL show a "Waiting" tab listing every complaint waiting for review, oldest
`received_time_utc` first, each with its complaint ID, received time, merchant, disputed amount
and currency, and its reasons. Each entry SHALL open the complaint's screen. When nothing is
waiting the tab SHALL say so.

#### Scenario: Waiting complaints after start
- **WHEN** the service has processed the task's files with refusal share 0 %
- **THEN** the waiting tab lists the 16 waiting complaints, oldest first, each with its reasons

#### Scenario: Decided complaint leaves the waiting tab
- **WHEN** the operator cancels FC-00032
- **THEN** FC-00032 is no longer on the waiting tab and appears on the processed tab

#### Scenario: Nothing waiting
- **WHEN** every waiting complaint has been decided
- **THEN** the waiting tab says that no complaints are waiting

### Requirement: Processed tab
The system SHALL show a "Processed" tab listing every complaint that is no longer waiting, the
most recently processed first, each with its complaint ID, outcome ("chargeback initiated
automatically", "chargeback initiated manually", "cancelled", "closed: withdrawn", "duplicate
row skipped"), the payment and the chargeback amount, currency and network reference when there
is a chargeback, the comment when cancelled, and the time of the outcome in UTC.

#### Scenario: Processed complaints after start
- **WHEN** the service has processed the task's files with refusal share 0 %
- **THEN** the processed tab lists 82 automatic chargebacks, FC-00037 as "closed: withdrawn" and one "duplicate row skipped" for FC-00002

#### Scenario: Manual decision appears first
- **WHEN** the operator initiates the chargeback of FC-00025
- **THEN** FC-00025 is the first entry of the processed tab with "chargeback initiated manually", its amount, currency and reference

### Requirement: Log outcomes and decisions
The system SHALL log one line when the files are loaded (payments and complaint rows loaded),
one when start-up processing ends (complaints per outcome and waiting), one per complaint
outcome (complaint ID, outcome, reasons, payment ID, chargeback amount and currency), one per
operator decision and one per network refusal. A refused start SHALL log the problems it
reports.

#### Scenario: Start-up summary
- **WHEN** the service starts with the task's files and refusal share 0 %
- **THEN** the log has a line with 500 payments and 100 complaint rows loaded
- **AND** a line with 82 automatic chargebacks, 16 waiting, 1 withdrawn and 1 duplicate row

#### Scenario: Decision logged
- **WHEN** the operator cancels FC-00032 with a comment
- **THEN** the log has a line with FC-00032 and the outcome "cancelled"

#### Scenario: Refused start logged
- **WHEN** the service refuses to start because a column is missing
- **THEN** the log has a line naming the file and the column

### Requirement: No personal data in logs
Log lines MUST NOT contain a cardholder name, email or phone, or the text of a cancel comment.

#### Scenario: No personal data in logs
- **WHEN** the service starts with the task's files and the operator initiates and cancels complaints with comments
- **THEN** no log line contains any cardholder name, email or phone from the payments file, or any comment text

# file-loading Specification

## Purpose

Read the payment-provider export and the bank fraud-complaint file when the service starts,
check that every row is usable, and refuse to start with a clear message when it is not, so
that complaints are never processed against incomplete or broken data.

## Requirements

### Requirement: Load files at start-up
The system SHALL read the payments file and the complaints file, whose locations are given when
the service is started, before it processes any complaint. The system MUST NOT offer any other
way to add payments or complaints while it runs. Each start SHALL begin from a clean state: no
complaint, decision or chargeback of an earlier start is kept.

#### Scenario: Example files from the task
- **WHEN** the service starts with `PSP_Transactions.xlsx` and `Fraud_Complaints.xlsx` from the task
- **THEN** 500 payments and 100 complaint rows are loaded
- **AND** the service finishes processing and opens the screen

#### Scenario: Restart with new files
- **WHEN** the service is stopped and started again with a different complaints file
- **THEN** only the complaints of the new file are shown, each processed as if for the first time

### Requirement: Reject unusable files
The system MUST NOT start when a file is missing, cannot be read as a spreadsheet, or lacks one
of its required columns. It SHALL stop with a message that names the file and the problem.
Extra columns are ignored. Spaces around every value are removed when it is read; fully empty
rows are skipped; a file with no data rows is valid.

#### Scenario: Missing file
- **WHEN** the complaints file does not exist at the given location
- **THEN** the service does not start
- **AND** the message names the complaints file and says it was not found

#### Scenario: Not a spreadsheet
- **WHEN** the payments file is a text file renamed to a spreadsheet name
- **THEN** the service does not start
- **AND** the message names the payments file and says it cannot be read

#### Scenario: Empty rows at the end
- **WHEN** the complaints file has three fully empty rows after the last complaint
- **THEN** the service starts and those rows are ignored

#### Scenario: No complaints
- **WHEN** the complaints file has only the header row
- **THEN** the service starts with both tabs empty

#### Scenario: Spaces around values
- **WHEN** a complaint has `merchant_name` " Pixel Grove " and its payment has "Pixel Grove"
- **THEN** the merchant names are equal

#### Scenario: Extra column ignored
- **WHEN** the complaints file has an additional column `comment`
- **THEN** the service starts and ignores that column

### Requirement: Required payment columns
The payments file MUST have the columns `transaction_id`, `merchant_order_id`,
`acquirer_reference`, `transaction_time_utc`, `merchant_name`, `card_token`, `card_scheme`,
`cardholder_name`, `cardholder_email`, `cardholder_phone`, `amount`, `currency`, `status`,
`refunded_amount` and `charged_back_amount`.

#### Scenario: Missing payment column
- **WHEN** the payments file has no `status` column
- **THEN** the service does not start
- **AND** the message names the payments file and the column `status`

### Requirement: Required complaint columns
The complaints file MUST have the columns `complaint_id`, `received_time_utc`,
`transaction_id`, `acquirer_reference`, `purchase_date_utc`, `merchant_name`, `card_token`,
`disputed_amount`, `currency`, `reason` and `notes`.

#### Scenario: Missing complaint column
- **WHEN** the complaints file has no `disputed_amount` column
- **THEN** the service does not start
- **AND** the message names the complaints file and the column `disputed_amount`

### Requirement: Reject invalid rows
The system MUST NOT start when any row of either file is invalid. It SHALL stop with a message
that names the file, the row number and the column of every invalid value found in both files.

#### Scenario: All errors reported at once
- **WHEN** the payments file has an invalid `amount` in row 3 and the complaints file an empty `card_token` in row 9
- **THEN** the service does not start
- **AND** the message lists both problems with their file, row and column

### Requirement: Valid payment row
A payment row SHALL be valid only when every column has a value; `transaction_id` and
`acquirer_reference` are unique in the file; `transaction_time_utc` is a date and time;
`amount` is above 0 and `refunded_amount`, `charged_back_amount` are 0 or more, all with at
most two decimals; refunded plus charged back is not above `amount`; `currency` is three
capital letters; `status` is `SETTLED`, `PENDING`, `REFUNDED` or `DECLINED`.

#### Scenario: Amount is not a number
- **WHEN** row 7 of the payments file has `amount` = `abc`
- **THEN** the service does not start
- **AND** the message names the payments file, row 7 and the column `amount`

#### Scenario: Three decimal places
- **WHEN** a payment row has `amount` = `10.005`
- **THEN** the service does not start
- **AND** the message names that row and the column `amount`

#### Scenario: Unknown payment status
- **WHEN** a payment row has `status` = `CAPTURED`
- **THEN** the service does not start
- **AND** the message names that row and the column `status`

#### Scenario: Refunds exceed the amount
- **WHEN** a payment row has `amount` = `100.00`, `refunded_amount` = `60.00` and `charged_back_amount` = `50.00`
- **THEN** the service does not start
- **AND** the message names that row

#### Scenario: Duplicate transaction ID
- **WHEN** two payment rows have the same `transaction_id`
- **THEN** the service does not start
- **AND** the message names both rows and the column `transaction_id`

#### Scenario: Empty cardholder email
- **WHEN** a payment row has an empty `cardholder_email`
- **THEN** the service does not start
- **AND** the message names that row and the column `cardholder_email`

### Requirement: Valid complaint row
A complaint row SHALL be valid only when `complaint_id`, `received_time_utc`,
`purchase_date_utc`, `merchant_name`, `card_token`, `disputed_amount`, `currency` and `reason`
have a value (`transaction_id`, `acquirer_reference`, `notes` may be empty); times are dates and
times, the purchase date a date; `disputed_amount` is above 0 with at most two decimals;
`currency` is three capital letters; rows sharing a `complaint_id` are identical.

#### Scenario: Empty complaint ID
- **WHEN** row 12 of the complaints file has an empty `complaint_id`
- **THEN** the service does not start
- **AND** the message names the complaints file, row 12 and the column `complaint_id`

#### Scenario: Zero disputed amount
- **WHEN** a complaint row has `disputed_amount` = `0`
- **THEN** the service does not start
- **AND** the message names that row and the column `disputed_amount`

#### Scenario: Empty identifiers allowed
- **WHEN** a complaint row has empty `transaction_id`, `acquirer_reference` and `notes`
- **THEN** the row is valid and the service starts

#### Scenario: Same complaint ID with different content
- **WHEN** two complaint rows have the same `complaint_id` but different `disputed_amount`
- **THEN** the service does not start
- **AND** the message names both rows and the column `complaint_id`

### Requirement: Skip identical duplicate complaint rows
The system SHALL treat a complaint row that is identical in every column to an earlier row with
the same `complaint_id` as a duplicate: it is not processed again and is shown as a skipped
duplicate on the processed tab.

#### Scenario: Duplicate row in the task data
- **WHEN** the complaints file has complaint `FC-00002` twice in identical rows
- **THEN** `FC-00002` is processed once
- **AND** the processed tab shows one extra entry for `FC-00002` with the outcome "duplicate row skipped"

### Requirement: Start-up time
The system SHALL load, validate and process files of up to 10 000 payments and 1 000 complaints
and open the screen within 5 seconds of start.

#### Scenario: Large files
- **WHEN** the service starts with 10 000 valid payments and 1 000 valid complaints
- **THEN** the screen is available within 5 seconds of start

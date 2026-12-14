# complaint-processing Specification

## Purpose

Match every fraud complaint to the payment it is about and decide, without a person, whether a
chargeback can be initiated, the complaint can be closed, or it must wait for the operations
team with the reasons why.

## Requirements

### Requirement: Process complaints once at start-up
The system SHALL process every loaded complaint exactly once, in the order of `received_time_utc`
(ties in file order), after both files are loaded. The screen SHALL open as soon as both files
are loaded and checked, while the processing continues: it shows the complaints processed so far,
and a complaint already waiting for review can be decided at once. Each complaint SHALL end in one
of: chargeback initiated automatically, closed as withdrawn, or waiting for review with at least
one reason.

#### Scenario: Example from the task data
- **WHEN** the service starts with the task's two files and the network refusal share set to 0 %
- **THEN** 82 complaints get an automatic chargeback
- **AND** 16 complaints wait for review: FC-00001, FC-00021, FC-00022, FC-00023, FC-00024, FC-00025, FC-00026, FC-00027, FC-00028, FC-00029, FC-00031, FC-00032, FC-00033, FC-00036, FC-00038, FC-00040
- **AND** FC-00037 is closed as withdrawn
- **AND** one duplicate row of FC-00002 is skipped

#### Scenario: Screen available during processing
- **WHEN** the screen is requested after both files are loaded but before processing of all complaints has finished
- **THEN** the screen is shown with the complaints processed so far
- **AND** a complaint already listed as waiting can be initiated or cancelled

### Requirement: Match by identifiers
When a complaint has a `transaction_id`, an ARN, or both, the system SHALL look up each given
identifier. All found ones pointing to one payment: that is the matched payment. A given one not
found is a reason to wait ("transaction ID not found", "ARN not found"). Two different payments:
no matched payment, both are candidates, reason "transaction ID and ARN point to different
payments". None found: reason "payment not found", no candidates.

#### Scenario: Match by transaction ID and ARN
- **WHEN** complaint FC-00100 has `transaction_id` TXN-000053 and ARN ARN-800000053, both of payment TXN-000053
- **THEN** the matched payment is TXN-000053

#### Scenario: Match by ARN only
- **WHEN** complaint FC-00034 has no `transaction_id` and ARN ARN-800000037
- **THEN** the matched payment is TXN-000037

#### Scenario: Match by transaction ID only
- **WHEN** complaint FC-00035 has `transaction_id` TXN-000038 and no ARN
- **THEN** the matched payment is TXN-000038

#### Scenario: Identifiers point to different payments
- **WHEN** complaint FC-00033 has `transaction_id` TXN-000036 and ARN ARN-800000035 of payment TXN-000035
- **THEN** there is no matched payment
- **AND** FC-00033 waits for review with the reason "transaction ID and ARN point to different payments" and candidates TXN-000036 and TXN-000035

#### Scenario: Payment not found
- **WHEN** complaint FC-00032 has `transaction_id` TXN-999999, which no payment has, and no ARN
- **THEN** FC-00032 waits for review with the reasons "transaction ID not found" and "payment not found" and no candidates

#### Scenario: ARN not found but transaction ID found
- **WHEN** a complaint has `transaction_id` TXN-000010, which exists, and an ARN that no payment has
- **THEN** the matched payment is TXN-000010
- **AND** the complaint waits for review with the reason "ARN not found"

### Requirement: Match by details
When a complaint has neither `transaction_id` nor ARN, the system SHALL look for payments with
its `card_token`, `merchant_name` and `currency`, an `amount` equal to its `disputed_amount` and
a transaction date (UTC) equal to its `purchase_date_utc`. Exactly one: the matched payment.
Several: all are candidates, reason "several candidate payments". None: reason "payment not
found", no candidates.

#### Scenario: Match by details, one payment
- **WHEN** complaint FC-00030 has no identifiers and exactly one payment (TXN-000030) has its card, merchant, currency, amount and purchase date
- **THEN** the matched payment is TXN-000030

#### Scenario: Match by details, several payments
- **WHEN** complaint FC-00031 has no identifiers and three payments (TXN-000031, TXN-000032, TXN-000033) have its card, merchant, currency, amount and purchase date
- **THEN** there is no matched payment
- **AND** FC-00031 waits for review with the reason "several candidate payments" and those three payments as candidates

#### Scenario: Match by details, none
- **WHEN** a complaint has no identifiers and no payment has its card, merchant, currency, amount and purchase date
- **THEN** the complaint waits for review with the reason "payment not found" and no candidates

### Requirement: Initiate chargeback automatically
The system SHALL initiate a chargeback for the full `disputed_amount` in the payment's currency
without a person only when the complaint has a matched payment, no identifier problem, and
passes every check of the requirements "Check complaint reason", "Check complaint details",
"Check payment state" and "One complaint per payment". Otherwise the complaint SHALL wait for
review with every failed check as a reason.

#### Scenario: Clean complaint
- **WHEN** complaint FC-00100 matches settled payment TXN-000053 (USD 420.68, no refunds, no chargebacks) and every detail agrees
- **THEN** a chargeback of 420.68 USD on TXN-000053 is initiated automatically
- **AND** FC-00100 shows as processed with the outcome "chargeback initiated automatically" and the network reference

#### Scenario: All failed conditions are listed
- **WHEN** complaints FC-00027 and FC-00040 both match payment TXN-000027 of 402.53 and each disputes 201.26
- **THEN** each waits for review with the reasons "amount differs" and "several complaints for one payment"

### Requirement: Check complaint reason
An automatic chargeback SHALL require the complaint's `reason` to be `UNRECOGNIZED_TRANSACTION`;
any other reason except `WITHDRAWN` gives the reason "reason needs review".

#### Scenario: Reason fraud suspected
- **WHEN** complaint FC-00036 has reason `FRAUD_SUSPECTED`
- **THEN** FC-00036 waits for review with the reason "reason needs review"

### Requirement: Check complaint details
An automatic chargeback SHALL require the complaint's `card_token`, `merchant_name` and
`currency` to equal the matched payment's, its `disputed_amount` to equal the payment's
`amount`, and its `purchase_date_utc` to equal the payment's transaction date in UTC. Failures
give "card differs", "merchant differs", "currency differs", "amount differs", "date differs".

#### Scenario: Partial amount disputed
- **WHEN** complaint FC-00028 disputes 465.19 and its payment TXN-000028 is 445.19
- **THEN** FC-00028 waits for review with the reason "amount differs"

#### Scenario: Currency differs
- **WHEN** complaint FC-00029 is in EUR and its payment TXN-000029 is in GBP
- **THEN** FC-00029 waits for review with the reason "currency differs"

#### Scenario: Card differs
- **WHEN** a complaint matched by transaction ID has a `card_token` different from its payment's
- **THEN** the complaint waits for review with the reason "card differs"

#### Scenario: Merchant differs
- **WHEN** a complaint matched by transaction ID has a `merchant_name` different from its payment's
- **THEN** the complaint waits for review with the reason "merchant differs"

#### Scenario: Purchase date differs
- **WHEN** a complaint matched by transaction ID has a purchase date one day after its payment's transaction date
- **THEN** the complaint waits for review with the reason "date differs"

### Requirement: Check payment state
An automatic chargeback SHALL require the matched payment's `status` to be `SETTLED`, its
`refunded_amount` to be 0 and its `charged_back_amount` to be 0. Failures give "payment is
pending", "payment was declined", "payment was refunded" (status REFUNDED), "payment partly
refunded" (refunded above 0 with another status), "payment already charged back".

#### Scenario: Declined payment
- **WHEN** complaint FC-00021 matches payment TXN-000021 with status DECLINED
- **THEN** FC-00021 waits for review with the reason "payment was declined"

#### Scenario: Pending payment
- **WHEN** complaint FC-00022 matches payment TXN-000022 with status PENDING
- **THEN** FC-00022 waits for review with the reason "payment is pending"

#### Scenario: Refunded payment
- **WHEN** complaint FC-00023 matches payment TXN-000023 with status REFUNDED and 250.04 refunded
- **THEN** FC-00023 waits for review with the reason "payment was refunded"

#### Scenario: Partly refunded payment
- **WHEN** complaint FC-00025 matches settled payment TXN-000025 of 376.82 with 188.41 refunded
- **THEN** FC-00025 waits for review with the reason "payment partly refunded"

#### Scenario: Already charged back
- **WHEN** complaint FC-00024 matches payment TXN-000024 with `charged_back_amount` 17.76, and FC-00026 matches TXN-000026 with 43.70
- **THEN** both wait for review with the reason "payment already charged back"

### Requirement: One complaint per payment
An automatic chargeback SHALL require that no other complaint that is not withdrawn has the
same matched payment; otherwise each of those complaints gets the reason "several complaints
for one payment".

#### Scenario: Several complaints for one payment
- **WHEN** complaints FC-00038 and FC-00001 both match payment TXN-000001
- **THEN** neither gets an automatic chargeback
- **AND** both wait for review with the reason "several complaints for one payment"

### Requirement: Close withdrawn complaints
The system SHALL close a complaint whose `reason` is `WITHDRAWN` without a chargeback and
without a person, with the outcome "closed: withdrawn". A withdrawn complaint SHALL NOT count as
another complaint for the same payment.

#### Scenario: Withdrawn complaint
- **WHEN** complaint FC-00037 has reason `WITHDRAWN`
- **THEN** no chargeback is initiated
- **AND** FC-00037 shows as processed with the outcome "closed: withdrawn"

#### Scenario: Withdrawn complaint does not block another
- **WHEN** a withdrawn complaint and a clean complaint match the same settled payment
- **THEN** the clean complaint gets an automatic chargeback

### Requirement: Simulated card network
The system SHALL initiate every chargeback through a simulated card network. The network SHALL
accept a chargeback and return a unique chargeback reference, or refuse it. The share of
refused chargebacks SHALL be 10 % by default; the share (0–100 %) and the random seed can be set
at start, the seed has a fixed default, and the same seed with the same files and decisions gives
the same refusals.

#### Scenario: Refused automatic chargeback
- **WHEN** the network refuses the automatic chargeback of a clean complaint
- **THEN** the complaint waits for review with the reason "network refused the chargeback"
- **AND** no chargeback is recorded for its payment

#### Scenario: Refusal share 0
- **WHEN** the refusal share is set to 0 %
- **THEN** every chargeback is accepted

#### Scenario: Refusal share 100
- **WHEN** the refusal share is set to 100 %
- **THEN** every chargeback is refused

#### Scenario: Same seed, same result
- **WHEN** the service is started twice with the same files, the same refusal share and the same seed
- **THEN** the same complaints end in the same outcomes both times

#### Scenario: Default seed repeats
- **WHEN** the service is started twice with the same files and no seed or share given
- **THEN** the same complaints are refused both times

#### Scenario: Default share
- **WHEN** the service is started without a refusal share
- **THEN** the refusal share is 10 %

#### Scenario: Invalid share
- **WHEN** the service is started with a refusal share of 150 %
- **THEN** the service does not start and the message names the refusal share setting

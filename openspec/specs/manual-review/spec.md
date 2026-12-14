# manual-review Specification

## Purpose

Give the operations team one screen per waiting complaint where they see the complaint, the
candidate payments and why the system did not act, and then either initiate the chargeback or
cancel the complaint with a comment.

## Requirements

### Requirement: Show a waiting complaint
The system SHALL show, for a complaint waiting for review: every field of the complaint as
loaded; every reason it is waiting; and every candidate payment with all its fields from the
payments file (including the cardholder name, email and phone) and its remaining amount. Times
are shown in UTC.

#### Scenario: Complaint with one candidate
- **WHEN** the operator opens waiting complaint FC-00025
- **THEN** the screen shows the complaint's fields, the reason "payment partly refunded" and payment TXN-000025 with cardholder William Davies, amount 376.82 GBP, refunded 188.41 and remaining amount 188.41 GBP

#### Scenario: Complaint with several candidates
- **WHEN** the operator opens waiting complaint FC-00031
- **THEN** the screen shows payments TXN-000031, TXN-000032 and TXN-000033 as candidates, each with its fields and remaining amount

#### Scenario: Complaint without candidates
- **WHEN** the operator opens waiting complaint FC-00032
- **THEN** the screen shows the reasons "transaction ID not found" and "payment not found", no candidates, and only the cancel action

#### Scenario: Complaint that is not waiting
- **WHEN** the operator opens complaint FC-00100, which was charged back automatically
- **THEN** the screen shows its outcome and chargeback reference and offers no action

#### Scenario: Unknown complaint
- **WHEN** the operator opens a complaint ID that was not loaded
- **THEN** the screen says the complaint was not found

### Requirement: Remaining amount
The remaining amount of a payment SHALL be its `amount` minus `refunded_amount`, minus
`charged_back_amount`, minus every chargeback this service has initiated on it since start.

#### Scenario: Remaining after refund
- **WHEN** payment TXN-000025 has amount 376.82, refunded 188.41 and no chargebacks
- **THEN** its remaining amount is 188.41

#### Scenario: Remaining after a chargeback of this service
- **WHEN** a chargeback of 100.00 is initiated on TXN-000027 of 402.53
- **THEN** its remaining amount becomes 302.53

### Requirement: Initiate chargeback manually
The system SHALL let the operator initiate a chargeback for a waiting complaint on one of its
candidate payments, preselected when there is only one. The amount SHALL default to the smaller
of the complaint's `disputed_amount` and the payment's remaining amount (empty when their
currencies differ), and the operator MAY change it. The chargeback is in the payment's currency. When the network accepts, the outcome
is "chargeback initiated manually" with the amount and the network reference.

#### Scenario: Default amount is the disputed amount
- **WHEN** the operator opens FC-00028 (disputed 465.19, payment TXN-000028 of 445.19 with nothing refunded or charged back)
- **THEN** the proposed amount is 445.19 USD

#### Scenario: Default amount is capped by the remaining amount
- **WHEN** the operator opens FC-00025 (disputed 376.82, remaining 188.41)
- **THEN** the proposed amount is 188.41 GBP

#### Scenario: No default amount when currencies differ
- **WHEN** the operator opens FC-00029 (disputed 152.25 EUR, payment TXN-000029 of 152.25 GBP)
- **THEN** the amount field is empty and the operator must enter an amount in GBP

#### Scenario: Initiate with the proposed amount
- **WHEN** the operator initiates the chargeback of FC-00025 on TXN-000025 for 188.41 and the network accepts
- **THEN** FC-00025 moves to the processed tab with the outcome "chargeback initiated manually", amount 188.41 GBP and the network reference
- **AND** the remaining amount of TXN-000025 becomes 0.00

#### Scenario: Initiate a smaller amount
- **WHEN** the operator changes the amount of FC-00027 to 100.00 and initiates it on TXN-000027
- **THEN** a chargeback of 100.00 EUR on TXN-000027 is recorded

#### Scenario: Choose one of several candidates
- **WHEN** the operator chooses TXN-000035 among the candidates of FC-00033 and initiates for 227.36
- **THEN** the chargeback is recorded on TXN-000035 in GBP

#### Scenario: Pending payment is allowed
- **WHEN** the operator initiates FC-00022 on pending payment TXN-000022 for 74.73 and the network accepts
- **THEN** FC-00022 is processed with the outcome "chargeback initiated manually"

### Requirement: Refuse invalid manual chargeback
The system SHALL refuse a manual chargeback, change nothing and say why, when: no payment is
chosen ("choose a payment"); the payment is not a candidate of the complaint; its status is
`DECLINED` or `REFUNDED`; nothing remains on it; the amount is not a number above 0 with at most
two decimals; or the amount is above the remaining amount. The initiate action SHALL NOT be
offered for a payment where it would always be refused.

#### Scenario: Amount above the remaining amount
- **WHEN** the operator enters 200.00 for FC-00025, whose payment has 188.41 remaining
- **THEN** the chargeback is refused with "amount is greater than the remaining 188.41"
- **AND** nothing changes

#### Scenario: Zero or invalid amount
- **WHEN** the operator enters 0, -5, 10.001 or "abc" as the amount
- **THEN** the chargeback is refused with "amount must be a positive number with at most two decimals"
- **AND** nothing changes

#### Scenario: No candidate chosen
- **WHEN** the operator initiates FC-00031 without choosing one of its three candidates
- **THEN** the chargeback is refused with "choose a payment"
- **AND** nothing changes

#### Scenario: Payment outside the candidates
- **WHEN** a chargeback for FC-00031 is requested on TXN-000053, which is not one of its candidates
- **THEN** the chargeback is refused and nothing changes

#### Scenario: Declined payment is refused
- **WHEN** the operator tries to initiate FC-00021 on declined payment TXN-000021
- **THEN** the initiate action is not offered and a direct request is refused with "payment was declined"
- **AND** nothing changes

#### Scenario: Fully refunded payment is refused
- **WHEN** the operator tries to initiate FC-00023 on refunded payment TXN-000023
- **THEN** the initiate action is not offered and a direct request is refused with "payment was refunded"

#### Scenario: Nothing remaining
- **WHEN** the operator tries to initiate FC-00024 on TXN-000024, already charged back in full (remaining 0.00)
- **THEN** the initiate action is not offered and a direct request is refused with "nothing remains to charge back"

### Requirement: Network refuses manual chargeback
When the network refuses a manual chargeback, the system SHALL record no chargeback, keep the
complaint waiting, show "network refused the chargeback", and let the operator try again.

#### Scenario: Network refuses a manual chargeback
- **WHEN** the operator initiates FC-00028 and the network refuses
- **THEN** FC-00028 stays on the waiting tab with "network refused the chargeback"
- **AND** no chargeback is recorded and the operator can initiate again

### Requirement: Cancel complaint
The system SHALL let the operator cancel a waiting complaint with a comment of 1 to 500
characters (not only spaces). A cancelled complaint is processed with the outcome "cancelled"
and its comment; no chargeback is initiated. Without a valid comment the cancel SHALL be refused
and nothing changes.

#### Scenario: Cancel with a comment
- **WHEN** the operator cancels FC-00032 with the comment "Not our payment, issuer informed"
- **THEN** FC-00032 moves to the processed tab with the outcome "cancelled" and that comment

#### Scenario: Cancel without a comment
- **WHEN** the operator cancels FC-00032 with an empty comment or only spaces
- **THEN** the cancel is refused with "a comment is required"
- **AND** FC-00032 stays waiting

#### Scenario: Comment too long
- **WHEN** the operator cancels with a comment of 501 characters
- **THEN** the cancel is refused with "the comment may be at most 500 characters"

#### Scenario: Comment is shown as text
- **WHEN** the operator cancels with the comment `<script>alert(1)</script>`
- **THEN** the processed tab shows those characters as plain text and nothing runs

### Requirement: First decision wins
The system SHALL accept only the first decision on a complaint. A later decision on a complaint
that is no longer waiting — a second click, a second operator, or a cancel after an initiate —
SHALL be refused with "already decided: <outcome>", and nothing changes. Chargebacks initiated
at the same time on one payment SHALL never together exceed its remaining amount.

#### Scenario: Two operators decide at once
- **WHEN** two operators submit "initiate" and "cancel" for FC-00028 at the same moment
- **THEN** exactly one decision is applied
- **AND** the other operator sees "already decided" with the applied outcome

#### Scenario: Double click
- **WHEN** the operator submits the initiate of FC-00022 twice
- **THEN** exactly one chargeback is recorded

#### Scenario: Two complaints on one payment at once
- **WHEN** FC-00038 and FC-00001 are both initiated at the same moment on TXN-000001 (remaining 424.05) for 424.05 each
- **THEN** exactly one chargeback is recorded
- **AND** the other is refused with "amount is greater than the remaining 0.00" and stays waiting

### Requirement: Page response time
The system SHALL show the waiting tab, the processed tab and a complaint's screen, and answer a
decision, within 1 second with the file sizes of the start-up limit and one user.

#### Scenario: Pages with large files
- **WHEN** 1 000 complaints and 10 000 payments are loaded and the operator opens each page
- **THEN** each page is shown within 1 second

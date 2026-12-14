# Glossary

**Complaint**:
A fraud report from a card-issuing bank about one card payment, one row of the complaints file,
identified by `complaint_id`.
_Avoid_: dispute, case, ticket

**Payment**:
One row of the payment-provider export, identified by `transaction_id` and by its acquirer
reference (ARN).
_Avoid_: transaction (only in column names), order

**Matched payment**:
The single payment a complaint is about, found by its identifiers or, without them, by its
details.
_Avoid_: linked payment

**Candidate payment**:
A payment the operator may choose for a waiting complaint: the matched payment, or each of the
payments found when the match is not unique.

**Remaining amount**:
What can still be charged back on a payment: amount minus refunded, minus charged back in the
file, minus chargebacks this service initiated on it since start.
_Avoid_: balance, available amount

**Chargeback**:
A request to the (simulated) card network to return an amount of a payment to the cardholder;
accepted with a network reference or refused.

**Outcome**:
Where a complaint ended: chargeback initiated automatically, chargeback initiated manually,
cancelled, closed: withdrawn, duplicate row skipped — or still waiting for review.
_Avoid_: status (that word belongs to the payment)

**Waiting for review**:
A complaint the system did not decide; it has at least one reason and is on the waiting tab.
_Avoid_: pending (that is a payment status)

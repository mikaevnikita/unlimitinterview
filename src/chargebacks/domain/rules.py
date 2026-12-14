"""Pure rules: row parsing, matching, automatic checks, remaining amount, operator input."""

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal

from chargebacks.domain.complaint import Complaint
from chargebacks.domain.errors import ChargebackRefusedError, CommentRefusedError
from chargebacks.domain.money import Currency, Money
from chargebacks.domain.outcome import WaitReason
from chargebacks.domain.payment import Cardholder, Payment, PaymentStatus
from chargebacks.domain.problems import Problem

WITHDRAWN = "WITHDRAWN"
"""The complaint reason of a withdrawn complaint."""

UNRECOGNIZED_TRANSACTION = "UNRECOGNIZED_TRANSACTION"
"""The only complaint reason that can be charged back automatically."""

AMOUNT_MESSAGE = "amount must be a positive number with at most two decimals"
MAX_COMMENT_LENGTH = 500

_AMOUNT = re.compile(r"[0-9]+(\.[0-9]{1,2})?")
_MOMENT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]+)?)?")
_UNSET_MOMENT = datetime(1970, 1, 1, tzinfo=UTC)
_UNSET_DAY = date(1970, 1, 1)


@dataclass(frozen=True, slots=True)
class Match:
    """Result of matching a complaint: the payment (if one), the candidates, the reasons."""

    matched: Payment | None
    candidates: tuple[Payment, ...]
    reasons: tuple[WaitReason, ...]


class _Reader:
    """Reads the cells of one row. A refused cell is recorded as a ``Problem`` and gives a
    placeholder value; the caller returns the problems instead of the placeholder-filled object."""

    def __init__(
        self, file: Literal["payments", "complaints"], row_no: int, row: Mapping[str, str]
    ) -> None:
        self._file = file
        self._row_no = row_no
        self._row = row
        self.problems: list[Problem] = []

    def fail(self, column: str, message: str) -> None:
        self.problems.append(Problem(self._file, self._row_no, column, message))

    def optional(self, column: str) -> str | None:
        return self._row.get(column, "").strip() or None

    def text(self, column: str) -> str:
        value = self.optional(column)
        if value is None:
            self.fail(column, "a value is required")
            return ""
        return value

    def amount(self, column: str, *, positive: bool) -> Decimal:
        value = self.text(column)
        if value == "":
            return Decimal(0)
        if _AMOUNT.fullmatch(value) is None or (positive and Decimal(value) == 0):
            above = "above 0 " if positive else ""
            self.fail(column, f"must be a number {above}with at most two decimals")
            return Decimal(0)
        return Decimal(value)

    def currency(self, column: str) -> str:
        value = self.text(column)
        try:
            return str(Currency(value))
        except ValueError:
            if value != "":
                self.fail(column, "must be three capital letters")
            return "XXX"

    def moment(self, column: str) -> datetime:
        value = self.text(column)
        if value == "":
            return _UNSET_MOMENT
        try:
            if _MOMENT.fullmatch(value) is None:
                raise ValueError(column)
            return datetime.fromisoformat(value).replace(tzinfo=UTC)
        except ValueError:
            self.fail(column, "must be a date and time like 2026-10-13 09:30")
            return _UNSET_MOMENT

    def day(self, column: str) -> date:
        value = self.text(column)
        if value == "":
            return _UNSET_DAY
        try:
            return datetime.fromisoformat(value).date()
        except ValueError:
            self.fail(column, "must be a date like 2026-10-13")
            return _UNSET_DAY


def parse_payment_row(row: Mapping[str, str], row_no: int) -> Payment | list[Problem]:
    """Parse one payments row; every refused cell is a ``Problem``."""
    r = _Reader("payments", row_no, row)
    transaction_id = r.text("transaction_id")
    merchant_order_id = r.text("merchant_order_id")
    arn = r.text("acquirer_reference")
    transaction_time = r.moment("transaction_time_utc")
    merchant_name = r.text("merchant_name")
    card_token = r.text("card_token")
    card_scheme = r.text("card_scheme")
    cardholder = Cardholder(
        r.text("cardholder_name"), r.text("cardholder_email"), r.text("cardholder_phone")
    )
    amount = r.amount("amount", positive=True)
    currency = r.currency("currency")
    status_text = r.text("status")
    try:
        status = PaymentStatus(status_text)
    except ValueError:
        if status_text != "":
            r.fail("status", "must be SETTLED, PENDING, REFUNDED or DECLINED")
        status = PaymentStatus.SETTLED
    refunded = r.amount("refunded_amount", positive=False)
    charged_back = r.amount("charged_back_amount", positive=False)
    if not r.problems and refunded + charged_back > amount:
        r.fail("refunded_amount", "refunded plus charged back is above the amount")
    if r.problems:
        return r.problems
    return Payment(
        transaction_id=transaction_id,
        merchant_order_id=merchant_order_id,
        arn=arn,
        transaction_time=transaction_time,
        merchant_name=merchant_name,
        card_token=card_token,
        card_scheme=card_scheme,
        cardholder=cardholder,
        amount=Money(amount, currency),
        status=status,
        refunded=refunded,
        charged_back=charged_back,
    )


def parse_complaint_row(row: Mapping[str, str], row_no: int) -> Complaint | list[Problem]:
    """Parse one complaints row; every refused cell is a ``Problem``."""
    r = _Reader("complaints", row_no, row)
    complaint_id = r.text("complaint_id")
    received_time = r.moment("received_time_utc")
    purchase_date = r.day("purchase_date_utc")
    merchant_name = r.text("merchant_name")
    card_token = r.text("card_token")
    disputed = r.amount("disputed_amount", positive=True)
    currency = r.currency("currency")
    reason = r.text("reason")
    if r.problems:
        return r.problems
    return Complaint(
        complaint_id=complaint_id,
        received_time=received_time,
        transaction_id=r.optional("transaction_id"),
        arn=r.optional("acquirer_reference"),
        purchase_date=purchase_date,
        merchant_name=merchant_name,
        card_token=card_token,
        disputed=Money(disputed, currency),
        reason=reason,
        notes=r.optional("notes"),
        row=row_no,
    )


def check_payments(rows: Sequence[tuple[int, Payment]]) -> list[Problem]:
    """Problems for duplicate transaction ids or ARNs; takes (row number, payment) pairs."""
    problems: list[Problem] = []
    by_id: dict[str, list[int]] = defaultdict(list)
    by_arn: dict[str, list[int]] = defaultdict(list)
    for row_no, payment in rows:
        by_id[payment.transaction_id].append(row_no)
        by_arn[payment.arn].append(row_no)
    for column, groups in (("transaction_id", by_id), ("acquirer_reference", by_arn)):
        for numbers in groups.values():
            if len(numbers) > 1:
                for row_no in numbers:
                    others = ", ".join(str(n) for n in numbers if n != row_no)
                    problems.append(
                        Problem(
                            "payments", row_no, column, f"duplicate value, also in row {others}"
                        )
                    )
    return problems


def shared_payments(matched: Sequence[tuple[Complaint, Payment]]) -> frozenset[str]:
    """Transaction ids matched by more than one non-withdrawn complaint (INV-5)."""
    counts = Counter(p.transaction_id for c, p in matched if c.reason != WITHDRAWN)
    return frozenset(transaction_id for transaction_id, n in counts.items() if n > 1)


def dedupe_complaints(
    rows: Sequence[Complaint],
) -> tuple[list[Complaint], list[Complaint], list[Problem]]:
    """Return (unique, identical duplicates, conflicting same-id rows as problems)."""
    first: dict[str, Complaint] = {}
    unique: list[Complaint] = []
    duplicates: list[Complaint] = []
    conflicts: dict[int, Problem] = {}
    for c in rows:
        earlier = first.setdefault(c.complaint_id, c)
        if earlier is c:
            unique.append(c)
        elif replace(c, row=earlier.row) == earlier:
            duplicates.append(c)
        else:
            for row_no, other in ((earlier.row, c.row), (c.row, earlier.row)):
                message = f"same complaint_id with different content, also in row {other}"
                conflicts[row_no] = Problem("complaints", row_no, "complaint_id", message)
    return unique, duplicates, list(conflicts.values())


class PaymentIndex:
    """Lookups over the payments, built once."""

    def __init__(self, payments: Sequence[Payment]) -> None:
        self._by_id = {p.transaction_id: p for p in payments}
        self._by_arn = {p.arn: p for p in payments}
        self._by_card: dict[str, list[Payment]] = defaultdict(list)
        for p in payments:
            self._by_card[p.card_token].append(p)

    def by_id(self, transaction_id: str) -> Payment | None:
        """The payment with this transaction id, if any."""
        return self._by_id.get(transaction_id)

    def by_arn(self, arn: str) -> Payment | None:
        """The payment with this ARN, if any."""
        return self._by_arn.get(arn)

    def by_details(self, c: Complaint) -> tuple[Payment, ...]:
        """Candidate payments for a complaint without id and ARN (card, merchant, date, ...)."""
        return tuple(
            p
            for p in self._by_card.get(c.card_token, ())
            if p.merchant_name == c.merchant_name
            and p.amount == c.disputed
            and p.transaction_time.date() == c.purchase_date
        )


def match_complaint(c: Complaint, index: PaymentIndex) -> Match:
    """Find the payment of a complaint by id, ARN, or details."""
    if c.transaction_id is None and c.arn is None:
        found = index.by_details(c)
        if len(found) == 1:
            return Match(found[0], found, ())
        if found:
            return Match(None, found, (WaitReason.SEVERAL_CANDIDATES,))
        return Match(None, (), (WaitReason.PAYMENT_NOT_FOUND,))
    reasons: list[WaitReason] = []
    by_id = None if c.transaction_id is None else index.by_id(c.transaction_id)
    by_arn = None if c.arn is None else index.by_arn(c.arn)
    if c.transaction_id is not None and by_id is None:
        reasons.append(WaitReason.TRANSACTION_ID_NOT_FOUND)
    if c.arn is not None and by_arn is None:
        reasons.append(WaitReason.ARN_NOT_FOUND)
    found = tuple(p for p in (by_id, by_arn) if p is not None)
    if not found:
        return Match(None, (), (*reasons, WaitReason.PAYMENT_NOT_FOUND))
    if len(found) == 2 and by_id != by_arn:
        return Match(None, found, (WaitReason.ID_ARN_CONFLICT,))
    return Match(found[0], found[:1], tuple(reasons))


_STATE_REASONS = {
    PaymentStatus.PENDING: WaitReason.PAYMENT_PENDING,
    PaymentStatus.DECLINED: WaitReason.PAYMENT_DECLINED,
    PaymentStatus.REFUNDED: WaitReason.PAYMENT_REFUNDED,
}


def automatic_checks(c: Complaint, p: Payment) -> tuple[WaitReason, ...]:
    """Reason, details and payment-state checks; empty means the complaint is clean."""
    detail_checks = [
        (c.reason != UNRECOGNIZED_TRANSACTION, WaitReason.REASON_NEEDS_REVIEW),
        (c.card_token != p.card_token, WaitReason.CARD_DIFFERS),
        (c.merchant_name != p.merchant_name, WaitReason.MERCHANT_DIFFERS),
        (c.disputed.currency != p.amount.currency, WaitReason.CURRENCY_DIFFERS),
        (c.disputed.amount != p.amount.amount, WaitReason.AMOUNT_DIFFERS),
        (c.purchase_date != p.transaction_time.date(), WaitReason.DATE_DIFFERS),
    ]
    reasons = [reason for failed, reason in detail_checks if failed]
    if p.status in _STATE_REASONS:
        reasons.append(_STATE_REASONS[p.status])
    if p.status is not PaymentStatus.REFUNDED and p.refunded > 0:
        reasons.append(WaitReason.PAYMENT_PARTLY_REFUNDED)
    if p.charged_back > 0:
        reasons.append(WaitReason.PAYMENT_CHARGED_BACK)
    return tuple(reasons)


def remaining_amount(p: Payment, initiated: Decimal) -> Money:
    """``amount - refunded - charged_back - initiated`` (INV-1), never below 0."""
    left = p.amount.amount - p.refunded - p.charged_back - initiated
    return Money(max(left, Decimal(0)), p.amount.currency)


def default_manual_amount(c: Complaint, p: Payment, remaining: Money) -> Decimal | None:
    """Pre-filled amount for the operator; ``None`` when the currencies differ."""
    if c.disputed.currency != remaining.currency:
        return None
    return min(c.disputed.amount, remaining.amount)


def manual_refusal(p: Payment, remaining: Money) -> str | None:
    """Why a manual chargeback is impossible (declined, refunded, nothing remains), or ``None``."""
    if p.status is PaymentStatus.DECLINED:
        return WaitReason.PAYMENT_DECLINED.value
    if p.status is PaymentStatus.REFUNDED:
        return WaitReason.PAYMENT_REFUNDED.value
    if remaining.amount == 0:
        return "nothing remains to charge back"
    return None


def parse_operator_amount(text: str, remaining: Money) -> Decimal:
    """Parse the operator amount; raises ``ChargebackRefusedError`` (format, <= 0, too high)."""
    value = text.strip()
    if _AMOUNT.fullmatch(value) is None or Decimal(value) == 0:
        raise ChargebackRefusedError(AMOUNT_MESSAGE)
    amount = Decimal(value)
    if amount > remaining.amount:
        raise ChargebackRefusedError(f"amount is greater than the remaining {remaining.amount}")
    return amount


def parse_cancel_comment(text: str) -> str:
    """Validate a cancel comment; raises ``CommentRefusedError``."""
    comment = text.strip()
    if comment == "":
        raise CommentRefusedError("a comment is required")
    if len(comment) > MAX_COMMENT_LENGTH:
        raise CommentRefusedError(f"the comment may be at most {MAX_COMMENT_LENGTH} characters")
    return comment

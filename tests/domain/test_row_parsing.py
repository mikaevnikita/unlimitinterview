"""Parsing and validating file rows (file-loading: valid payment row / valid complaint row)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from chargebacks.domain.complaint import Complaint
from chargebacks.domain.money import Money
from chargebacks.domain.payment import Payment, PaymentStatus
from chargebacks.domain.problems import Problem
from chargebacks.domain.rules import (
    check_payments,
    dedupe_complaints,
    parse_complaint_row,
    parse_payment_row,
)
from tests.domain.factories import complaint_row, make_complaint, make_payment, payment_row


def _where(result: object) -> set[tuple[str, int | None, str | None]]:
    assert isinstance(result, list), f"expected problems, got {result!r}"
    return {(p.file, p.row, p.column) for p in result if isinstance(p, Problem)}


def _payment(result: Payment | list[Problem]) -> Payment:
    assert isinstance(result, Payment), f"expected a payment, got {result!r}"
    return result


def _complaint(result: Complaint | list[Problem]) -> Complaint:
    assert isinstance(result, Complaint), f"expected a complaint, got {result!r}"
    return result


def test_parses_a_valid_payment_row_into_a_payment() -> None:
    p = _payment(parse_payment_row(payment_row(), 2))

    assert p.transaction_id == "TXN-000053"
    assert p.arn == "ARN-800000053"
    assert p.transaction_time == datetime(2026, 10, 13, 9, 30, tzinfo=UTC)
    assert p.amount == Money(Decimal("420.68"), "USD")
    assert p.status is PaymentStatus.SETTLED
    assert p.refunded == Decimal("0")
    assert p.charged_back == Decimal("0")
    assert p.cardholder.email == "evelynmartin@example.com"


def test_parses_a_valid_complaint_row_into_a_complaint() -> None:
    c = _complaint(parse_complaint_row(complaint_row(), 5))

    assert c.complaint_id == "FC-00100"
    assert c.received_time == datetime(2026, 10, 19, 14, 12, tzinfo=UTC)
    assert c.purchase_date == date(2026, 10, 13)
    assert c.disputed == Money(Decimal("420.68"), "USD")
    assert c.reason == "UNRECOGNIZED_TRANSACTION"
    assert c.row == 5


@pytest.mark.scenario("file-loading/valid-payment-row/amount-is-not-a-number")
def test_rejects_a_payment_amount_that_is_not_a_number() -> None:
    result = parse_payment_row(payment_row(amount="abc"), 7)

    assert _where(result) == {("payments", 7, "amount")}


@pytest.mark.scenario("file-loading/valid-payment-row/three-decimal-places")
def test_rejects_a_payment_amount_with_three_decimal_places() -> None:
    result = parse_payment_row(payment_row(amount="10.005"), 4)

    assert _where(result) == {("payments", 4, "amount")}


@pytest.mark.scenario("file-loading/valid-payment-row/unknown-payment-status")
def test_rejects_an_unknown_payment_status() -> None:
    result = parse_payment_row(payment_row(status="CAPTURED"), 6)

    assert _where(result) == {("payments", 6, "status")}


@pytest.mark.scenario("file-loading/valid-payment-row/refunds-exceed-the-amount")
def test_rejects_a_payment_whose_refunded_plus_charged_back_exceeds_the_amount() -> None:
    row = payment_row(amount="100.00", refunded_amount="60.00", charged_back_amount="50.00")

    result = parse_payment_row(row, 9)

    assert isinstance(result, list)
    assert len(result) >= 1
    assert {(p.file, p.row) for p in result} == {("payments", 9)}


@pytest.mark.scenario("file-loading/valid-payment-row/refunds-exceed-the-amount")
def test_accepts_a_payment_whose_refunded_plus_charged_back_equals_the_amount() -> None:
    row = payment_row(amount="100.00", refunded_amount="60.00", charged_back_amount="40.00")

    p = _payment(parse_payment_row(row, 9))

    assert p.refunded == Decimal("60.00")
    assert p.charged_back == Decimal("40.00")


@pytest.mark.scenario("file-loading/valid-payment-row/empty-cardholder-email")
def test_rejects_an_empty_cardholder_email() -> None:
    result = parse_payment_row(payment_row(cardholder_email=""), 11)

    assert _where(result) == {("payments", 11, "cardholder_email")}


def _named_rows(problems: list[Problem]) -> set[int]:
    """Rows a duplicate problem names: its own row or a row number written in its message."""
    named = {p.row for p in problems if p.row is not None}
    for p in problems:
        named |= {n for n in range(1, 100) if f"row {n}" in p.message or f"rows {n}" in p.message}
    return named


@pytest.mark.scenario("file-loading/valid-payment-row/duplicate-transaction-id")
def test_reports_two_payments_with_the_same_transaction_id_naming_both_rows() -> None:
    first = make_payment("TXN-000010", arn="ARN-800000010")
    second = make_payment("TXN-000010", arn="ARN-800000011")

    problems = check_payments([(2, first), (3, make_payment("TXN-000012")), (5, second)])

    assert {(p.file, p.column) for p in problems} == {("payments", "transaction_id")}
    assert {2, 5} <= _named_rows(problems)
    assert 3 not in _named_rows(problems)


@pytest.mark.scenario("file-loading/valid-payment-row/duplicate-transaction-id")
def test_reports_two_payments_with_the_same_arn_naming_both_rows() -> None:
    first = make_payment("TXN-000010", arn="ARN-800000010")
    second = make_payment("TXN-000011", arn="ARN-800000010")

    problems = check_payments([(4, first), (8, second)])

    assert {(p.file, p.column) for p in problems} == {("payments", "acquirer_reference")}
    assert {4, 8} <= _named_rows(problems)


def test_reports_no_problem_for_payments_with_unique_ids_and_arns() -> None:
    rows = [(2, make_payment("TXN-000010")), (3, make_payment("TXN-000011"))]

    assert check_payments(rows) == []


@pytest.mark.parametrize(
    "column",
    [
        "transaction_id",
        "merchant_order_id",
        "acquirer_reference",
        "transaction_time_utc",
        "merchant_name",
        "card_token",
        "card_scheme",
        "cardholder_name",
        "cardholder_email",
        "cardholder_phone",
        "amount",
        "currency",
        "status",
        "refunded_amount",
        "charged_back_amount",
    ],
)
def test_rejects_an_empty_value_in_every_payment_column(column: str) -> None:
    result = parse_payment_row(payment_row(**{column: ""}), 3)

    assert _where(result) == {("payments", 3, column)}


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("amount", "0"),
        ("amount", "-1.00"),
        ("refunded_amount", "-0.01"),
        ("charged_back_amount", "1.001"),
        ("refunded_amount", "x"),
        ("transaction_time_utc", "yesterday"),
        ("currency", "usd"),
        ("currency", "US"),
        ("status", "settled"),
    ],
)
def test_rejects_an_invalid_payment_value(column: str, value: str) -> None:
    result = parse_payment_row(payment_row(**{column: value}), 8)

    assert _where(result) == {("payments", 8, column)}


def test_reports_every_invalid_payment_cell_of_a_row_at_once() -> None:
    result = parse_payment_row(payment_row(amount="abc", status="CAPTURED", currency="eur"), 3)

    assert _where(result) == {
        ("payments", 3, "amount"),
        ("payments", 3, "status"),
        ("payments", 3, "currency"),
    }


@pytest.mark.scenario("file-loading/valid-complaint-row/empty-complaint-id")
def test_rejects_an_empty_complaint_id() -> None:
    result = parse_complaint_row(complaint_row(complaint_id=""), 12)

    assert _where(result) == {("complaints", 12, "complaint_id")}


@pytest.mark.scenario("file-loading/valid-complaint-row/zero-disputed-amount")
def test_rejects_a_zero_disputed_amount() -> None:
    result = parse_complaint_row(complaint_row(disputed_amount="0"), 4)

    assert _where(result) == {("complaints", 4, "disputed_amount")}


@pytest.mark.scenario("file-loading/valid-complaint-row/empty-identifiers-allowed")
def test_accepts_a_complaint_with_empty_identifiers_and_notes() -> None:
    row = complaint_row(transaction_id="", acquirer_reference="", notes="")

    c = _complaint(parse_complaint_row(row, 2))

    assert c.transaction_id is None
    assert c.arn is None
    assert c.notes is None


@pytest.mark.scenario("file-loading/valid-complaint-row/same-complaint-id-with-different-content")
def test_reports_both_rows_of_the_same_complaint_id_with_different_content() -> None:
    first = make_complaint("FC-00050", row=5)
    second = make_complaint("FC-00050", row=9, disputed=Money(Decimal("1.00"), "USD"))

    unique, duplicates, problems = dedupe_complaints([first, second])

    assert {(p.file, p.row, p.column) for p in problems} == {
        ("complaints", 5, "complaint_id"),
        ("complaints", 9, "complaint_id"),
    }
    assert duplicates == []
    assert unique == [first]


def test_skips_an_identical_repeat_of_a_complaint_row_as_a_duplicate() -> None:
    first = make_complaint("FC-00002", row=3)
    other = make_complaint("FC-00003", row=4)
    repeat = make_complaint("FC-00002", row=8)

    unique, duplicates, problems = dedupe_complaints([first, other, repeat])

    assert unique == [first, other]
    assert duplicates == [repeat]
    assert problems == []


@pytest.mark.parametrize(
    "column",
    [
        "complaint_id",
        "received_time_utc",
        "purchase_date_utc",
        "merchant_name",
        "card_token",
        "disputed_amount",
        "currency",
        "reason",
    ],
)
def test_rejects_an_empty_value_in_every_required_complaint_column(column: str) -> None:
    result = parse_complaint_row(complaint_row(**{column: ""}), 3)

    assert _where(result) == {("complaints", 3, column)}


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("disputed_amount", "-5"),
        ("disputed_amount", "10.001"),
        ("disputed_amount", "abc"),
        ("received_time_utc", "soon"),
        ("purchase_date_utc", "13/10/2026"),
        ("currency", "EURO"),
    ],
)
def test_rejects_an_invalid_complaint_value(column: str, value: str) -> None:
    result = parse_complaint_row(complaint_row(**{column: value}), 8)

    assert _where(result) == {("complaints", 8, column)}

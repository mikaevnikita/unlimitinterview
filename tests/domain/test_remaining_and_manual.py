"""Remaining amount and manual-review rules."""

from decimal import Decimal

import pytest

from chargebacks.domain.errors import ChargebackRefusedError, CommentRefusedError
from chargebacks.domain.money import Money
from chargebacks.domain.payment import PaymentStatus
from chargebacks.domain.rules import (
    default_manual_amount,
    manual_refusal,
    parse_cancel_comment,
    parse_operator_amount,
    remaining_amount,
)
from tests.domain.factories import make_complaint, make_payment, usd

AMOUNT_MESSAGE = "amount must be a positive number with at most two decimals"


@pytest.mark.scenario("manual-review/remaining-amount/remaining-after-refund")
def test_remaining_is_the_amount_minus_the_refund() -> None:
    p = make_payment("TXN-000025", amount=Money(Decimal("376.82"), "GBP"), refunded="188.41")

    assert remaining_amount(p, Decimal("0")) == Money(Decimal("188.41"), "GBP")


def test_remaining_also_subtracts_charged_back_and_initiated_amounts() -> None:
    p = make_payment("TXN-000027", amount=usd("402.53"), charged_back="2.53")

    remaining = remaining_amount(p, Decimal("100.00"))

    assert remaining == usd("300.00")
    assert str(remaining.amount) == "300.00"


def test_remaining_is_never_below_zero() -> None:
    p = make_payment(amount=usd("100.00"), charged_back="100.00")

    remaining = remaining_amount(p, Decimal("5.00"))

    assert remaining == usd("0.00")
    assert str(remaining.amount) == "0.00"


def test_default_amount_is_the_remaining_when_the_disputed_amount_is_larger() -> None:
    c = make_complaint("FC-00028", disputed=usd("465.19"))
    p = make_payment("TXN-000028", amount=usd("445.19"))

    assert default_manual_amount(c, p, usd("445.19")) == Decimal("445.19")


def test_default_amount_is_the_disputed_amount_when_it_is_smaller() -> None:
    c = make_complaint("FC-00027", disputed=usd("201.26"))
    p = make_payment("TXN-000027", amount=usd("402.53"))

    assert default_manual_amount(c, p, usd("402.53")) == Decimal("201.26")


def test_default_amount_is_empty_when_the_currencies_differ() -> None:
    c = make_complaint("FC-00029", disputed=Money(Decimal("152.25"), "EUR"))
    p = make_payment("TXN-000029", amount=Money(Decimal("152.25"), "GBP"))

    assert default_manual_amount(c, p, Money(Decimal("152.25"), "GBP")) is None


def test_manual_chargeback_is_refused_on_a_declined_payment() -> None:
    p = make_payment("TXN-000021", status=PaymentStatus.DECLINED)

    assert manual_refusal(p, usd("420.68")) == "payment was declined"


def test_manual_chargeback_is_refused_on_a_refunded_payment() -> None:
    p = make_payment("TXN-000023", status=PaymentStatus.REFUNDED, refunded="250.04")

    assert manual_refusal(p, usd("0.00")) == "payment was refunded"


def test_manual_chargeback_is_refused_when_nothing_remains() -> None:
    p = make_payment("TXN-000024", charged_back="420.68")

    assert manual_refusal(p, usd("0.00")) == "nothing remains to charge back"


def test_manual_chargeback_is_allowed_on_settled_and_pending_payments() -> None:
    settled = make_payment("TXN-000025")
    pending = make_payment("TXN-000022", status=PaymentStatus.PENDING)

    assert manual_refusal(settled, usd("188.41")) is None
    assert manual_refusal(pending, usd("74.73")) is None


def test_refuses_an_amount_above_the_remaining_amount() -> None:
    with pytest.raises(ChargebackRefusedError) as raised:
        parse_operator_amount("200.00", Money(Decimal("188.41"), "GBP"))

    assert raised.value.message == "amount is greater than the remaining 188.41"


@pytest.mark.parametrize("text", ["0", "-5", "10.001", "abc", "", "NaN", "Infinity"])
def test_refuses_an_amount_that_is_not_positive_with_two_decimals(text: str) -> None:
    with pytest.raises(ChargebackRefusedError) as raised:
        parse_operator_amount(text, usd("188.41"))

    assert raised.value.message == AMOUNT_MESSAGE


@pytest.mark.parametrize(
    ("text", "expected"),
    [("188.41", "188.41"), ("100", "100"), ("0.01", "0.01"), ("100.5", "100.50")],
)
def test_accepts_a_positive_amount_up_to_the_remaining_amount(text: str, expected: str) -> None:
    assert parse_operator_amount(text, usd("188.41")) == Decimal(expected)


def test_accepts_a_cancel_comment_as_written() -> None:
    assert (
        parse_cancel_comment("Not our payment, issuer informed")
        == "Not our payment, issuer informed"
    )


@pytest.mark.parametrize("text", ["", " ", "     "])
def test_refuses_an_empty_or_blank_cancel_comment(text: str) -> None:
    with pytest.raises(CommentRefusedError) as raised:
        parse_cancel_comment(text)

    assert raised.value.message == "a comment is required"


def test_refuses_a_cancel_comment_of_501_characters() -> None:
    with pytest.raises(CommentRefusedError) as raised:
        parse_cancel_comment("a" * 501)

    assert raised.value.message == "the comment may be at most 500 characters"


def test_accepts_a_cancel_comment_of_exactly_500_characters() -> None:
    assert parse_cancel_comment("a" * 500) == "a" * 500

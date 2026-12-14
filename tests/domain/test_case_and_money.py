"""Money values and the immutable complaint case (INV-2, INV-4)."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from chargebacks.domain.case import Chargeback, ComplaintCase
from chargebacks.domain.errors import AlreadyDecidedError, CurrencyMismatchError
from chargebacks.domain.money import Currency, Money
from chargebacks.domain.outcome import Outcome, WaitReason
from tests.domain.factories import make_complaint, usd

AT = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)


def _waiting() -> ComplaintCase:
    return ComplaintCase(
        complaint=make_complaint("FC-00028"),
        outcome=Outcome.WAITING,
        reasons=(WaitReason.AMOUNT_DIFFERS,),
        candidates=("TXN-000028",),
        chargeback=None,
        comment=None,
        decided_at=None,
    )


def _chargeback() -> Chargeback:
    return Chargeback("CB-1", "FC-00028", "TXN-000028", usd("445.19"), "operator", AT)


@pytest.mark.parametrize("value", ["USD", "EUR", "GBP"])
def test_currency_accepts_three_capital_letters(value: str) -> None:
    assert Currency(value) == value


@pytest.mark.parametrize("value", ["usd", "US", "USDD", "", "U5D", "US "])
def test_currency_rejects_anything_but_three_capital_letters(value: str) -> None:
    with pytest.raises(ValueError, match="currency"):
        Currency(value)


def test_money_minus_subtracts_amounts_of_one_currency() -> None:
    result = Money(Decimal("376.82"), "GBP").minus(Money(Decimal("188.41"), "GBP"))

    assert result == Money(Decimal("188.41"), "GBP")
    assert str(result.amount) == "188.41"


def test_money_minus_refuses_different_currencies() -> None:
    with pytest.raises(CurrencyMismatchError):
        usd("10.00").minus(Money(Decimal("1.00"), "EUR"))


def test_money_keeps_exactly_two_decimal_places() -> None:
    assert str(Money(Decimal("10"), "USD").amount) == "10.00"
    assert str(Money(Decimal("10.5"), "USD").amount) == "10.50"


def test_a_chargeback_decides_a_waiting_case() -> None:
    waiting = _waiting()
    cb = _chargeback()

    decided = waiting.with_chargeback(cb, Outcome.MANUAL_CHARGEBACK)

    assert decided.outcome is Outcome.MANUAL_CHARGEBACK
    assert decided.chargeback == cb
    assert decided.complaint == waiting.complaint
    assert waiting.outcome is Outcome.WAITING
    assert waiting.chargeback is None


@pytest.mark.parametrize(
    "outcome",
    [Outcome.AUTO_CHARGEBACK, Outcome.MANUAL_CHARGEBACK, Outcome.CANCELLED],
)
def test_a_decided_case_refuses_a_second_chargeback_with_its_outcome(outcome: Outcome) -> None:
    decided = replace(_waiting(), outcome=outcome)

    with pytest.raises(AlreadyDecidedError) as raised:
        decided.with_chargeback(_chargeback(), Outcome.MANUAL_CHARGEBACK)

    assert raised.value.outcome is outcome


def test_cancelling_a_waiting_case_keeps_the_comment_and_time() -> None:
    waiting = _waiting()

    cancelled = waiting.cancelled("Not our payment, issuer informed", AT)

    assert cancelled.outcome is Outcome.CANCELLED
    assert cancelled.comment == "Not our payment, issuer informed"
    assert cancelled.decided_at == AT
    assert cancelled.chargeback is None
    assert waiting.outcome is Outcome.WAITING


def test_a_decided_case_refuses_a_cancel() -> None:
    decided = _waiting().with_chargeback(_chargeback(), Outcome.MANUAL_CHARGEBACK)

    with pytest.raises(AlreadyDecidedError) as raised:
        decided.cancelled("late", AT)

    assert raised.value.outcome is Outcome.MANUAL_CHARGEBACK


def test_a_network_refusal_keeps_the_case_waiting_and_adds_the_reason_once() -> None:
    once = _waiting().refused_by_network()
    twice = once.refused_by_network()

    assert once.outcome is Outcome.WAITING
    assert once.chargeback is None
    assert once.reasons == (WaitReason.AMOUNT_DIFFERS, WaitReason.NETWORK_REFUSED)
    assert twice.reasons == once.reasons

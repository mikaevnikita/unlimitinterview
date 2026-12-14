"""Automatic checks of a matched complaint (reason, details, payment state)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from chargebacks.domain.money import Money
from chargebacks.domain.outcome import WaitReason
from chargebacks.domain.payment import PaymentStatus
from chargebacks.domain.rules import automatic_checks
from tests.domain.factories import make_complaint, make_payment, usd


def test_a_clean_complaint_has_no_reasons() -> None:
    c = make_complaint("FC-00100")
    p = make_payment("TXN-000053")

    assert automatic_checks(c, p) == ()


@pytest.mark.scenario("complaint-processing/check-complaint-reason/reason-fraud-suspected")
def test_reason_other_than_unrecognized_transaction_needs_review() -> None:
    c = make_complaint("FC-00036", reason="FRAUD_SUSPECTED")

    assert automatic_checks(c, make_payment()) == (WaitReason.REASON_NEEDS_REVIEW,)


@pytest.mark.scenario("complaint-processing/check-complaint-details/partial-amount-disputed")
def test_amount_differs_when_the_disputed_amount_is_not_the_payment_amount() -> None:
    c = make_complaint("FC-00028", disputed=usd("465.19"))
    p = make_payment("TXN-000028", amount=usd("445.19"))

    assert automatic_checks(c, p) == (WaitReason.AMOUNT_DIFFERS,)


@pytest.mark.scenario("complaint-processing/check-complaint-details/currency-differs")
def test_currency_differs_when_the_complaint_is_in_eur_and_the_payment_in_gbp() -> None:
    c = make_complaint("FC-00029", disputed=Money(Decimal("152.25"), "EUR"))
    p = make_payment("TXN-000029", amount=Money(Decimal("152.25"), "GBP"))

    assert automatic_checks(c, p) == (WaitReason.CURRENCY_DIFFERS,)


@pytest.mark.scenario("complaint-processing/check-complaint-details/card-differs")
def test_card_differs_when_the_card_token_is_not_the_payments() -> None:
    c = make_complaint(card="CARD-0002")

    assert automatic_checks(c, make_payment(card="CARD-0001")) == (WaitReason.CARD_DIFFERS,)


@pytest.mark.scenario("complaint-processing/check-complaint-details/merchant-differs")
def test_merchant_differs_when_the_merchant_name_is_not_the_payments() -> None:
    c = make_complaint(merchant_name="Pixel Grove")

    assert automatic_checks(c, make_payment(merchant_name="Northstar Market")) == (
        WaitReason.MERCHANT_DIFFERS,
    )


@pytest.mark.scenario("complaint-processing/check-complaint-details/purchase-date-differs")
def test_date_differs_when_the_purchase_date_is_one_day_after_the_transaction_date() -> None:
    c = make_complaint(purchase_date=date(2026, 10, 14))
    p = make_payment(transaction_time=datetime(2026, 10, 13, 23, 59, tzinfo=UTC))

    assert automatic_checks(c, p) == (WaitReason.DATE_DIFFERS,)


def test_merchant_names_are_compared_case_sensitively() -> None:
    c = make_complaint(merchant_name="northstar market")

    assert automatic_checks(c, make_payment(merchant_name="Northstar Market")) == (
        WaitReason.MERCHANT_DIFFERS,
    )


def test_every_failed_detail_is_listed_in_one_result() -> None:
    c = make_complaint(
        card="CARD-0002",
        merchant_name="Pixel Grove",
        purchase_date=date(2026, 10, 14),
        disputed=Money(Decimal("1.00"), "EUR"),
        reason="FRAUD_SUSPECTED",
    )

    reasons = automatic_checks(c, make_payment())

    assert set(reasons) == {
        WaitReason.REASON_NEEDS_REVIEW,
        WaitReason.CARD_DIFFERS,
        WaitReason.MERCHANT_DIFFERS,
        WaitReason.CURRENCY_DIFFERS,
        WaitReason.AMOUNT_DIFFERS,
        WaitReason.DATE_DIFFERS,
    }
    assert len(reasons) == 6


@pytest.mark.scenario("complaint-processing/check-payment-state/declined-payment")
def test_declined_payment_gives_payment_was_declined() -> None:
    p = make_payment("TXN-000021", status=PaymentStatus.DECLINED)

    assert automatic_checks(make_complaint("FC-00021"), p) == (WaitReason.PAYMENT_DECLINED,)


@pytest.mark.scenario("complaint-processing/check-payment-state/pending-payment")
def test_pending_payment_gives_payment_is_pending() -> None:
    p = make_payment("TXN-000022", status=PaymentStatus.PENDING)

    assert automatic_checks(make_complaint("FC-00022"), p) == (WaitReason.PAYMENT_PENDING,)


@pytest.mark.scenario("complaint-processing/check-payment-state/refunded-payment")
def test_refunded_payment_gives_only_payment_was_refunded() -> None:
    p = make_payment("TXN-000023", status=PaymentStatus.REFUNDED, refunded="250.04")

    assert automatic_checks(make_complaint("FC-00023"), p) == (WaitReason.PAYMENT_REFUNDED,)


@pytest.mark.scenario("complaint-processing/check-payment-state/partly-refunded-payment")
def test_settled_payment_with_a_refund_gives_payment_partly_refunded() -> None:
    p = make_payment("TXN-000025", amount=usd("376.82"), refunded="188.41")
    c = make_complaint("FC-00025", disputed=usd("376.82"))

    assert automatic_checks(c, p) == (WaitReason.PAYMENT_PARTLY_REFUNDED,)


@pytest.mark.scenario("complaint-processing/check-payment-state/already-charged-back")
@pytest.mark.parametrize(
    ("transaction_id", "charged_back"), [("TXN-000024", "17.76"), ("TXN-000026", "43.70")]
)
def test_payment_with_a_chargeback_gives_payment_already_charged_back(
    transaction_id: str, charged_back: str
) -> None:
    p = make_payment(transaction_id, charged_back=charged_back)

    assert automatic_checks(make_complaint(), p) == (WaitReason.PAYMENT_CHARGED_BACK,)

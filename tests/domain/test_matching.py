"""Matching a complaint to its payment (complaint-processing: match by identifiers / details)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from chargebacks.domain.complaint import Complaint
from chargebacks.domain.money import Money
from chargebacks.domain.outcome import WaitReason
from chargebacks.domain.payment import Payment
from chargebacks.domain.rules import PaymentIndex, match_complaint
from tests.domain.factories import make_complaint, make_payment, usd


@pytest.mark.scenario("complaint-processing/match-by-identifiers/match-by-transaction-id-and-arn")
def test_matches_the_payment_when_transaction_id_and_arn_point_to_it() -> None:
    payment = make_payment("TXN-000053")
    other = make_payment("TXN-000054")
    c = make_complaint("FC-00100", transaction_id="TXN-000053", arn="ARN-800000053")

    result = match_complaint(c, PaymentIndex([other, payment]))

    assert result.matched == payment
    assert result.reasons == ()


@pytest.mark.scenario("complaint-processing/match-by-identifiers/match-by-arn-only")
def test_matches_the_payment_by_arn_when_there_is_no_transaction_id() -> None:
    payment = make_payment("TXN-000037")
    c = make_complaint("FC-00034", transaction_id=None, arn="ARN-800000037")

    result = match_complaint(c, PaymentIndex([make_payment("TXN-000036"), payment]))

    assert result.matched == payment
    assert result.reasons == ()


@pytest.mark.scenario("complaint-processing/match-by-identifiers/match-by-transaction-id-only")
def test_matches_the_payment_by_transaction_id_when_there_is_no_arn() -> None:
    payment = make_payment("TXN-000038")
    c = make_complaint("FC-00035", transaction_id="TXN-000038", arn=None)

    result = match_complaint(c, PaymentIndex([payment, make_payment("TXN-000039")]))

    assert result.matched == payment
    assert result.reasons == ()


@pytest.mark.scenario(
    "complaint-processing/match-by-identifiers/identifiers-point-to-different-payments"
)
def test_does_not_match_when_transaction_id_and_arn_point_to_different_payments() -> None:
    p36 = make_payment("TXN-000036")
    p35 = make_payment("TXN-000035")
    c = make_complaint("FC-00033", transaction_id="TXN-000036", arn="ARN-800000035")

    result = match_complaint(c, PaymentIndex([p35, p36]))

    assert result.matched is None
    assert result.reasons == (WaitReason.ID_ARN_CONFLICT,)
    assert result.candidates == (p36, p35)


@pytest.mark.scenario("complaint-processing/match-by-identifiers/payment-not-found")
def test_waits_with_both_reasons_when_the_transaction_id_matches_no_payment() -> None:
    c = make_complaint("FC-00032", transaction_id="TXN-999999", arn=None)

    result = match_complaint(c, PaymentIndex([make_payment("TXN-000032")]))

    assert result.matched is None
    assert result.candidates == ()
    assert result.reasons == (WaitReason.TRANSACTION_ID_NOT_FOUND, WaitReason.PAYMENT_NOT_FOUND)


@pytest.mark.scenario("complaint-processing/match-by-identifiers/payment-not-found")
def test_waits_with_both_reasons_when_the_arn_matches_no_payment() -> None:
    c = make_complaint("FC-00099", transaction_id=None, arn="ARN-999999999")

    result = match_complaint(c, PaymentIndex([make_payment("TXN-000032")]))

    assert result.matched is None
    assert result.candidates == ()
    assert result.reasons == (WaitReason.ARN_NOT_FOUND, WaitReason.PAYMENT_NOT_FOUND)


@pytest.mark.scenario(
    "complaint-processing/match-by-identifiers/arn-not-found-but-transaction-id-found"
)
def test_matches_by_transaction_id_and_waits_when_the_arn_is_not_found() -> None:
    payment = make_payment("TXN-000010")
    c = make_complaint("FC-00010", transaction_id="TXN-000010", arn="ARN-999999999")

    result = match_complaint(c, PaymentIndex([payment]))

    assert result.matched == payment
    assert result.reasons == (WaitReason.ARN_NOT_FOUND,)


@pytest.mark.scenario(
    "complaint-processing/match-by-identifiers/arn-not-found-but-transaction-id-found"
)
def test_matches_by_arn_and_waits_when_the_transaction_id_is_not_found() -> None:
    payment = make_payment("TXN-000010")
    c = make_complaint("FC-00010", transaction_id="TXN-999999", arn="ARN-800000010")

    result = match_complaint(c, PaymentIndex([payment]))

    assert result.matched == payment
    assert result.reasons == (WaitReason.TRANSACTION_ID_NOT_FOUND,)


def _details_complaint() -> Complaint:
    return make_complaint(
        "FC-00030",
        transaction_id=None,
        arn=None,
        disputed=usd("100.00"),
        card="CARD-0030",
        merchant_name="Pixel Grove",
        purchase_date=date(2026, 10, 5),
    )


def _details_payment(
    number: str,
    *,
    amount: str = "100.00",
    currency: str = "USD",
    card: str = "CARD-0030",
    merchant_name: str = "Pixel Grove",
    day: int = 5,
) -> Payment:
    return make_payment(
        f"TXN-{number}",
        amount=Money(Decimal(amount), currency),
        card=card,
        merchant_name=merchant_name,
        transaction_time=datetime(2026, 10, day, 23, 59, tzinfo=UTC),
    )


@pytest.mark.scenario("complaint-processing/match-by-details/match-by-details-one-payment")
def test_matches_by_details_when_exactly_one_payment_agrees() -> None:
    target = _details_payment("000030")
    others = [
        _details_payment("000040", amount="100.01"),
        _details_payment("000041", currency="EUR"),
        _details_payment("000042", card="CARD-0099"),
        _details_payment("000043", merchant_name="Oak & Finch"),
        _details_payment("000044", day=6),
    ]

    result = match_complaint(_details_complaint(), PaymentIndex([*others, target]))

    assert result.matched == target
    assert result.reasons == ()


@pytest.mark.scenario("complaint-processing/match-by-details/match-by-details-several-payments")
def test_waits_with_all_candidates_when_several_payments_agree_by_details() -> None:
    p31 = _details_payment("000031")
    p32 = _details_payment("000032")
    p33 = _details_payment("000033")
    other = _details_payment("000034", amount="99.99")

    result = match_complaint(_details_complaint(), PaymentIndex([p31, p32, other, p33]))

    assert result.matched is None
    assert result.reasons == (WaitReason.SEVERAL_CANDIDATES,)
    assert result.candidates == (p31, p32, p33)


@pytest.mark.scenario("complaint-processing/match-by-details/match-by-details-none")
def test_waits_with_payment_not_found_when_no_payment_agrees_by_details() -> None:
    index = PaymentIndex(
        [_details_payment("000050", amount="100.01"), _details_payment("000051", day=4)]
    )

    result = match_complaint(_details_complaint(), index)

    assert result.matched is None
    assert result.candidates == ()
    assert result.reasons == (WaitReason.PAYMENT_NOT_FOUND,)


def test_looks_up_payments_by_id_and_by_arn() -> None:
    payment = make_payment("TXN-000053")
    index = PaymentIndex([payment])

    assert index.by_id("TXN-000053") == payment
    assert index.by_arn("ARN-800000053") == payment
    assert index.by_id("TXN-000054") is None
    assert index.by_arn("ARN-800000054") is None

"""One complaint per payment (INV-5): payments matched by several non-withdrawn complaints."""

import pytest

from chargebacks.domain.rules import shared_payments
from tests.domain.factories import make_complaint, make_payment


@pytest.mark.scenario(
    "complaint-processing/one-complaint-per-payment/several-complaints-for-one-payment"
)
def test_a_payment_matched_by_two_complaints_is_shared() -> None:
    p1 = make_payment("TXN-000001")
    p2 = make_payment("TXN-000002")
    matched = [
        (make_complaint("FC-00038", transaction_id="TXN-000001"), p1),
        (make_complaint("FC-00001", transaction_id="TXN-000001"), p1),
        (make_complaint("FC-00002", transaction_id="TXN-000002"), p2),
    ]

    assert shared_payments(matched) == frozenset({"TXN-000001"})


@pytest.mark.scenario(
    "complaint-processing/one-complaint-per-payment/several-complaints-for-one-payment"
)
def test_a_withdrawn_complaint_does_not_make_a_payment_shared() -> None:
    p1 = make_payment("TXN-000001")
    matched = [
        (make_complaint("FC-00037", reason="WITHDRAWN"), p1),
        (make_complaint("FC-00100"), p1),
    ]

    assert shared_payments(matched) == frozenset()


@pytest.mark.scenario(
    "complaint-processing/one-complaint-per-payment/several-complaints-for-one-payment"
)
def test_a_payment_with_one_complaint_is_not_shared() -> None:
    assert (
        shared_payments([(make_complaint("FC-00100"), make_payment("TXN-000053"))]) == frozenset()
    )
    assert shared_payments([]) == frozenset()

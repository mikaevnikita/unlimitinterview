"""Builders of domain objects for the domain tests (task data values where the specs quote them)."""

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

from chargebacks.domain.complaint import Complaint
from chargebacks.domain.money import Money
from chargebacks.domain.payment import Cardholder, Payment, PaymentStatus

T0 = datetime(2026, 10, 13, 9, 30, tzinfo=UTC)


def usd(amount: str) -> Money:
    return Money(Decimal(amount), "USD")


def make_payment(
    transaction_id: str = "TXN-000053",
    *,
    arn: str | None = None,
    amount: Money | None = None,
    status: PaymentStatus = PaymentStatus.SETTLED,
    refunded: str = "0.00",
    charged_back: str = "0.00",
    merchant_name: str = "Northstar Market",
    card: str = "CARD-0001",
    transaction_time: datetime = T0,
) -> Payment:
    number = transaction_id.removeprefix("TXN-")
    return Payment(
        transaction_id=transaction_id,
        merchant_order_id=f"ORD-{number}",
        arn=arn if arn is not None else f"ARN-800{number}",
        transaction_time=transaction_time,
        merchant_name=merchant_name,
        card_token=card,
        card_scheme="VISA",
        cardholder=Cardholder("Evelyn Martin", "evelynmartin@example.com", "+12065550129"),
        amount=amount if amount is not None else usd("420.68"),
        status=status,
        refunded=Decimal(refunded),
        charged_back=Decimal(charged_back),
    )


def make_complaint(
    complaint_id: str = "FC-00100",
    *,
    transaction_id: str | None = "TXN-000053",
    arn: str | None = "ARN-800000053",
    disputed: Money | None = None,
    reason: str = "UNRECOGNIZED_TRANSACTION",
    merchant_name: str = "Northstar Market",
    card: str = "CARD-0001",
    purchase_date: date = date(2026, 10, 13),
    row: int = 2,
) -> Complaint:
    base = Complaint(
        complaint_id=complaint_id,
        received_time=datetime(2026, 10, 19, 14, 12, tzinfo=UTC),
        transaction_id=transaction_id,
        arn=arn,
        purchase_date=purchase_date,
        merchant_name=merchant_name,
        card_token=card,
        disputed=disputed if disputed is not None else usd("420.68"),
        reason=reason,
        notes="Cardholder reports unauthorized payment.",
        row=row,
    )
    return replace(base)


def payment_row(**overrides: str) -> dict[str, str]:
    """A valid payments-file row as the reader hands it over (file column names, all text)."""
    row = {
        "transaction_id": "TXN-000053",
        "merchant_order_id": "ORD-10053",
        "acquirer_reference": "ARN-800000053",
        "transaction_time_utc": "2026-10-13T09:30:00",
        "merchant_name": "Northstar Market",
        "card_token": "CARD-0001",
        "card_scheme": "VISA",
        "cardholder_name": "Evelyn Martin",
        "cardholder_email": "evelynmartin@example.com",
        "cardholder_phone": "+12065550129",
        "amount": "420.68",
        "currency": "USD",
        "status": "SETTLED",
        "refunded_amount": "0",
        "charged_back_amount": "0",
    }
    row.update(overrides)
    return row


def complaint_row(**overrides: str) -> dict[str, str]:
    """A valid complaints-file row as the reader hands it over (file column names, all text)."""
    row = {
        "complaint_id": "FC-00100",
        "received_time_utc": "2026-10-19T14:12:00",
        "transaction_id": "TXN-000053",
        "acquirer_reference": "ARN-800000053",
        "purchase_date_utc": "2026-10-13",
        "merchant_name": "Northstar Market",
        "card_token": "CARD-0001",
        "disputed_amount": "420.68",
        "currency": "USD",
        "reason": "UNRECOGNIZED_TRANSACTION",
        "notes": "Cardholder reports unauthorized payment.",
    }
    row.update(overrides)
    return row

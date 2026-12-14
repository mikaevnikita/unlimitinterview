"""Complaint, as read from the complaints file."""

from dataclasses import dataclass
from datetime import date, datetime

from chargebacks.domain.money import Money


@dataclass(frozen=True, slots=True)
class Complaint:
    """One fraud complaint; ``row`` is its row number in the file."""

    complaint_id: str
    received_time: datetime
    transaction_id: str | None
    arn: str | None
    purchase_date: date
    merchant_name: str
    card_token: str
    disputed: Money
    reason: str
    notes: str | None
    row: int

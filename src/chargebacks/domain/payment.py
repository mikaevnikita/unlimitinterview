"""Payment, as read from the payments file."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from chargebacks.domain.money import Money


class PaymentStatus(StrEnum):
    """Payment status in the payments file."""

    SETTLED = "SETTLED"
    PENDING = "PENDING"
    REFUNDED = "REFUNDED"
    DECLINED = "DECLINED"


@dataclass(frozen=True, slots=True)
class Cardholder:
    """Shown on screen, never logged (INV-6)."""

    name: str
    email: str
    phone: str


@dataclass(frozen=True, slots=True)
class Payment:
    """One payment; ``refunded`` and ``charged_back`` are from the file, in the amount currency."""

    transaction_id: str
    merchant_order_id: str
    arn: str
    transaction_time: datetime
    merchant_name: str
    card_token: str
    card_scheme: str
    cardholder: Cardholder
    amount: Money
    status: PaymentStatus
    refunded: Decimal
    charged_back: Decimal

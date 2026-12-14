"""Money and currency value objects. Amounts are ``Decimal``, never ``float``."""

import re
from dataclasses import dataclass
from decimal import Decimal

from chargebacks.domain.errors import CurrencyMismatchError

_CURRENCY = re.compile(r"[A-Z]{3}")
_CENT = Decimal("0.01")


class Currency(str):
    """Three capital letters, checked on creation (``ValueError`` otherwise)."""

    __slots__ = ()

    def __new__(cls, value: str) -> "Currency":
        if _CURRENCY.fullmatch(value) is None:
            raise ValueError("currency must be three capital letters")
        return super().__new__(cls, value)


@dataclass(frozen=True, slots=True)
class Money:
    """An amount with exactly 2 decimal places (quantized; may be 0) in a currency."""

    amount: Decimal
    currency: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "amount", self.amount.quantize(_CENT))

    def minus(self, other: "Money") -> "Money":
        """Return ``self - other``; raises ``CurrencyMismatchError`` when the currencies differ."""
        if self.currency != other.currency:
            raise CurrencyMismatchError
        return Money(self.amount - other.amount, self.currency)

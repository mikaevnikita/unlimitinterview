"""The payments loaded at start-up, by transaction id (read-only once start-up is done)."""

from collections.abc import Sequence

from chargebacks.domain.payment import Payment


class PaymentCatalog:
    """Payments the pages and the operator decisions look up; filled once by ``StartUp``."""

    def __init__(self) -> None:
        self._by_id: dict[str, Payment] = {}

    def load(self, payments: Sequence[Payment]) -> None:
        """Replace the content with ``payments``."""
        self._by_id = {p.transaction_id: p for p in payments}

    def get(self, transaction_id: str) -> Payment | None:
        """The payment with this transaction id, if any."""
        return self._by_id.get(transaction_id)

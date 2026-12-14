"""Simulated card network."""

import random
from decimal import Decimal

from chargebacks.application.ports import NetworkAccepted, NetworkRefused
from chargebacks.domain.money import Money


class SimulatedNetwork:
    """Refuses when ``rng.random() * 100 < refusal_percent``.

    References are ``CB-000001``, ``CB-000002``, ... in call order.
    """

    def __init__(self, refusal_percent: Decimal, seed: int) -> None:
        self._refusal_percent = refusal_percent
        self._rng = random.Random(seed)  # noqa: S311
        self._calls = 0

    def initiate(self, transaction_id: str, amount: Money) -> NetworkAccepted | NetworkRefused:
        """Accept or refuse."""
        if self._rng.random() * 100 < self._refusal_percent:
            return NetworkRefused()
        self._calls += 1
        return NetworkAccepted(f"CB-{self._calls:06d}")

"""Chargeback and the immutable complaint case; a decision returns a new case."""

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from chargebacks.domain.complaint import Complaint
from chargebacks.domain.errors import AlreadyDecidedError
from chargebacks.domain.money import Money
from chargebacks.domain.outcome import Outcome, WaitReason


@dataclass(frozen=True, slots=True)
class Chargeback:
    """A chargeback the network accepted (INV-3), in the payment's currency (INV-4)."""

    reference: str
    complaint_id: str
    transaction_id: str
    amount: Money
    initiated_by: Literal["system", "operator"]
    at: datetime


@dataclass(frozen=True, slots=True)
class ComplaintCase:
    """A complaint with its outcome. ``candidates`` are transaction ids."""

    complaint: Complaint
    outcome: Outcome
    reasons: tuple[WaitReason, ...]
    candidates: tuple[str, ...]
    chargeback: Chargeback | None
    comment: str | None
    decided_at: datetime | None

    def with_chargeback(self, cb: Chargeback, outcome: Outcome) -> "ComplaintCase":
        """Return the case decided by ``cb``; ``AlreadyDecidedError`` unless ``WAITING`` (INV-2)."""
        self._require_waiting()
        return replace(self, outcome=outcome, chargeback=cb, decided_at=cb.at)

    def cancelled(self, comment: str, at: datetime) -> "ComplaintCase":
        """Return the cancelled case; ``AlreadyDecidedError`` unless ``WAITING`` (INV-2)."""
        self._require_waiting()
        return replace(self, outcome=Outcome.CANCELLED, comment=comment, decided_at=at)

    def refused_by_network(self) -> "ComplaintCase":
        """Keep ``WAITING`` and add ``NETWORK_REFUSED`` to the reasons once."""
        if WaitReason.NETWORK_REFUSED in self.reasons:
            return self
        return replace(self, reasons=(*self.reasons, WaitReason.NETWORK_REFUSED))

    def _require_waiting(self) -> None:
        if self.outcome is not Outcome.WAITING:
            raise AlreadyDecidedError(self.outcome)

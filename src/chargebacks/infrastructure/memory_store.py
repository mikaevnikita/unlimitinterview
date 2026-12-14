"""In-memory case store (ADR 0002): one process, one lock."""

import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from decimal import Decimal

from chargebacks.application.ports import CaseSession
from chargebacks.domain.case import Chargeback, ComplaintCase
from chargebacks.domain.outcome import Outcome

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class InMemorySession:
    """The session handed out inside ``atomic()``."""

    def __init__(self, store: "InMemoryCaseStore") -> None:
        self._store = store

    def get(self, complaint_id: str) -> ComplaintCase | None:
        return self._store.cases.get(complaint_id)

    def save(self, case: ComplaintCase) -> None:
        if case.outcome is Outcome.DUPLICATE_ROW:
            self._store.duplicates.append(case)
        else:
            self._store.cases[case.complaint.complaint_id] = case

    def add_chargeback(self, cb: Chargeback) -> None:
        self._store.chargebacks.setdefault(cb.transaction_id, []).append(cb)

    def initiated_total(self, transaction_id: str) -> Decimal:
        return sum(
            (cb.amount.amount for cb in self._store.chargebacks.get(transaction_id, [])), Decimal(0)
        )

    def waiting(self) -> list[ComplaintCase]:
        waiting = (c for c in self._store.cases.values() if c.outcome is Outcome.WAITING)
        return sorted(waiting, key=lambda c: (c.complaint.received_time, c.complaint.row))

    def processed(self) -> list[ComplaintCase]:
        decided = [c for c in self._store.cases.values() if c.outcome is not Outcome.WAITING]
        decided.extend(self._store.duplicates)
        return sorted(reversed(decided), key=lambda c: c.decided_at or _EPOCH, reverse=True)


class InMemoryCaseStore:
    """Dicts of cases and chargebacks per payment; ``atomic()`` holds the lock for a decision."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.cases: dict[str, ComplaintCase] = {}
        self.duplicates: list[ComplaintCase] = []
        self.chargebacks: dict[str, list[Chargeback]] = {}

    def atomic(self) -> AbstractContextManager[CaseSession]:
        """Hold the lock for the whole ``with`` block."""
        return self._locked()

    @contextmanager
    def _locked(self) -> Iterator[CaseSession]:
        with self.lock:
            yield InMemorySession(self)

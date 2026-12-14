"""Ports (``typing.Protocol``) implemented by infrastructure."""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from chargebacks.domain.case import Chargeback, ComplaintCase
from chargebacks.domain.money import Money
from chargebacks.domain.problems import Problem


@dataclass(frozen=True, slots=True)
class NetworkAccepted:
    """The network accepted the chargeback and gave this reference."""

    reference: str


@dataclass(frozen=True, slots=True)
class NetworkRefused:
    """The network refused the chargeback."""


@dataclass(frozen=True, slots=True)
class SheetRows:
    """A spreadsheet: header and non-empty rows as (row number, column -> text)."""

    header: tuple[str, ...]
    rows: list[tuple[int, dict[str, str]]]


class ChargebackNetwork(Protocol):
    """The card network."""

    def initiate(self, transaction_id: str, amount: Money) -> NetworkAccepted | NetworkRefused: ...


class Clock(Protocol):
    """Current time."""

    def now(self) -> datetime:
        """Timezone-aware UTC."""
        ...


class SpreadsheetSource(Protocol):
    """One input spreadsheet."""

    def read(self) -> SheetRows | list[Problem]: ...


class CaseSession(Protocol):
    """Access to the cases inside one ``CaseStore.atomic()`` block."""

    def get(self, complaint_id: str) -> ComplaintCase | None: ...

    def save(self, case: ComplaintCase) -> None: ...

    def add_chargeback(self, cb: Chargeback) -> None: ...

    def initiated_total(self, transaction_id: str) -> Decimal: ...

    def waiting(self) -> list[ComplaintCase]:
        """Oldest received first."""
        ...

    def processed(self) -> list[ComplaintCase]:
        """Most recent outcome first."""
        ...


class CaseStore(Protocol):
    """Case storage; one decision at a time (ADR 0002)."""

    def atomic(self) -> AbstractContextManager[CaseSession]: ...

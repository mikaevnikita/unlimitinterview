"""Results returned by the use cases."""

from dataclasses import dataclass
from decimal import Decimal

from chargebacks.domain.case import ComplaintCase
from chargebacks.domain.complaint import Complaint
from chargebacks.domain.money import Money
from chargebacks.domain.payment import Payment
from chargebacks.domain.rules import PaymentIndex


@dataclass(frozen=True, slots=True)
class LoadedFiles:
    """Both files read and checked: what ``StartUp.process`` works on."""

    unique: list[Complaint]
    duplicates: list[Complaint]
    index: PaymentIndex
    payments: int
    complaint_rows: int


@dataclass(frozen=True, slots=True)
class StartupReport:
    """Counts of what start-up did."""

    payments: int
    complaint_rows: int
    auto: int
    waiting: int
    withdrawn: int
    duplicates: int


@dataclass(frozen=True, slots=True)
class CandidateView:
    """A candidate payment with what the operator needs to decide."""

    payment: Payment
    remaining: Money
    default_amount: Decimal | None
    refusal: str | None


@dataclass(frozen=True, slots=True)
class ComplaintView:
    """A complaint page: the case and its candidates."""

    case: ComplaintCase
    candidates: tuple[CandidateView, ...]

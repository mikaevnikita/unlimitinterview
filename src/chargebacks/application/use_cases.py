"""Use cases: plain classes constructed with their ports."""

import logging
from decimal import Decimal

from chargebacks.application.catalog import PaymentCatalog
from chargebacks.application.dto import CandidateView, ComplaintView, LoadedFiles, StartupReport
from chargebacks.application.errors import (
    InvalidInputError,
    NetworkRefusedError,
    UnknownComplaintError,
)
from chargebacks.application.ports import (
    CaseSession,
    CaseStore,
    ChargebackNetwork,
    Clock,
    NetworkAccepted,
    SpreadsheetSource,
)
from chargebacks.domain.case import Chargeback, ComplaintCase
from chargebacks.domain.complaint import Complaint
from chargebacks.domain.errors import AlreadyDecidedError, ChargebackRefusedError
from chargebacks.domain.money import Money
from chargebacks.domain.outcome import Outcome, WaitReason
from chargebacks.domain.payment import Payment
from chargebacks.domain.problems import Problem
from chargebacks.domain.rules import (
    WITHDRAWN,
    PaymentIndex,
    automatic_checks,
    check_payments,
    dedupe_complaints,
    default_manual_amount,
    manual_refusal,
    match_complaint,
    parse_cancel_comment,
    parse_complaint_row,
    parse_operator_amount,
    parse_payment_row,
    remaining_amount,
    shared_payments,
)

_log = logging.getLogger("chargebacks.app")


class PaymentStateRefusedError(ChargebackRefusedError):
    """A manual chargeback refused because of the payment's state (declined, refunded, nothing
    remains); the interface answers it as a state conflict, not as refused input."""


def _log_outcome(event: str, case: ComplaintCase) -> None:
    """One INFO line for an outcome; never the cardholder or the comment (INV-6)."""
    fields: dict[str, object] = {
        "complaint_id": case.complaint.complaint_id,
        "outcome": case.outcome.value,
    }
    if case.reasons:
        fields["reasons"] = "; ".join(reason.value for reason in case.reasons)
    if case.chargeback is not None:
        fields["transaction_id"] = case.chargeback.transaction_id
        fields["amount"] = case.chargeback.amount.amount
        fields["currency"] = case.chargeback.amount.currency
    _log.info(event, extra=fields)


def _log_network_refused(complaint_id: str, transaction_id: str, amount: Money, by: str) -> None:
    _log.warning(
        "network_refused",
        extra={
            "complaint_id": complaint_id,
            "transaction_id": transaction_id,
            "amount": amount.amount,
            "currency": amount.currency,
            "initiated_by": by,
        },
    )


class StartUp:
    """Read both sources, parse every row, process complaints in (received_time, row) order."""

    def __init__(
        self,
        payments: SpreadsheetSource,
        complaints: SpreadsheetSource,
        store: CaseStore,
        network: ChargebackNetwork,
        clock: Clock,
        catalog: PaymentCatalog,
    ) -> None:
        self._payments = payments
        self._complaints = complaints
        self._store = store
        self._network = network
        self._clock = clock
        self._catalog = catalog

    def run(self) -> StartupReport:
        """``load`` then ``process``."""
        return self.process(self.load())

    def load(self) -> LoadedFiles:
        """Read and check both files, fill the catalog; raises ``InvalidInputError`` with ALL
        problems found."""
        problems: list[Problem] = []
        payment_rows = self._read_payments(problems)
        complaint_rows, complaints = self._read_complaints(problems)
        problems.extend(check_payments(payment_rows))
        unique, duplicates, conflicts = dedupe_complaints(complaints)
        problems.extend(conflicts)
        if problems:
            raise InvalidInputError(problems)

        payments = [payment for _, payment in payment_rows]
        self._catalog.load(payments)
        _log.info(
            "files_loaded", extra={"payments": len(payments), "complaint_rows": complaint_rows}
        )
        return LoadedFiles(
            unique, duplicates, PaymentIndex(payments), len(payments), complaint_rows
        )

    def process(self, loaded: LoadedFiles) -> StartupReport:
        """Process the complaints in (received_time, row) order, one ``store.atomic()`` each."""
        report = self._process(loaded.unique, loaded.duplicates, loaded.index)
        return StartupReport(
            payments=loaded.payments,
            complaint_rows=loaded.complaint_rows,
            auto=report[Outcome.AUTO_CHARGEBACK],
            waiting=report[Outcome.WAITING],
            withdrawn=report[Outcome.CLOSED_WITHDRAWN],
            duplicates=report[Outcome.DUPLICATE_ROW],
        )

    def _read_payments(self, problems: list[Problem]) -> list[tuple[int, Payment]]:
        sheet = self._payments.read()
        if isinstance(sheet, list):
            problems.extend(sheet)
            return []
        rows: list[tuple[int, Payment]] = []
        for row_no, cells in sheet.rows:
            parsed = parse_payment_row(cells, row_no)
            if isinstance(parsed, list):
                problems.extend(parsed)
            else:
                rows.append((row_no, parsed))
        return rows

    def _read_complaints(self, problems: list[Problem]) -> tuple[int, list[Complaint]]:
        sheet = self._complaints.read()
        if isinstance(sheet, list):
            problems.extend(sheet)
            return 0, []
        complaints: list[Complaint] = []
        for row_no, cells in sheet.rows:
            parsed = parse_complaint_row(cells, row_no)
            if isinstance(parsed, list):
                problems.extend(parsed)
            else:
                complaints.append(parsed)
        return len(sheet.rows), complaints

    def _process(
        self, unique: list[Complaint], duplicates: list[Complaint], index: PaymentIndex
    ) -> dict[Outcome, int]:
        matches = {
            c.complaint_id: match_complaint(c, index) for c in unique if c.reason != WITHDRAWN
        }
        shared = shared_payments(
            [
                (c, match.matched)
                for c in unique
                if (match := matches.get(c.complaint_id)) is not None and match.matched is not None
            ]
        )
        counts = dict.fromkeys(Outcome, 0)
        for c in sorted(unique, key=lambda c: (c.received_time, c.row)):
            with self._store.atomic() as session:
                match = matches.get(c.complaint_id)
                if match is None:
                    case = self._closed(c, Outcome.CLOSED_WITHDRAWN)
                else:
                    reasons = list(match.reasons)
                    if match.matched is not None:
                        reasons.extend(automatic_checks(c, match.matched))
                        if match.matched.transaction_id in shared:
                            reasons.append(WaitReason.SEVERAL_COMPLAINTS)
                    candidates = tuple(p.transaction_id for p in match.candidates)
                    case = ComplaintCase(
                        c, Outcome.WAITING, tuple(reasons), candidates, None, None, None
                    )
                    if match.matched is not None and not reasons:
                        case = self._charge_automatically(session, case, match.matched)
                session.save(case)
                counts[case.outcome] += 1
                _log_outcome("complaint_processed", case)
        for c in duplicates:
            with self._store.atomic() as session:
                case = self._closed(c, Outcome.DUPLICATE_ROW)
                session.save(case)
                counts[case.outcome] += 1
                _log_outcome("complaint_processed", case)
        return counts

    def _closed(self, c: Complaint, outcome: Outcome) -> ComplaintCase:
        return ComplaintCase(c, outcome, (), (), None, None, self._clock.now())

    def _charge_automatically(
        self, session: CaseSession, case: ComplaintCase, payment: Payment
    ) -> ComplaintCase:
        """Ask the network for the full disputed amount (INV-5 already checked, INV-3 here)."""
        c = case.complaint
        result = self._network.initiate(payment.transaction_id, c.disputed)
        if not isinstance(result, NetworkAccepted):
            _log_network_refused(c.complaint_id, payment.transaction_id, c.disputed, "system")
            return case.refused_by_network()
        chargeback = Chargeback(
            result.reference,
            c.complaint_id,
            payment.transaction_id,
            c.disputed,
            "system",
            self._clock.now(),
        )
        session.add_chargeback(chargeback)
        return case.with_chargeback(chargeback, Outcome.AUTO_CHARGEBACK)


def _candidate_view(
    session: CaseSession, catalog: PaymentCatalog, complaint: Complaint, transaction_id: str
) -> CandidateView | None:
    payment = catalog.get(transaction_id)
    if payment is None:
        return None
    remaining = remaining_amount(payment, session.initiated_total(transaction_id))
    return CandidateView(
        payment,
        remaining,
        default_manual_amount(complaint, payment, remaining),
        manual_refusal(payment, remaining),
    )


class ViewComplaint:
    """Build the complaint page data."""

    def __init__(self, store: CaseStore, catalog: PaymentCatalog) -> None:
        self._store = store
        self._catalog = catalog

    def get(self, complaint_id: str) -> ComplaintView | None:
        """The view, or ``None`` when the complaint is unknown."""
        with self._store.atomic() as session:
            case = session.get(complaint_id)
            if case is None:
                return None
            views = (
                _candidate_view(session, self._catalog, case.complaint, tid)
                for tid in case.candidates
            )
            return ComplaintView(case, tuple(v for v in views if v is not None))


class InitiateChargeback:
    """Operator-initiated chargeback, in one ``store.atomic()``."""

    def __init__(
        self, store: CaseStore, network: ChargebackNetwork, clock: Clock, catalog: PaymentCatalog
    ) -> None:
        self._store = store
        self._network = network
        self._clock = clock
        self._catalog = catalog

    def run(self, complaint_id: str, transaction_id: str | None, amount_text: str) -> Chargeback:
        """Raises UnknownComplaintError, AlreadyDecidedError, ChargebackRefusedError (also
        PaymentStateRefusedError), NetworkRefusedError."""
        with self._store.atomic() as session:
            case = session.get(complaint_id)
            if case is None:
                raise UnknownComplaintError(complaint_id)
            if case.outcome is not Outcome.WAITING:
                raise AlreadyDecidedError(case.outcome)
            payment = self._chosen_candidate(case, transaction_id)
            # The state of the payment as the files left it: the conflict a request cannot fix.
            state = manual_refusal(payment, remaining_amount(payment, Decimal(0)))
            if state is not None:
                raise PaymentStateRefusedError(state)
            remaining = remaining_amount(payment, session.initiated_total(payment.transaction_id))
            amount = Money(parse_operator_amount(amount_text, remaining), remaining.currency)
            result = self._network.initiate(payment.transaction_id, amount)
            if not isinstance(result, NetworkAccepted):
                session.save(case.refused_by_network())
                _log_network_refused(complaint_id, payment.transaction_id, amount, "operator")
                raise NetworkRefusedError(WaitReason.NETWORK_REFUSED.value)
            chargeback = Chargeback(
                result.reference,
                complaint_id,
                payment.transaction_id,
                amount,
                "operator",
                self._clock.now(),
            )
            session.add_chargeback(chargeback)
            decided = case.with_chargeback(chargeback, Outcome.MANUAL_CHARGEBACK)
            session.save(decided)
            _log_outcome("decision", decided)
            return chargeback

    def _chosen_candidate(self, case: ComplaintCase, transaction_id: str | None) -> Payment:
        if not transaction_id:
            raise ChargebackRefusedError("choose a payment")
        payment = self._catalog.get(transaction_id)
        if payment is None or transaction_id not in case.candidates:
            raise ChargebackRefusedError("the payment is not a candidate of this complaint")
        return payment


class CancelComplaint:
    """Operator cancels a waiting complaint with a comment."""

    def __init__(self, store: CaseStore, clock: Clock) -> None:
        self._store = store
        self._clock = clock

    def run(self, complaint_id: str, comment: str) -> ComplaintCase:
        """Raises UnknownComplaintError, CommentRefusedError, AlreadyDecidedError."""
        text = parse_cancel_comment(comment)
        with self._store.atomic() as session:
            case = session.get(complaint_id)
            if case is None:
                raise UnknownComplaintError(complaint_id)
            cancelled = case.cancelled(text, self._clock.now())
            session.save(cancelled)
            _log_outcome("decision", cancelled)
            return cancelled


class ListComplaints:
    """The two tabs."""

    def __init__(self, store: CaseStore) -> None:
        self._store = store

    def waiting(self) -> list[ComplaintCase]:
        """Waiting cases, oldest received first."""
        with self._store.atomic() as session:
            return session.waiting()

    def processed(self) -> list[ComplaintCase]:
        """Decided cases, most recent outcome first."""
        with self._store.atomic() as session:
            return session.processed()

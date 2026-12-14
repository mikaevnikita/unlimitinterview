"""Errors the use cases raise toward the interface (domain errors pass through)."""

from chargebacks.domain.problems import Problem


class InvalidInputError(Exception):
    """Start-up input was refused; ``problems`` lists every problem found."""

    def __init__(self, problems: list[Problem]) -> None:
        super().__init__(f"{len(problems)} input problems")
        self.problems = problems


class UnknownComplaintError(Exception):
    """No complaint has this id."""

    def __init__(self, complaint_id: str) -> None:
        super().__init__(complaint_id)
        self.complaint_id = complaint_id


class NetworkRefusedError(Exception):
    """The network refused the chargeback; the case keeps ``WAITING`` with ``NETWORK_REFUSED``."""

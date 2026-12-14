"""Errors of the domain."""

from chargebacks.domain.outcome import Outcome


class DomainError(Exception):
    """A business rule refused an operation.

    Every domain error carries a message meant for the operator; it never contains internals
    (stack traces, file paths) and never personal data.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AlreadyDecidedError(DomainError):
    """The complaint is no longer ``WAITING`` (INV-2); ``outcome`` is its current outcome."""

    def __init__(self, outcome: Outcome) -> None:
        super().__init__(outcome.value)
        self.outcome = outcome


class ChargebackRefusedError(DomainError):
    """A manual chargeback was refused; ``message`` says why (format, above remaining, ...)."""


class CommentRefusedError(DomainError):
    """A cancel comment was refused; ``message`` says why (empty, too long, ...)."""


class CurrencyMismatchError(DomainError):
    """Two money values of different currencies were combined."""

    def __init__(self, message: str = "currencies differ") -> None:
        super().__init__(message)

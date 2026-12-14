"""Skeleton test: the domain error carries its operator message."""

from chargebacks.domain.errors import DomainError


def test_domain_error_carries_its_message() -> None:
    error = DomainError("payment was declined")
    assert error.message == "payment was declined"
    assert str(error) == "payment was declined"

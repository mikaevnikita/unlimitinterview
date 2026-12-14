"""Configuration from environment variables."""

import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

_DEFAULT_REFUSAL_PERCENT = "10"
_DEFAULT_SEED = "20261214"


class SettingsError(ValueError):
    """A required variable is missing or a value is invalid; the message names the variable."""


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if value == "":
        raise SettingsError(f"{name} is required")
    return value


def _refusal_percent() -> Decimal:
    text = os.environ.get("NETWORK_REFUSAL_PERCENT", _DEFAULT_REFUSAL_PERCENT).strip()
    try:
        value = Decimal(text)
    except InvalidOperation:
        value = Decimal("NaN")
    if not value.is_finite() or not Decimal(0) <= value <= Decimal(100):
        raise SettingsError("NETWORK_REFUSAL_PERCENT must be a number from 0 to 100")
    return value


def _seed() -> int:
    try:
        return int(os.environ.get("NETWORK_SEED", _DEFAULT_SEED).strip())
    except ValueError:
        raise SettingsError("NETWORK_SEED must be an integer") from None


@dataclass(frozen=True, slots=True)
class Settings:
    """Service settings."""

    payments_file: Path
    complaints_file: Path
    network_refusal_percent: Decimal
    network_seed: int

    @classmethod
    def from_env(cls) -> "Settings":
        """Read ``PAYMENTS_FILE`` and ``COMPLAINTS_FILE`` (required, no default),
        ``NETWORK_REFUSAL_PERCENT`` (default 10, number 0-100) and ``NETWORK_SEED`` (default
        20261214, integer). An invalid value refuses start, naming the variable."""
        return cls(
            Path(_required("PAYMENTS_FILE")),
            Path(_required("COMPLAINTS_FILE")),
            _refusal_percent(),
            _seed(),
        )

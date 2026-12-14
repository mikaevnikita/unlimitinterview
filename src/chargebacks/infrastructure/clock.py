"""System clock."""

from datetime import UTC, datetime


class SystemClock:
    """Current UTC time."""

    def now(self) -> datetime:
        """Timezone-aware UTC now."""
        return datetime.now(UTC)

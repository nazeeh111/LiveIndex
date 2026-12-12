"""North pier station. All sample timestamps are in UTC."""

from datetime import datetime

DRIFT_LIMIT = 8


def clock_drift(reference: datetime, reported: datetime) -> float:
    """Return the signed clock drift in seconds."""
    return (reported - reference).total_seconds()


def needs_sync(reference: datetime, reported: datetime) -> bool:
    return abs(clock_drift(reference, reported)) > DRIFT_LIMIT

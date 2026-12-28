import secrets
import time
from datetime import UTC, datetime

BASE32 = "abcdefghijklmnopqrstuvwxyz234567"
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
SHORT = {"page": "pg-", "claim": "clm-", "competency": "cmp-", "item": "itm-", "misconception": "mis-", "project": "prj-"}
LONG = {"attempt": "att-", "change": "chg-", "reassessment": "rea-", "run": "run-", "finding": "fnd-", "session": "ses-", "intervention": "int-", "schedule": "sch-", "trial": "tri-"}


def new_id(kind: str) -> str:
    if kind in SHORT:
        return SHORT[kind] + "".join(secrets.choice(BASE32) for _ in range(8))
    value = (time.time_ns() // 1_000_000) << 80 | secrets.randbits(80)  # ULID: sorts by time
    return LONG[kind] + "".join(CROCKFORD[value >> shift & 31] for shift in range(125, -1, -5))


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def precise() -> str:
    """For records whose order matters within one second."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

"""Only for tests: Python loads this file when its folder is in PYTHONPATH. It moves the clock of `brain`, which has no such setting itself."""
import os
from datetime import datetime, timedelta

if os.environ.get("TEST_HOURS"):
    from brain.core import ids

    class Moved(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat("2027-01-01T09:00:00+00:00") + timedelta(hours=float(os.environ["TEST_HOURS"])) + (datetime.now(tz) - datetime.fromisoformat(os.environ["TEST_START"]))
    ids.datetime = Moved

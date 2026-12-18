"""Study configuration. Every value here is PROVISIONAL pending supervisor and IRB review.

Change study parameters here (or via environment variables) rather than in code elsewhere,
so that the export's Run Metadata tab records exactly which parameters were used.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

SCHEMA_VERSION = "1.0.0"
CODEBOOK_VERSION = "0.1.0-provisional"

# Population
REFERENCE_DATE = date(2026, 3, 1)          # age is computed on this date
MIN_AGE = 18                                # inclusive
MAX_AGE = 23                                # inclusive
ROSTER_SNAPSHOT_DATE = date(2026, 2, 26)    # MLS club roster profiles are "static as of Feb. 26, 2026"
ROSTER_SNAPSHOT_URL = (
    "https://www.mlssoccer.com/news/"
    "major-league-soccer-unveils-club-roster-profiles-following-2026-roster-compliance"
)

# Observation window: 2026-03-01 .. 2026-07-31 inclusive, expressed as [start, end) in UTC.
WINDOW_FIRST_DAY = date(2026, 3, 1)
WINDOW_LAST_DAY = date(2026, 7, 31)


@dataclass(frozen=True)
class Window:
    tz_name: str
    start_utc: datetime   # inclusive
    end_utc: datetime     # exclusive

    def contains(self, ts_utc: datetime) -> bool:
        if ts_utc.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware")
        return self.start_utc <= ts_utc < self.end_utc

    def describe(self) -> str:
        return (f"{WINDOW_FIRST_DAY.isoformat()}..{WINDOW_LAST_DAY.isoformat()} inclusive in {self.tz_name}; "
                f"stored as [{self.start_utc.isoformat()}, {self.end_utc.isoformat()}) UTC")


def window_bounds(tz_name: str | None = None) -> Window:
    """Return the observation window as UTC bounds. Default timezone is UTC
    (upper bound 2026-08-01T00:00:00Z exclusive) unless the supervisor specifies another."""
    tz_name = tz_name or os.environ.get("STUDY_TIMEZONE", "UTC")
    tz = timezone.utc if tz_name.upper() == "UTC" else ZoneInfo(tz_name)
    start = datetime.combine(WINDOW_FIRST_DAY, time(0), tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(WINDOW_LAST_DAY + timedelta(days=1), time(0), tzinfo=tz).astimezone(timezone.utc)
    return Window(tz_name=tz_name, start_utc=start, end_utc=end)


def env_flag(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def db_path() -> str:
    return os.environ.get("MLSBRAND_DB_PATH", os.path.join("data", "study.sqlite"))


DEMO_DB_PATH = os.environ.get("MLSBRAND_DEMO_DB_PATH", os.path.join("data", "synthetic_demo.sqlite"))

# Business Discovery defaults (verified against Meta docs on 2026-12-18; re-verify before any live run)
GRAPH_HOST = "https://graph.facebook.com"
DEFAULT_GRAPH_API_VERSION = "v27.0"   # IG Media reference: "The latest version is: v27.0"

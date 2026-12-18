"""Age and eligibility logic. The system only *suggests*; the researcher decides."""
from __future__ import annotations

from datetime import date, datetime

from .config import MAX_AGE, MIN_AGE, REFERENCE_DATE, ROSTER_SNAPSHOT_DATE

OFF_ROSTER_TOKENS = ("off-roster", "off roster", "offroster")
REVIEW_TOKENS = ("loan", "transfer", "traded", "waived", "released", "season-ending", "sei", "unavailable")


def age_on(dob: date, on: date = REFERENCE_DATE) -> int:
    """Completed years on `on`. A player born 2002-03-01 is 24 on 2026-03-01;
    one born 2002-03-02 is still 23. Feb-29 birthdays age on Mar 1 in non-leap years."""
    years = on.year - dob.year
    if (on.month, on.day) < (dob.month, dob.day):
        years -= 1
    return years


def assess(player: dict) -> tuple[int | None, str, list[str]]:
    """Return (age_at_reference_date, auto_suggestion, flags) for a player record dict."""
    flags: list[str] = []
    dob = player.get("dob")
    if isinstance(dob, str) and dob:
        dob = date.fromisoformat(dob)
    age = age_on(dob) if dob else None

    if dob is None:
        flags.append("missing_dob")
    elif not player.get("dob_source_url"):
        flags.append("dob_source_missing")
    if not player.get("roster_source_url"):
        flags.append("roster_source_missing")

    category = (player.get("roster_category") or "").lower()
    if any(t in category for t in OFF_ROSTER_TOKENS):
        flags.append("off_roster_homegrown_not_first_team")
    if not category:
        flags.append("roster_category_missing")
    if player.get("on_roster_snapshot") in (None, ""):
        flags.append("snapshot_membership_unknown")

    notes = f"{category} {(player.get('transaction_notes') or '').lower()}"
    if any(t in notes for t in REVIEW_TOKENS):
        flags.append("transfer_loan_or_status_change_review")

    if not player.get("instagram_handle") or player.get("handle_verification_status") != "verified":
        flags.append("no_verified_instagram_handle")
    end = player.get("membership_end")
    if end:
        flags.append("membership_ended_check_window")
    if not player.get("membership_verified_through") and not end:
        flags.append("membership_not_verified_through_window")

    if age is not None and not (MIN_AGE <= age <= MAX_AGE):
        return age, "ineligible", flags + [f"age_{age}_outside_{MIN_AGE}_{MAX_AGE}"]
    if "off_roster_homegrown_not_first_team" in flags:
        return age, "ineligible", flags
    if player.get("on_roster_snapshot") in (0, "0", False):
        return age, "ineligible", flags + ["not_on_feb26_snapshot"]
    blocking = {"missing_dob", "dob_source_missing", "roster_source_missing", "snapshot_membership_unknown",
                "transfer_loan_or_status_change_review", "roster_category_missing"}
    if blocking.intersection(flags):
        return age, "needs_review", flags
    return age, "eligible", flags


def membership_status(post_ts_utc: datetime, player: dict) -> str:
    """'documented' only when the post date falls in a documented first-team membership interval.
    membership_start defaults to the Feb-26 snapshot date for snapshot players; the open end is
    covered only up to `membership_verified_through`."""
    d = post_ts_utc.date()
    start = player.get("membership_start")
    start = date.fromisoformat(start) if isinstance(start, str) and start else start
    if start is None and player.get("on_roster_snapshot") in (1, "1", True):
        start = ROSTER_SNAPSHOT_DATE
    if start is None:
        return "unknown"
    if d < start:
        return "outside_membership"
    end = player.get("membership_end")
    end = date.fromisoformat(end) if isinstance(end, str) and end else end
    if end is not None:
        return "documented" if d < end else "outside_membership"
    vt = player.get("membership_verified_through")
    vt = date.fromisoformat(vt) if isinstance(vt, str) and vt else vt
    if vt is not None and d <= vt:
        return "documented"
    return "unknown"

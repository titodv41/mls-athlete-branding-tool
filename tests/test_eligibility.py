from datetime import date, datetime, timezone

import pytest

from mlsbrand.eligibility import age_on, assess, membership_status


@pytest.mark.parametrize("dob,expected", [
    (date(2002, 3, 1), 24),   # 24th birthday on the reference date -> 24 (ineligible)
    (date(2002, 3, 2), 23),   # one day younger -> 23 (eligible, upper bound inclusive)
    (date(2008, 3, 1), 18),   # 18th birthday on the reference date -> eligible
    (date(2008, 3, 2), 17),
    (date(2004, 2, 29), 22),  # leap-day birthday ages on Mar 1 in a non-leap year
])
def test_age_at_march_1(dob, expected):
    assert age_on(dob, date(2026, 3, 1)) == expected


def base(**kw):
    p = {"dob": "2004-05-10", "dob_source_url": "u", "roster_source_url": "u", "roster_category": "Senior",
         "on_roster_snapshot": 1, "membership_verified_through": "2026-07-31", "instagram_handle": "h",
         "handle_verification_status": "verified"}
    p.update(kw)
    return p


def test_assess_eligible_and_boundaries():
    assert assess(base())[1] == "eligible"
    assert assess(base(dob="2002-03-01"))[1] == "ineligible"
    assert assess(base(dob="2008-03-01"))[1] == "eligible"


def test_off_roster_homegrown_not_silently_included():
    age, auto, flags = assess(base(roster_category="Off-roster Homegrown"))
    assert auto == "ineligible" and "off_roster_homegrown_not_first_team" in flags


def test_loan_and_missing_dob_need_review():
    assert assess(base(transaction_notes="loaned to another club"))[1] == "needs_review"
    age, auto, flags = assess(base(dob=None))
    assert age is None and auto == "needs_review" and "missing_dob" in flags
    assert assess(base(dob_source_url=None))[1] == "needs_review"


def test_membership_status_intervals():
    ts = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    p = base(membership_start="2026-02-26", membership_end="2026-05-15", membership_verified_through=None)
    assert membership_status(ts("2026-05-14T23:00:00"), p) == "documented"
    assert membership_status(ts("2026-05-15T00:00:00"), p) == "outside_membership"
    p2 = base(membership_verified_through="2026-06-30")
    assert membership_status(ts("2026-06-30T12:00:00"), p2) == "documented"
    assert membership_status(ts("2026-07-01T00:00:00"), p2) == "unknown"
    assert membership_status(ts("2026-03-10T00:00:00"), base(on_roster_snapshot=None, membership_start=None)) == "unknown"

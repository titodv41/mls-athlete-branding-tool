from mlsbrand.players import mark_reviewed, update_player
from tests.conftest import add_player


def test_handle_not_guessed_and_verified_needs_source(conn):
    add_player(conn, "U1", None, status="unverified", handle_verification_source=None)
    errs = update_player(conn, "U1", {"instagram_handle": "new_handle", "handle_verification_status": "verified"})
    assert errs and "verification source" in errs[0]
    assert update_player(conn, "U1", {"instagram_handle": "bad handle!"})
    assert update_player(conn, "U1", {"instagram_handle": "@New_Handle", "handle_verification_status": "verified",
                                      "handle_verification_source": "https://example.org/club-page"}) == []
    assert conn.execute("SELECT instagram_handle FROM players WHERE player_id='U1'").fetchone()[0] == "new_handle"


def test_decision_requires_reason_and_membership_edit_updates_posts(demo_conn):
    assert update_player(demo_conn, "SYN-P10", {"eligibility_decision": "eligible"})
    assert update_player(demo_conn, "SYN-P10", {"membership_verified_through": "2026-07-31",
                                                "eligibility_decision": "ineligible", "eligibility_reason": "age 24"}) == []
    st = demo_conn.execute("SELECT membership_status FROM posts WHERE canonical_key='instagram:zzSYN_0011'").fetchone()[0]
    assert st == "documented"


def test_mark_reviewed(demo_conn):
    mark_reviewed(demo_conn, "instagram:zzSYN_0001", "rev1")
    r = demo_conn.execute("SELECT review_status, reviewed_by FROM posts WHERE canonical_key='instagram:zzSYN_0001'").fetchone()
    assert tuple(r) == ("reviewed", "rev1")

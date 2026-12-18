from pathlib import Path

import pytest

from mlsbrand import importer
from mlsbrand.db import connect, set_meta

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures"


@pytest.fixture
def conn():
    c = connect(":memory:")
    yield c
    c.close()


@pytest.fixture
def demo_conn():
    """In-memory synthetic DB loaded with SYNTHETIC fixtures."""
    c = connect(":memory:")
    set_meta(c, "database_kind", "synthetic_demo")
    importer.commit(c, importer.preview_file(c, "players", FIX / "SYNTHETIC_players.csv"), "SYNTHETIC test fixture")
    importer.commit(c, importer.preview_file(c, "posts", FIX / "SYNTHETIC_posts.csv"), "SYNTHETIC test fixture")
    yield c
    c.close()


def add_player(conn, pid="T1", handle="test_handle", dob="2004-01-01", status="verified", **kw):
    from mlsbrand.db import utcnow
    from mlsbrand.importer import upsert_player
    vals = {"player_id": pid, "full_name": f"SYNTHETIC {pid}", "dob": dob, "roster_category": "Senior",
            "on_roster_snapshot": 1, "membership_verified_through": "2026-07-31", "roster_source_url": "https://example.org/r",
            "dob_source_url": "https://example.org/d", "instagram_handle": handle, "handle_verification_status": status,
            "handle_verification_source": "https://example.org/h", **kw}
    upsert_player(conn, vals, None, utcnow())
    conn.commit()

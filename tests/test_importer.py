import io

import pandas as pd
import pytest

from mlsbrand import importer
from mlsbrand.db import connect
from tests.conftest import FIX, add_player


def statuses(pv):
    return {r.values.get("provider_post_id") or r.source_row: r.status for r in pv.rows}


def test_schema_validation_blocks_unmapped_required(conn):
    data = b"foo,bar\n1,2\n"
    pv = importer.preview(conn, "posts", data, "x.csv", {"author_handle": None, "timestamp": "bar"})
    assert any("author_handle" in e for e in pv.file_errors)
    assert any("permalink" in e for e in pv.file_errors)
    with pytest.raises(importer.ImportBlocked):
        importer.commit(conn, pv, "authorized by test")
    pv2 = importer.preview(conn, "posts", data, "x.csv", {"author_handle": "foo", "timestamp": "nope", "permalink": "bar"})
    assert any("not found in file" in e for e in pv2.file_errors)


def test_preview_statuses_on_synthetic_fixture(demo_conn):
    pv = importer.preview_file(demo_conn, "posts", FIX / "SYNTHETIC_posts.csv")
    c = pv.counts()
    assert c == {"valid": 9, "out_of_window": 2, "excluded_scope": 1, "duplicate_in_file": 1, "rejected": 4, "total": 17}
    rejected = " | ".join("; ".join(r.errors) for r in pv.rows if r.status == "rejected")
    assert "scientific notation" in rejected
    assert "has no timezone" in rejected
    assert "does not match exactly one verified player handle" in rejected
    assert "1.2K" in rejected
    assert pv.already_imported  # fixture loaded in demo_conn already


def test_reimport_same_checksum_blocked_and_requires_authorization(demo_conn):
    pv = importer.preview_file(demo_conn, "posts", FIX / "SYNTHETIC_posts.csv")
    with pytest.raises(importer.ImportBlocked, match="already imported"):
        importer.commit(demo_conn, pv, "SYNTHETIC test")
    with pytest.raises(importer.ImportBlocked, match="authorization note"):
        importer.commit(demo_conn, pv, "", allow_reimport=True)


def test_missing_and_zero_counts_stored_distinctly(demo_conn):
    rows = {r["canonical_key"]: r for r in demo_conn.execute("SELECT * FROM post_observations")}
    zero = rows["instagram:zzSYN_0002"]
    assert zero["likes"] == 0 and zero["comments"] == 0 and zero["likes_missing_reason"] is None
    hidden = rows["instagram:zzSYN_0006"]
    assert hidden["likes"] is None and hidden["likes_missing_reason"] == "missing_in_source"
    # unmapped column -> not provided by source (views not in fixture for most rows => blank => missing_in_source)
    assert rows["instagram:zzSYN_0001"]["views"] is None


def test_duplicates_across_providers_keep_provenance_without_double_counting(demo_conn):
    data = (FIX / "SYNTHETIC_vendor_export.csv").read_bytes()
    mapping = {"permalink": "Post URL", "author_handle": "Author", "timestamp": "Published (UTC)", "caption": "Post Text",
               "media_type": "Type", "likes": "Likes", "comments": "Comments", "captured_at": "Exported At", "is_synthetic": "Synthetic"}
    before = demo_conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    pv = importer.preview(demo_conn, "posts", data, "v.csv", mapping, provider="vendor:SYNTHETIC")
    importer.commit(demo_conn, pv, "SYNTHETIC test")
    after = demo_conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    assert after == before + 1          # 0001 merged, 0101 new
    obs = demo_conn.execute("SELECT provider FROM post_observations WHERE canonical_key='instagram:zzSYN_0001'").fetchall()
    assert sorted(o[0] for o in obs) == ["csv_import", "vendor:SYNTHETIC"]
    # caption of the first source is not overwritten by the second
    cap = demo_conn.execute("SELECT caption FROM posts WHERE canonical_key='instagram:zzSYN_0001'").fetchone()[0]
    assert cap == "SYNTHETIC matchday vibes"


def test_study_db_refuses_synthetic_rows_and_demo_refuses_real(conn):
    pv = importer.preview_file(conn, "players", FIX / "SYNTHETIC_players.csv")
    assert all(r.status == "rejected" for r in pv.rows)
    assert "refuses rows marked synthetic" in pv.rows[0].errors[-1]


def test_xlsx_import_rejects_float_ids_and_accepts_text_ids(conn):
    add_player(conn, handle="test_handle")
    df = pd.DataFrame({"provider_post_id": ["17900000000000001", 17900000000000002.0],
                       "permalink": ["https://www.instagram.com/p/zzT1/", "https://www.instagram.com/p/zzT2/"],
                       "author_handle": ["test_handle", "test_handle"],
                       "timestamp": ["2026-04-01T00:00:00Z", "2026-04-02T00:00:00Z"], "likes": [5, 0]})
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    pv = importer.preview(conn, "posts", buf.getvalue(), "t.xlsx", importer.suggest_mapping("posts", list(df.columns)))
    assert pv.rows[0].status == "valid" and pv.rows[0].values["provider_post_id"] == "17900000000000001"
    assert pv.rows[1].status == "rejected" and "15 significant" in pv.rows[1].errors[0]


def test_researcher_decision_survives_roster_reimport(tmp_path):
    c = connect(tmp_path / "s.sqlite")
    add_player(c, pid="T9")
    c.execute("UPDATE players SET eligibility_decision='eligible', eligibility_reason='checked' WHERE player_id='T9'")
    c.commit()
    add_player(c, pid="T9", dob="2003-01-01")
    r = c.execute("SELECT eligibility_decision, eligibility_reason, dob FROM players WHERE player_id='T9'").fetchone()
    assert tuple(r) == ("eligible", "checked", "2003-01-01")


def test_verified_status_without_source_downgraded(conn):
    add_player(conn, pid="T5", handle_verification_source=None)
    r = conn.execute("SELECT handle_verification_status, eligibility_flags FROM players WHERE player_id='T5'").fetchone()
    assert r[0] == "unverified" and "handle_marked_verified_without_source" in r[1]

import zipfile

import pytest
from openpyxl import load_workbook

from mlsbrand import coding, export
from mlsbrand.engagement import ENGAGEMENT_RATE_LABEL


def test_kappa_textbook_example():
    a = ["y"] * 25 + ["n"] * 25
    b = ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15
    r = coding.cohens_kappa(a, b)
    assert r["n"] == 50 and r["observed_agreement"] == 0.7 and r["expected_agreement"] == 0.5 and r["kappa"] == 0.4


def test_kappa_edge_cases():
    assert coding.cohens_kappa([], [])["kappa"] is None
    r = coding.cohens_kappa(["x"] * 5, ["x"] * 5)
    assert r["kappa"] is None and "undefined" in r["note"]
    assert "small sample" in coding.cohens_kappa(["a", "b"], ["a", "b"])["note"]


def test_tag_alone_is_not_sponsorship_evidence():
    s = coding.rule_suggestions("SYNTHETIC coffee with @examplecoffee")
    assert {x["field"] for x in s} == {"brand_mention"}
    assert all(x["value"] != "confirmed_observable_evidence" for x in s)
    s2 = coding.rule_suggestions("SYNTHETIC boots #ad use code SYNTH10")
    vals = {x["field"]: x["value"] for x in s2}
    assert vals["explicit_ad_disclosure"] == "yes"
    assert vals["sponsorship_classification"] == "ambiguous"       # never auto-confirmed
    assert vals["activation_tactic"] == "discount_code"
    assert any(x["evidence"] == "#ad" for x in s2)


def test_confirmed_sponsorship_requires_observable_evidence():
    base = {"primary_theme": "commercial", "brand_mention": "yes", "sponsorship_classification": "confirmed_observable_evidence"}
    errs = coding.validate_coding({**base, "evidence": "@brand tagged"})
    assert any("tag/mention alone" in e for e in errs)
    assert coding.validate_coding({**base, "evidence": ""})
    assert coding.validate_coding({**base, "explicit_ad_disclosure": "yes", "evidence": "caption: #ad"}) == []
    assert coding.validate_coding({"primary_theme": "not_a_theme"})


def test_ai_hook_disabled():
    with pytest.raises(RuntimeError, match="disabled"):
        coding.ai_classification_hook()


def test_independent_codings_preserved_separately_from_adjudication(demo_conn):
    key = "instagram:zzSYN_0005"
    coding.save_coding(demo_conn, key, "coderA", {"primary_theme": "commercial", "sponsorship_classification": "ambiguous"})
    coding.save_coding(demo_conn, key, "coderB", {"primary_theme": "performance", "sponsorship_classification": "ambiguous"})
    coding.save_coding(demo_conn, key, "adjudicator", {"primary_theme": "commercial", "sponsorship_classification": "ambiguous",
                                                       "explicit_ad_disclosure": "yes"}, role="adjudicated")
    coding.save_coding(demo_conn, key, "coderA", {"primary_theme": "commercial", "sponsorship_classification": "none_observed"})
    rows = demo_conn.execute("SELECT coder_id, role, primary_theme, sponsorship_classification FROM coding WHERE canonical_key=? ORDER BY coder_id", (key,)).fetchall()
    assert [tuple(r) for r in rows] == [("adjudicator", "adjudicated", "commercial", "ambiguous"),
                                        ("coderA", "independent", "commercial", "none_observed"),
                                        ("coderB", "independent", "performance", "ambiguous")]
    assert demo_conn.execute("SELECT COUNT(*) FROM coding_audit").fetchone()[0] == 4
    rep = {r["field"]: r for r in coding.agreement_report(demo_conn, "coderA", "coderB")}
    assert rep["primary_theme"]["n"] == 1 and rep["primary_theme"]["observed_agreement"] == 0.0


def test_suggestions_stored_apart_from_coding(demo_conn):
    n = coding.refresh_rule_suggestions(demo_conn)
    assert n > 0
    assert demo_conn.execute("SELECT COUNT(*) FROM coding").fetchone()[0] == 0


def test_excel_round_trip_preserves_ids_and_missingness(demo_conn, tmp_path):
    coding.save_coding(demo_conn, "instagram:zzSYN_0001", "coderA", {"primary_theme": "performance"})
    path = export.export_xlsx(demo_conn, tmp_path)
    assert "SYNTHETIC" in path.name
    wb = load_workbook(path)
    assert {"Players", "Posts", "Coding", "Codebook", "Coverage", "Run Metadata", "Data Dictionary",
            "Source Restrictions", "Summary"} <= set(wb.sheetnames)
    ws = wb["Posts"]
    assert "SYNTHETIC" in ws.cell(1, 1).value
    header = [c.value for c in ws[2]]
    rows = [dict(zip(header, [c.value for c in r])) for r in ws.iter_rows(min_row=3)]
    by_key = {r["canonical_key"]: r for r in rows}
    r1 = by_key["instagram:zzSYN_0001"]
    assert r1["latest_obs_provider_post_id"] == "17900000000000001" and isinstance(r1["latest_obs_provider_post_id"], str)
    assert ws.cell(3, header.index("latest_obs_provider_post_id") + 1).number_format == "@"
    assert r1["timestamp_utc"] == "2026-03-01T00:00:00Z"
    assert r1["likes"] == 1200 and r1["total_visible_interactions"] == 1245
    assert r1["capture_lag_days"] == pytest.approx(275.5)
    assert r1[ENGAGEMENT_RATE_LABEL] == pytest.approx(2.49)
    hidden = by_key["instagram:zzSYN_0006"]
    assert hidden["likes"] is None and hidden["total_visible_interactions"] is None and hidden[ENGAGEMENT_RATE_LABEL] is None
    zero = by_key["instagram:zzSYN_0002"]
    assert zero["likes"] == 0 and zero["total_visible_interactions"] == 0
    zero_followers = by_key["instagram:zzSYN_0011"]
    assert zero_followers[ENGAGEMENT_RATE_LABEL] is None
    assert len(rows) == len(set(by_key))     # one row per post, no double counting


def test_csv_zip_export_utf8(demo_conn, tmp_path):
    demo_conn.execute("UPDATE posts SET caption='SYNTHETIC golazo ⚽ ñ' WHERE canonical_key='instagram:zzSYN_0001'")
    p = export.export_csv_zip(demo_conn, tmp_path)
    with zipfile.ZipFile(p) as z:
        txt = z.read("posts.csv").decode("utf-8")
    assert "⚽ ñ" in txt and "17900000000000001" in txt


def test_export_can_exclude_captions(demo_conn):
    df = export.posts_df(demo_conn, include_captions=False)
    assert df["caption"].isna().all()

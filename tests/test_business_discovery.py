"""Business Discovery adapter against a mocked transport (no network, dummy token)."""
import json
from datetime import datetime, timezone

import httpx
import pytest

from mlsbrand.collection import CollectionBlocked, run_business_discovery
from mlsbrand.config import window_bounds
from mlsbrand.providers.business_discovery import (AuthError, BusinessDiscoveryClient, BusinessDiscoveryConfig, ConfigError,
                                                   live_gate_problems, redact)
from tests.conftest import add_player

TOKEN = "DUMMY_TEST_TOKEN_not_real_0123456789"


def media(i, ts, **kw):
    d = {"id": f"1790000000000{i:04d}", "caption": f"SYNTHETIC {i}", "timestamp": ts,
         "permalink": f"https://www.instagram.com/p/zzMOCK{i}/", "media_type": "IMAGE", "media_product_type": "FEED",
         "like_count": 10 * i, "comments_count": i}
    d.update(kw)
    return d


def page(items, after=None, first=True, followers=5000, media_count=None):
    bd = {"media": {"data": items, "paging": {"cursors": {"before": "B", **({"after": after} if after else {})}}}}
    if first:
        bd.update({"id": "999", "username": "mock_user", "followers_count": followers,
                   "media_count": media_count if media_count is not None else len(items)})
    return {"business_discovery": bd, "id": "123"}


class Router:
    """Serves scripted responses keyed by cursor seen in the fields param."""
    def __init__(self, script):
        self.script = script
        self.calls = []

    def __call__(self, request: httpx.Request):
        fields = request.url.params.get("fields")
        self.calls.append(fields)
        assert request.url.params.get("access_token") == TOKEN
        handler = self.script(fields, len(self.calls))
        status, body, headers = handler if len(handler) == 3 else (*handler, {})
        return httpx.Response(status, json=body, headers=headers)


def client(router, **cfg):
    c = BusinessDiscoveryConfig(ig_user_id="17841400000000000", access_token=TOKEN, min_interval_s=0, **cfg)
    sleeps = []
    cl = BusinessDiscoveryClient(c, http=httpx.Client(transport=httpx.MockTransport(router)), sleep=sleeps.append,
                                 clock=lambda: datetime(2026, 12, 18, 12, tzinfo=timezone.utc))
    cl.sleeps = sleeps
    return cl


W = window_bounds("UTC")


def test_full_pagination_filters_window_locally_and_uses_after_cursor():
    def script(fields, n):
        if ".after(" not in fields:
            assert "business_discovery.username(mock_user)" in fields and "followers_count" in fields
            return 200, page([media(1, "2026-08-01T00:00:00+0000"), media(2, "2026-07-31T23:59:59+0000")], after="CUR1", media_count=4)
        assert "media.after(CUR1)" in fields and "followers_count" not in fields
        return 200, page([media(3, "2026-03-01T00:00:00+0000"), media(4, "2026-02-28T23:59:59+0000")], first=False)
    r = client(Router(script)).fetch_account("mock_user", W)
    assert r.status == "ok" and r.coverage == "complete" and r.pages_retrieved == 2
    assert r.posts_returned == 4
    assert sorted(p["provider_post_id"] for p in r.in_window) == ["17900000000000002", "17900000000000003"]
    assert all(p["followers_snapshot"] == 5000 for p in r.in_window)


def test_repeated_cursor_detected_as_partial():
    def script(fields, n):
        return 200, page([media(n, "2026-04-01T00:00:00+0000")], after="SAME", first=".after(" not in fields)
    r = client(Router(script)).fetch_account("mock_user", W)
    assert r.coverage == "partial" and "repeated" in r.coverage_reason
    assert r.pages_retrieved == 2


def test_max_pages_bound_marks_partial():
    def script(fields, n):
        return 200, page([media(n, "2026-04-01T00:00:00+0000")], after=f"C{n}", first=".after(" not in fields)
    r = client(Router(script), max_pages=3).fetch_account("mock_user", W)
    assert r.coverage == "partial" and "max_pages" in r.coverage_reason and r.pages_retrieved == 3


def test_error_mid_pagination_keeps_earlier_pages_as_partial():
    def script(fields, n):
        if n == 1:
            return 200, page([media(1, "2026-04-01T00:00:00+0000")], after="C1")
        return 400, {"error": {"message": "Unsupported request", "code": 100, "type": "GraphMethodException"}}
    r = client(Router(script)).fetch_account("mock_user", W)
    assert r.status == "error" and r.coverage == "partial" and len(r.in_window) == 1


def test_handle_lookup_failure_is_not_accessible_not_no_posts():
    def script(fields, n):
        return 400, {"error": {"message": "Invalid user id", "code": 110, "type": "OAuthException"}}
    r = client(Router(script)).fetch_account("does_not_exist", W)
    assert r.status == "not_accessible" and r.coverage == "not_accessible" and "NOT 'no posts'" in r.coverage_reason


def test_zero_posts_is_no_posts_returned():
    r = client(Router(lambda f, n: (200, page([], media_count=0)))).fetch_account("mock_user", W)
    assert r.status == "no_posts_returned" and r.coverage == "complete"


def test_hidden_likes_not_zero_filled_and_media_count_gap_flagged():
    item = media(1, "2026-04-01T00:00:00+0000")
    del item["like_count"]
    r = client(Router(lambda f, n: (200, page([item], media_count=3)))).fetch_account("mock_user", W)
    rec = r.in_window[0]
    assert rec["likes"] is None and rec["likes_missing_reason"].startswith("not_returned_by_api")
    assert r.missing_fields["like_count"] == 1
    assert r.coverage == "partial" and "media_count" in r.coverage_reason


def test_unsupported_optional_field_dropped_and_documented():
    def script(fields, n):
        if "view_count" in fields:
            return 400, {"error": {"message": "(#100) Tried accessing nonexisting field (view_count)", "code": 100}}
        return 200, page([media(1, "2026-04-01T00:00:00+0000")])
    cl = client(Router(script))
    r = cl.fetch_account("mock_user", W)
    assert r.status == "ok" and cl.omitted_fields == ["view_count"]
    assert r.in_window[0]["views_missing_reason"] == "field_not_supported_for_api_version"


def test_rate_limit_bounded_backoff_then_success():
    def script(fields, n):
        if n <= 2:
            return 400, {"error": {"message": "Application request limit reached", "code": 4}}
        return 200, page([media(1, "2026-04-01T00:00:00+0000")])
    cl = client(Router(script))
    r = cl.fetch_account("mock_user", W)
    assert r.status == "ok" and cl.sleeps[:2] == [2.0, 4.0]


def test_rate_limit_exhausted_is_safe_stop():
    cl = client(Router(lambda f, n: (400, {"error": {"message": "limit", "code": 17}})), max_retries=2)
    r = cl.fetch_account("mock_user", W)
    assert r.status == "rate_limited" and r.coverage == "unknown" and len(cl.sleeps) == 2


def test_usage_header_stops_before_limit():
    hdr = {"x-app-usage": json.dumps({"call_count": 92, "total_time": 10, "total_cputime": 5})}
    r = client(Router(lambda f, n: (200, page([media(1, "2026-04-01T00:00:00+0000")], after="C1"), hdr))).fetch_account("mock_user", W)
    assert r.status == "rate_limited" and r.coverage == "partial" and r.pages_retrieved == 1


def test_invalid_token_raises_and_is_redacted():
    def script(fields, n):
        return 400, {"error": {"message": f"Error validating access token {TOKEN}", "code": 190, "type": "OAuthException"}}
    with pytest.raises(AuthError) as ei:
        client(Router(script)).fetch_account("mock_user", W)
    assert TOKEN not in str(ei.value) and "[REDACTED]" in str(ei.value)
    assert ei.value.result.status == "auth_error"


def test_missing_or_placeholder_token(monkeypatch):
    monkeypatch.delenv("META_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("META_IG_USER_ID", "17841400000000000")
    with pytest.raises(ConfigError, match="not set"):
        BusinessDiscoveryConfig.from_env()
    monkeypatch.setenv("META_ACCESS_TOKEN", "changeme")
    with pytest.raises(ConfigError, match="placeholder"):
        BusinessDiscoveryConfig.from_env()


def test_live_gate_blocks_without_approval(monkeypatch):
    monkeypatch.delenv("LIVE_COLLECTION_ENABLED", raising=False)
    monkeypatch.delenv("META_ACCESS_TOKEN", raising=False)
    probs = live_gate_problems(False, "")
    assert len(probs) >= 3


def test_config_repr_hides_token():
    c = BusinessDiscoveryConfig(ig_user_id="1", access_token=TOKEN)
    assert TOKEN not in repr(c)
    assert redact(f"https://x/?access_token={TOKEN}&a=1", None) == "https://x/?access_token=[REDACTED]&a=1"


def test_collection_run_records_coverage_and_aborts_on_auth(conn):
    add_player(conn, "A1", "mock_ok")
    add_player(conn, "A2", None, status="unverified")
    add_player(conn, "A3", "mock_badtoken")
    add_player(conn, "A4", "mock_after")

    def script(fields, n):
        if "mock_ok" in fields:
            return 200, page([media(1, "2026-04-01T00:00:00+0000"), media(2, "2025-01-01T00:00:00+0000")])
        return 400, {"error": {"message": "Error validating access token", "code": 190, "type": "OAuthException"}}
    with pytest.raises(CollectionBlocked):
        run_business_discovery(conn, client(Router(script)), ["A1"], "IRB-TEST", ui_confirmed=False)
    out = run_business_discovery(conn, client(Router(script)), ["A1", "A2", "A3", "A4"], "IRB-TEST", True, skip_gate=True)
    assert out["status"] == "aborted"
    cov = {r["handle"]: dict(r) for r in conn.execute("SELECT * FROM run_accounts")}
    assert cov["mock_ok"]["coverage"] == "complete" and cov["mock_ok"]["eligible_posts"] == 1 and cov["mock_ok"]["posts_returned"] == 2
    assert cov["<none:A2>"]["status"] == "skipped"
    assert cov["mock_badtoken"]["status"] == "auth_error"
    assert cov["mock_after"]["status"] == "not_attempted"
    assert conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 1    # out-of-window post not stored
    obs = conn.execute("SELECT provider_post_id, typeof(provider_post_id), captured_at_utc, observed_after_posting FROM post_observations").fetchone()
    assert obs[1] == "text" and obs[2] == "2026-12-18T12:00:00Z" and obs[3] == 1

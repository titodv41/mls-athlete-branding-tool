"""Meta Instagram Graph API — Business Discovery adapter (official API only).

Verified against Meta docs on 2026-12-18 (re-verify before any live run):
  * GET graph.facebook.com/{ig-user-id}?fields=business_discovery.username(<USERNAME>){...}
  * Facebook User token with instagram_basic, instagram_manage_insights, pages_read_engagement
    (+ ads_management or ads_read if the Page role comes via Business Manager). The IG Media
    reference lists only instagram_basic + pages_read_engagement; confirm with app review.
  * Target must be a Business or Creator account; age-gated accounts are not returned.
  * /media supports cursor pagination; responses carry before/after cursors but no next/previous
    URLs, so the next request must be built from the cursor. The `media.after(<cursor>)` field
    expansion form used here is the conventional Graph syntax but is NOT shown verbatim on the
    Business Discovery page — confirm it in the Postman workspace during the feasibility run.
  * like_count is omitted when the owner hides likes; owners can also hide comments/views.
  * view_count is available via Business Discovery (Reels views).
No scraping, no private-account workarounds, no inference of hidden counts.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

import httpx

from ..config import DEFAULT_GRAPH_API_VERSION, GRAPH_HOST, Window, env_flag
from ..parsing import ParseError, canonical_key, normalize_format, parse_timestamp

PROVIDER = "meta_business_discovery"
CORE_MEDIA_FIELDS = ["id", "caption", "timestamp", "permalink", "media_type", "like_count", "comments_count"]
OPTIONAL_MEDIA_FIELDS = ["media_product_type", "view_count"]
ACCOUNT_FIELDS = ["id", "username", "followers_count", "media_count"]
RATE_LIMIT_CODES = {4, 17, 32, 613}
AUTH_CODES = {102, 190}
PERMISSION_CODES = {10, 200}


class ConfigError(RuntimeError):
    pass


class GraphError(RuntimeError):
    def __init__(self, http_status: int, code: int | None, subcode: int | None, message: str, etype: str | None = None):
        self.http_status, self.code, self.subcode, self.etype = http_status, code, subcode, etype
        self.message = message
        super().__init__(f"HTTP {http_status} code={code} subcode={subcode}: {message}")

    @property
    def is_rate_limit(self) -> bool:
        return self.http_status == 429 or self.code in RATE_LIMIT_CODES or (self.code is not None and 80000 <= self.code < 80100)

    @property
    def is_auth(self) -> bool:
        return self.code in AUTH_CODES or self.etype == "OAuthException" and self.code in (None, 190)

    @property
    def is_permission(self) -> bool:
        return self.code in PERMISSION_CODES


class AuthError(GraphError):
    pass


class RateLimitExhausted(GraphError):
    pass


def redact(text: str, secret: str | None) -> str:
    text = re.sub(r"(access_token=)[^&\s\"']+", r"\1[REDACTED]", text)
    if secret:
        text = text.replace(secret, "[REDACTED]")
    return text


@dataclass
class BusinessDiscoveryConfig:
    ig_user_id: str
    access_token: str = field(repr=False)
    api_version: str = DEFAULT_GRAPH_API_VERSION
    host: str = GRAPH_HOST
    max_pages: int = 40
    page_limit: int | None = None          # media.limit(N) only if verified for the API version
    max_retries: int = 4
    backoff_base_s: float = 2.0
    backoff_max_s: float = 120.0
    min_interval_s: float = 1.0
    usage_stop_pct: float = 85.0
    timeout_s: float = 30.0

    @classmethod
    def from_env(cls) -> "BusinessDiscoveryConfig":
        token = os.environ.get("META_ACCESS_TOKEN", "").strip()
        ig_user = os.environ.get("META_IG_USER_ID", "").strip()
        problems = []
        if not token:
            problems.append("META_ACCESS_TOKEN is not set")
        elif token.lower() in {"changeme", "your_token_here", "xxx"} or len(token) < 20:
            problems.append("META_ACCESS_TOKEN looks like a placeholder or is malformed")
        if not ig_user:
            problems.append("META_IG_USER_ID (the researcher-authorized professional IG user ID) is not set")
        elif not ig_user.isdigit():
            problems.append("META_IG_USER_ID must be the numeric IG user ID")
        if problems:
            raise ConfigError("; ".join(problems))
        return cls(ig_user_id=ig_user, access_token=token,
                   api_version=os.environ.get("META_GRAPH_API_VERSION", DEFAULT_GRAPH_API_VERSION),
                   max_pages=int(os.environ.get("BD_MAX_PAGES", "40")))


def live_gate_problems(ui_confirmed: bool, approval_reference: str | None) -> list[str]:
    """All must pass before any live request is sent."""
    problems = []
    if not env_flag("LIVE_COLLECTION_ENABLED"):
        problems.append("LIVE_COLLECTION_ENABLED is not true in the environment (.env)")
    if not ui_confirmed:
        problems.append("researcher has not confirmed ethics approval and data permissions in this session")
    if not approval_reference or len(approval_reference.strip()) < 3:
        problems.append("no IRB/approval reference recorded")
    try:
        BusinessDiscoveryConfig.from_env()
    except ConfigError as exc:
        problems.append(str(exc))
    return problems


@dataclass
class AccountResult:
    handle: str
    status: str = "error"               # ok / no_posts_returned / not_accessible / auth_error / rate_limited / error
    coverage: str = "unknown"           # complete / partial / unknown / not_accessible
    coverage_reason: str = ""
    pages_retrieved: int = 0
    posts_returned: int = 0
    in_window: list[dict] = field(default_factory=list)
    followers_count: int | None = None
    followers_at: datetime | None = None
    media_count: int | None = None
    missing_fields: dict[str, int] = field(default_factory=dict)
    error_detail: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


class BusinessDiscoveryClient:
    def __init__(self, config: BusinessDiscoveryConfig, http: httpx.Client | None = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], datetime] = _now):
        self.cfg = config
        self.http = http or httpx.Client(timeout=config.timeout_s)
        self.sleep = sleep
        self.clock = clock
        self.media_fields = CORE_MEDIA_FIELDS + OPTIONAL_MEDIA_FIELDS
        self.omitted_fields: list[str] = []
        self.request_count = 0
        self._last_request = 0.0
        self.log: list[str] = []          # token-free log lines

    # ---- low level -------------------------------------------------------------------------
    def _url(self) -> str:
        return f"{self.cfg.host}/{self.cfg.api_version}/{self.cfg.ig_user_id}"

    def _parse_error(self, resp: httpx.Response) -> GraphError:
        try:
            err = resp.json().get("error", {})
        except (ValueError, json.JSONDecodeError):
            err = {}
        msg = redact(str(err.get("message") or resp.text[:300]), self.cfg.access_token)
        cls = GraphError
        ge = GraphError(resp.status_code, err.get("code"), err.get("error_subcode"), msg, err.get("type"))
        if ge.is_auth:
            cls = AuthError
        return cls(resp.status_code, err.get("code"), err.get("error_subcode"), msg, err.get("type"))

    def _usage_pct(self, resp: httpx.Response) -> float:
        pct = 0.0
        for h in ("x-app-usage", "x-business-use-case-usage", "x-ad-account-usage"):
            raw = resp.headers.get(h)
            if not raw:
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            items = [data] if isinstance(data, dict) and "call_count" in data else [
                x for v in (data.values() if isinstance(data, dict) else []) for x in (v if isinstance(v, list) else [v])]
            for it in items:
                for k in ("call_count", "total_time", "total_cputime"):
                    try:
                        pct = max(pct, float(it.get(k, 0)))
                    except (TypeError, ValueError, AttributeError):
                        pass
        return pct

    def get(self, fields: str) -> dict:
        """One Graph GET with bounded retries/backoff. Raises AuthError, RateLimitExhausted, GraphError."""
        attempt = 0
        while True:
            wait = self.cfg.min_interval_s - (time.monotonic() - self._last_request)
            if wait > 0 and self.request_count:
                self.sleep(wait)
            self._last_request = time.monotonic()
            self.request_count += 1
            try:
                resp = self.http.get(self._url(), params={"fields": fields, "access_token": self.cfg.access_token})
            except httpx.TransportError as exc:
                attempt += 1
                self.log.append(redact(f"transport error: {type(exc).__name__}", self.cfg.access_token))
                if attempt > self.cfg.max_retries:
                    raise GraphError(0, None, None, f"network failure after {attempt} attempts: {type(exc).__name__}") from None
                self.sleep(min(self.cfg.backoff_base_s * 2 ** (attempt - 1), self.cfg.backoff_max_s))
                continue
            if resp.status_code == 200:
                usage = self._usage_pct(resp)
                if usage >= self.cfg.usage_stop_pct:
                    self.log.append(f"usage header at {usage:.0f}% >= {self.cfg.usage_stop_pct:.0f}%; stopping after this page")
                    body = resp.json()
                    body["_usage_stop"] = usage
                    return body
                return resp.json()
            err = self._parse_error(resp)
            if isinstance(err, AuthError):
                raise err
            if err.is_rate_limit or resp.status_code >= 500:
                attempt += 1
                if attempt > self.cfg.max_retries:
                    if err.is_rate_limit:
                        raise RateLimitExhausted(err.http_status, err.code, err.subcode, err.message, err.etype)
                    raise err
                delay = min(self.cfg.backoff_base_s * 2 ** (attempt - 1), self.cfg.backoff_max_s)
                retry_after = resp.headers.get("retry-after")
                if retry_after and retry_after.isdigit():
                    delay = min(max(delay, float(retry_after)), self.cfg.backoff_max_s)
                self.log.append(f"retryable error code={err.code} http={err.http_status}; backoff {delay:.1f}s (attempt {attempt})")
                self.sleep(delay)
                continue
            raise err

    # ---- query construction ----------------------------------------------------------------
    def _media_expansion(self, after: str | None) -> str:
        mods = ""
        if self.cfg.page_limit:
            mods += f".limit({int(self.cfg.page_limit)})"
        if after:
            if not re.fullmatch(r"[A-Za-z0-9_\-=]+", after):
                raise GraphError(0, None, None, "cursor contains unexpected characters; refusing to build query")
            mods += f".after({after})"
        return f"media{mods}{{{','.join(self.media_fields)}}}"

    def build_fields(self, handle: str, after: str | None = None) -> str:
        acct = ",".join(ACCOUNT_FIELDS) + "," if after is None else ""
        return f"business_discovery.username({handle}){{{acct}{self._media_expansion(after)}}}"

    def _get_with_field_fallback(self, handle: str, after: str | None) -> dict:
        while True:
            try:
                return self.get(self.build_fields(handle, after))
            except GraphError as exc:
                if isinstance(exc, (AuthError, RateLimitExhausted)) or exc.code != 100:
                    raise
                dropped = next((f for f in OPTIONAL_MEDIA_FIELDS if f in self.media_fields and f in exc.message), None)
                if not dropped:
                    raise
                self.media_fields.remove(dropped)
                self.omitted_fields.append(dropped)
                self.log.append(f"field {dropped!r} rejected by API version {self.cfg.api_version}; retrying without it (documented omission)")

    # ---- account traversal -----------------------------------------------------------------
    def fetch_account(self, handle: str, window: Window) -> AccountResult:
        res = AccountResult(handle=handle, started_at=self.clock())
        after: str | None = None
        seen_cursors: set[str] = set()
        all_ids: set[str] = set()
        try:
            while True:
                if res.pages_retrieved >= self.cfg.max_pages:
                    res.status, res.coverage = "ok", "partial"
                    res.coverage_reason = f"stopped at max_pages={self.cfg.max_pages} before end of media edge"
                    break
                body = self._get_with_field_fallback(handle, after)
                fetched_at = self.clock()
                bd = body.get("business_discovery")
                if bd is None:
                    res.status, res.coverage = "not_accessible", "not_accessible"
                    res.coverage_reason = "response contained no business_discovery object"
                    break
                if after is None:
                    res.followers_count = bd.get("followers_count")
                    res.followers_at = fetched_at
                    res.media_count = bd.get("media_count")
                media = bd.get("media") or {}
                data = media.get("data") or []
                res.pages_retrieved += 1
                for item in data:
                    mid = str(item.get("id", ""))
                    if mid in all_ids:
                        continue   # duplicate within the same traversal
                    all_ids.add(mid)
                    res.posts_returned += 1
                    for f in CORE_MEDIA_FIELDS + OPTIONAL_MEDIA_FIELDS:
                        if f not in item:
                            res.missing_fields[f] = res.missing_fields.get(f, 0) + 1
                    rec = self._normalize(item, handle, fetched_at, res)
                    if rec and window.contains(rec["timestamp"]):
                        res.in_window.append(rec)
                if body.get("_usage_stop") is not None:
                    res.status, res.coverage = "rate_limited", "partial"
                    res.coverage_reason = f"stopped: platform usage header at {body['_usage_stop']:.0f}%"
                    break
                nxt = (media.get("paging") or {}).get("cursors", {}).get("after")
                if not data or not nxt:
                    res.status = "ok" if res.posts_returned else "no_posts_returned"
                    res.coverage = "complete"
                    res.coverage_reason = "pagination reached end of media edge (complete relative to API-visible media only)"
                    if res.media_count is not None and res.posts_returned < res.media_count:
                        res.coverage = "partial"
                        res.coverage_reason = (f"end of pagination but API returned {res.posts_returned} of media_count="
                                               f"{res.media_count}; some media not exposed by the API")
                    break
                if nxt in seen_cursors:
                    res.status, res.coverage = "ok", "partial"
                    res.coverage_reason = "repeated pagination cursor detected; stopped to avoid a loop"
                    break
                seen_cursors.add(nxt)
                after = nxt
        except AuthError as exc:
            res.status, res.coverage = "auth_error", "unknown" if not res.pages_retrieved else "partial"
            res.error_detail = redact(str(exc), self.cfg.access_token)
            res.finished_at = self.clock()
            exc.result = res
            raise
        except RateLimitExhausted as exc:
            res.status = "rate_limited"
            res.coverage = "partial" if res.pages_retrieved else "unknown"
            res.coverage_reason = "rate limit persisted after bounded retries"
            res.error_detail = redact(str(exc), self.cfg.access_token)
        except GraphError as exc:
            res.error_detail = redact(str(exc), self.cfg.access_token)
            if res.pages_retrieved == 0:
                res.status, res.coverage = "not_accessible", "not_accessible"
                res.coverage_reason = ("account lookup failed (handle not found, not a Business/Creator account, "
                                       "age-gated, or permission issue) — this is NOT 'no posts'")
            else:
                res.status, res.coverage = "error", "partial"
                res.coverage_reason = "error during pagination; earlier pages kept"
        res.finished_at = self.clock()
        return res

    def _normalize(self, item: dict, handle: str, fetched_at: datetime, res: AccountResult) -> dict | None:
        try:
            ts = parse_timestamp(item.get("timestamp"))
        except ParseError:
            ts = None
        if ts is None:
            res.missing_fields["unparseable_timestamp"] = res.missing_fields.get("unparseable_timestamp", 0) + 1
            return None
        mpt = item.get("media_product_type")
        fmt = normalize_format(item.get("media_type"), mpt)
        if fmt == "story":
            return None

        def count(key: str, absent_reason: str):
            if key not in self.media_fields:
                return None, "field_not_supported_for_api_version"
            if key not in item or item[key] is None:
                return None, absent_reason
            return int(item[key]), None

        likes, lr = count("like_count", "not_returned_by_api_owner_may_hide_likes")
        comments, cr = count("comments_count", "not_returned_by_api_owner_may_hide_comments")
        views, vr = count("view_count", "not_returned_by_api" if fmt == "reel" else "not_returned_by_api_non_reel")
        pid = str(item.get("id")) if item.get("id") is not None else None
        return {
            "canonical_key": canonical_key(PROVIDER, pid, item.get("permalink")),
            "provider_post_id": pid, "permalink": item.get("permalink"), "author_handle": handle,
            "timestamp": ts, "caption": item.get("caption"), "media_type": item.get("media_type"),
            "media_product_type": mpt, "format": fmt,
            "likes": likes, "likes_missing_reason": lr, "comments": comments, "comments_missing_reason": cr,
            "views": views, "views_missing_reason": vr, "captured_at": fetched_at,
            "followers_snapshot": res.followers_count, "followers_snapshot_at": res.followers_at,
        }

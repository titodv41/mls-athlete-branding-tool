"""SQLite storage. All identifiers are stored as TEXT; counts as INTEGER with NULL meaning
"not observed" (never zero-filled). Timestamps are ISO-8601 UTC strings."""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import SCHEMA_VERSION

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS import_batches (
    import_id TEXT PRIMARY KEY,
    entity TEXT NOT NULL CHECK (entity IN ('players','posts')),
    provider TEXT NOT NULL,
    file_name TEXT NOT NULL,
    file_sha256 TEXT NOT NULL,
    sheet_name TEXT,
    ingested_at_utc TEXT NOT NULL,
    row_count INTEGER NOT NULL,
    rows_committed INTEGER NOT NULL,
    rows_rejected INTEGER NOT NULL,
    column_mapping_json TEXT NOT NULL,
    source_timezone TEXT,
    authorization_note TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    schema_version TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS players (
    player_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    dob TEXT,
    age_at_reference_date INTEGER,
    club TEXT,
    roster_category TEXT,
    on_roster_snapshot INTEGER,            -- 1 yes, 0 no, NULL unknown
    membership_start TEXT,
    membership_end TEXT,                   -- exclusive date the player left the first team
    membership_verified_through TEXT,      -- last date roster membership was verified
    roster_source_url TEXT,
    dob_source_url TEXT,
    transaction_notes TEXT,
    transaction_source_url TEXT,
    eligibility_auto TEXT,                 -- system suggestion: eligible / ineligible / needs_review
    eligibility_flags TEXT,                -- semicolon-separated review flags
    eligibility_decision TEXT,             -- researcher decision (never overwritten by system)
    eligibility_reason TEXT,
    instagram_handle TEXT,                 -- verified handle only; never guessed
    handle_verification_source TEXT,
    handle_verification_status TEXT NOT NULL DEFAULT 'unverified',
    account_type TEXT NOT NULL DEFAULT 'unknown',
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    import_id TEXT,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collection_runs (
    run_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    started_at_utc TEXT NOT NULL,
    finished_at_utc TEXT,
    window_start_utc TEXT NOT NULL,
    window_end_utc_exclusive TEXT NOT NULL,
    window_timezone TEXT NOT NULL,
    api_version TEXT,
    fields_requested TEXT,
    fields_omitted TEXT,
    status TEXT NOT NULL,                  -- running / completed / partial / failed / aborted
    approval_reference TEXT,
    notes TEXT,
    is_synthetic INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS run_accounts (
    run_id TEXT NOT NULL,
    player_id TEXT,
    handle TEXT NOT NULL,
    status TEXT NOT NULL,                  -- ok / no_posts_returned / not_accessible / auth_error / rate_limited / error
    coverage TEXT NOT NULL,                -- complete / partial / unknown / not_accessible
    coverage_reason TEXT,
    pages_retrieved INTEGER NOT NULL DEFAULT 0,
    posts_returned INTEGER NOT NULL DEFAULT 0,
    eligible_posts INTEGER NOT NULL DEFAULT 0,
    followers_count INTEGER,
    account_media_count INTEGER,
    missing_fields TEXT,
    error_detail TEXT,
    started_at_utc TEXT,
    finished_at_utc TEXT,
    PRIMARY KEY (run_id, handle)
);

CREATE TABLE IF NOT EXISTS posts (
    canonical_key TEXT PRIMARY KEY,        -- instagram:<shortcode> when a permalink is known
    player_id TEXT,
    author_handle TEXT,
    timestamp_utc TEXT,
    permalink TEXT,
    shortcode TEXT,
    caption TEXT,
    format TEXT,                           -- photo / carousel / reel / video / other / unknown
    media_type TEXT,
    media_product_type TEXT,
    media_availability TEXT,
    in_window INTEGER,
    membership_status TEXT,                -- documented / outside_membership / unknown
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    review_status TEXT NOT NULL DEFAULT 'unreviewed',
    reviewed_by TEXT,
    reviewed_at_utc TEXT,
    review_note TEXT,
    first_seen_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS post_observations (
    observation_id TEXT PRIMARY KEY,
    canonical_key TEXT NOT NULL REFERENCES posts(canonical_key),
    provider TEXT NOT NULL,
    provider_post_id TEXT,
    run_id TEXT,
    import_id TEXT,
    source_row INTEGER,
    source_file_sha256 TEXT,
    captured_at_utc TEXT,                  -- when the counts were observed (NULL if unknown)
    ingested_at_utc TEXT NOT NULL,
    likes INTEGER,
    comments INTEGER,
    views INTEGER,
    likes_missing_reason TEXT,
    comments_missing_reason TEXT,
    views_missing_reason TEXT,
    followers_snapshot INTEGER,
    followers_snapshot_at_utc TEXT,
    observed_after_posting INTEGER,        -- 1 if captured_at > post timestamp, NULL unknown
    raw_source_ref TEXT,
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    UNIQUE (provider, provider_post_id, run_id, import_id)
);

CREATE TABLE IF NOT EXISTS coding (
    coding_id TEXT PRIMARY KEY,
    canonical_key TEXT NOT NULL REFERENCES posts(canonical_key),
    codebook_version TEXT NOT NULL,
    coder_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('independent','adjudicated')),
    coded_at_utc TEXT NOT NULL,
    primary_theme TEXT,
    secondary_theme TEXT,
    explicit_ad_disclosure TEXT,
    paid_partnership_marker TEXT,
    brand_mention TEXT,
    brand_name TEXT,
    activation_tactic TEXT,
    sponsorship_level TEXT,
    sponsorship_classification TEXT,
    evidence TEXT,
    confidence TEXT,
    human_review_status TEXT,
    notes TEXT,
    UNIQUE (canonical_key, coder_id, role, codebook_version)
);

CREATE TABLE IF NOT EXISTS coding_audit (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    coding_id TEXT NOT NULL,
    changed_at_utc TEXT NOT NULL,
    snapshot_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS suggestions (
    suggestion_id TEXT PRIMARY KEY,
    canonical_key TEXT NOT NULL REFERENCES posts(canonical_key),
    source TEXT NOT NULL,                  -- rule:<rule_id> or ai:<model> (AI disabled by default)
    field TEXT NOT NULL,
    suggested_value TEXT NOT NULL,
    evidence TEXT,
    created_at_utc TEXT NOT NULL,
    UNIQUE (canonical_key, source, field)
);
"""


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        raise ValueError("refusing to store a naive datetime")
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def connect(path: str | Path) -> sqlite3.Connection:
    path = str(path)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, detect_types=0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_schema(conn)
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    if row is None:
        conn.execute("INSERT INTO meta(key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
        conn.execute("INSERT INTO meta(key, value) VALUES ('created_at_utc', ?)", (iso(utcnow()),))
    elif row["value"] != SCHEMA_VERSION:
        raise RuntimeError(f"Database schema {row['value']} != code schema {SCHEMA_VERSION}; migrate first.")
    conn.commit()


def set_meta(conn: sqlite3.Connection, key: str, value) -> None:
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, json.dumps(value) if not isinstance(value, str) else value))
    conn.commit()


def get_meta(conn: sqlite3.Connection, key: str, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def db_is_synthetic(conn: sqlite3.Connection) -> bool:
    return get_meta(conn, "database_kind") == "synthetic_demo"


@contextmanager
def transaction(conn: sqlite3.Connection):
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise

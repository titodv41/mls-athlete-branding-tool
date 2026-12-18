"""Researcher edits to player records (eligibility decision, verified handle, membership)."""
from __future__ import annotations

import sqlite3

from . import eligibility, parsing
from .db import iso, transaction, utcnow
from .importer import refresh_membership

EDITABLE = {"eligibility_decision", "eligibility_reason", "instagram_handle", "handle_verification_source",
            "handle_verification_status", "account_type", "membership_start", "membership_end",
            "membership_verified_through", "transaction_notes", "transaction_source_url", "dob", "dob_source_url"}
DECISIONS = {"", "eligible", "ineligible", "needs_review"}
HANDLE_STATUSES = {"verified", "unverified", "no_public_account", "ambiguous"}
ACCOUNT_TYPES = {"business", "creator", "personal", "unknown"}


def update_player(conn: sqlite3.Connection, player_id: str, changes: dict) -> list[str]:
    """Apply researcher edits; returns validation errors (nothing written if any)."""
    errs = []
    bad = set(changes) - EDITABLE
    if bad:
        errs.append(f"not editable: {sorted(bad)}")
    clean = {}
    for k, v in changes.items():
        v = None if parsing.is_missing(v) else str(v).strip()
        try:
            if k == "instagram_handle":
                v = parsing.parse_handle(v)
            elif k in {"membership_start", "membership_end", "membership_verified_through", "dob"} and v:
                v = parsing.parse_date(v).isoformat()
        except parsing.ParseError as exc:
            errs.append(f"{k}: {exc}")
        clean[k] = v
    if (clean.get("eligibility_decision") or "") not in DECISIONS:
        errs.append("eligibility_decision must be eligible / ineligible / needs_review")
    if "handle_verification_status" in clean and clean["handle_verification_status"] not in HANDLE_STATUSES:
        errs.append(f"handle_verification_status must be one of {sorted(HANDLE_STATUSES)}")
    if "account_type" in clean and clean["account_type"] not in ACCOUNT_TYPES:
        errs.append(f"account_type must be one of {sorted(ACCOUNT_TYPES)}")
    cur = conn.execute("SELECT * FROM players WHERE player_id=?", (player_id,)).fetchone()
    if cur is None:
        return [f"unknown player {player_id}"]
    merged = {**dict(cur), **clean}
    if merged.get("handle_verification_status") == "verified" and not (merged.get("instagram_handle") and merged.get("handle_verification_source")):
        errs.append("a 'verified' handle needs both the handle and a verification source")
    if merged.get("eligibility_decision") and not merged.get("eligibility_reason"):
        errs.append("record a reason with every eligibility decision")
    if errs:
        return errs
    age, auto, flags = eligibility.assess(merged)
    with transaction(conn):
        sets = ", ".join(f"{k}=?" for k in clean)
        conn.execute(f"UPDATE players SET {sets}, age_at_reference_date=?, eligibility_auto=?, eligibility_flags=?, updated_at_utc=? "
                     f"WHERE player_id=?", [*clean.values(), age, auto, ";".join(flags), iso(utcnow()), player_id])
        refresh_membership(conn, player_id)
    return []


def mark_reviewed(conn: sqlite3.Connection, canonical_key: str, reviewer: str, status: str = "reviewed", note: str | None = None):
    if status not in {"unreviewed", "reviewed", "flagged"}:
        raise ValueError("status must be unreviewed / reviewed / flagged")
    if status != "unreviewed" and not (reviewer or "").strip():
        raise ValueError("reviewer ID required")
    with transaction(conn):
        conn.execute("UPDATE posts SET review_status=?, reviewed_by=?, reviewed_at_utc=?, review_note=? WHERE canonical_key=?",
                     (status, reviewer or None, iso(utcnow()) if status != "unreviewed" else None, note, canonical_key))

"""Versioned import schemas (target fields the researcher maps source columns onto)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import SCHEMA_VERSION


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: str          # id, text, date, timestamp, count, handle, url, bool
    required: bool
    description: str


PLAYER_FIELDS = [
    FieldSpec("player_id", "id", True, "Stable researcher-assigned player ID (text)."),
    FieldSpec("full_name", "text", True, "Full name as on the roster source."),
    FieldSpec("dob", "date", False, "Date of birth, ISO YYYY-MM-DD."),
    FieldSpec("club", "text", False, "Club on the 2026-02-26 snapshot."),
    FieldSpec("roster_category", "text", False, "Roster designation as published (e.g. Senior, Supplemental, Off-roster Homegrown)."),
    FieldSpec("on_roster_snapshot", "bool", False, "Listed on the 2026-02-26 MLS roster profile snapshot (yes/no)."),
    FieldSpec("membership_start", "date", False, "First date of documented first-team membership."),
    FieldSpec("membership_end", "date", False, "Exclusive end date of first-team membership (transfer/loan/waiver)."),
    FieldSpec("membership_verified_through", "date", False, "Last date first-team membership was verified."),
    FieldSpec("roster_source_url", "url", False, "URL supporting roster membership."),
    FieldSpec("dob_source_url", "url", False, "URL supporting date of birth."),
    FieldSpec("transaction_notes", "text", False, "Transfers, loans, status changes through 2026-03-01 and during the window."),
    FieldSpec("transaction_source_url", "url", False, "URL supporting transaction notes."),
    FieldSpec("instagram_handle", "handle", False, "VERIFIED handle only. Leave blank if not verified."),
    FieldSpec("handle_verification_source", "url", False, "Where the handle was verified (club/league page, verified badge)."),
    FieldSpec("handle_verification_status", "text", False, "verified / unverified / no_public_account / ambiguous."),
    FieldSpec("account_type", "text", False, "business / creator / personal / unknown."),
    FieldSpec("is_synthetic", "bool", False, "TRUE for synthetic fixture rows only."),
]

POST_FIELDS = [
    FieldSpec("provider_post_id", "id", False, "Provider's post/media ID (text). Required if permalink missing."),
    FieldSpec("permalink", "url", False, "Instagram permalink; used for cross-provider dedup."),
    FieldSpec("author_handle", "handle", True, "Account that published the post."),
    FieldSpec("player_id", "id", False, "Player ID; if blank, matched via verified handle."),
    FieldSpec("timestamp", "timestamp", True, "Publication time; ISO-8601 with offset, or naive + import timezone."),
    FieldSpec("caption", "text", False, "Caption text (only if storage is permitted)."),
    FieldSpec("media_type", "text", False, "IMAGE / VIDEO / CAROUSEL_ALBUM or photo / reel / carousel."),
    FieldSpec("media_product_type", "text", False, "FEED / REELS / STORY (stories are excluded)."),
    FieldSpec("likes", "count", False, "Visible like count; blank = not observed."),
    FieldSpec("comments", "count", False, "Visible comment count; blank = not observed."),
    FieldSpec("views", "count", False, "View count if provided."),
    FieldSpec("captured_at", "timestamp", False, "When the counts were observed."),
    FieldSpec("followers_snapshot", "count", False, "Follower count observed at captured_at / followers_snapshot_at."),
    FieldSpec("followers_snapshot_at", "timestamp", False, "When the follower count was observed."),
    FieldSpec("raw_source_ref", "text", False, "Reference to raw record (row ID, export file) if permitted."),
    FieldSpec("is_synthetic", "bool", False, "TRUE for synthetic fixture rows only."),
]

SCHEMAS = {"players": PLAYER_FIELDS, "posts": POST_FIELDS}


def json_schema(entity: str) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "entity": entity,
        "fields": [asdict(f) for f in SCHEMAS[entity]],
    }


def write_schema_files(out_dir: str | Path) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for entity in SCHEMAS:
        (out / f"{entity}.v{SCHEMA_VERSION}.json").write_text(json.dumps(json_schema(entity), indent=2) + "\n", encoding="utf-8")

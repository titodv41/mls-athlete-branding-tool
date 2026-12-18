"""CSV/XLSX importer: map columns -> preview (validate, no writes) -> commit (with provenance).

Only files the researcher is authorized to store locally may be imported; commit requires an
explicit authorization note that is stored with the batch.
"""
from __future__ import annotations

import hashlib
import io
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import eligibility, parsing
from .config import SCHEMA_VERSION, window_bounds
from .db import db_is_synthetic, iso, new_id, transaction, utcnow
from .schemas import SCHEMAS


class ImportBlocked(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_table(data: bytes, file_name: str, sheet_name: str | None = None) -> pd.DataFrame:
    """Read without type inference so IDs stay text. XLSX cells keep native types so that
    float-corrupted IDs can be detected and rejected rather than silently stringified."""
    name = file_name.lower()
    if name.endswith(".csv"):
        df = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, na_filter=False, encoding="utf-8-sig")
    elif name.endswith((".xlsx", ".xlsm")):
        df = pd.read_excel(io.BytesIO(data), sheet_name=sheet_name or 0, dtype=object, na_filter=False, engine="openpyxl")
    else:
        raise ImportBlocked("Only .csv and .xlsx files are supported")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def list_sheets(data: bytes) -> list[str]:
    return pd.ExcelFile(io.BytesIO(data), engine="openpyxl").sheet_names


def suggest_mapping(entity: str, columns: list[str]) -> dict[str, str | None]:
    """Exact (case/space-insensitive) name matches only; no fuzzy guessing."""
    norm = {c.strip().lower().replace(" ", "_"): c for c in columns}
    return {f.name: norm.get(f.name) for f in SCHEMAS[entity]}


def _parse_bool(v):
    if parsing.is_missing(v):
        return None
    if isinstance(v, bool):
        return int(v)
    s = str(v).strip().lower()
    if s in {"1", "true", "yes", "y"}:
        return 1
    if s in {"0", "false", "no", "n"}:
        return 0
    raise parsing.ParseError(f"boolean {v!r} must be yes/no/true/false/1/0")


@dataclass
class RowResult:
    source_row: int                 # 1-based data row (header = row 1 in spreadsheet terms -> data starts at 2)
    values: dict
    errors: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    status: str = "valid"           # valid / rejected / out_of_window / duplicate_in_file / excluded_scope


@dataclass
class Preview:
    entity: str
    provider: str
    file_name: str
    file_sha256: str
    sheet_name: str | None
    mapping: dict
    source_timezone: str | None
    rows: list[RowResult]
    already_imported: bool
    file_errors: list[str] = field(default_factory=list)

    def counts(self) -> dict:
        out: dict[str, int] = {}
        for r in self.rows:
            out[r.status] = out.get(r.status, 0) + 1
        out["total"] = len(self.rows)
        return out

    def to_frame(self) -> pd.DataFrame:
        recs = []
        for r in self.rows:
            rec = {"_source_row": r.source_row, "_status": r.status, "_errors": "; ".join(r.errors), "_missing": ", ".join(r.missing)}
            rec.update({k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.values.items()})
            recs.append(rec)
        return pd.DataFrame(recs)


def _parse_value(spec, raw, source_tz):
    if spec.kind == "id":
        return parsing.parse_id(raw), None
    if spec.kind == "text" or spec.kind == "url":
        return parsing.clean_str(raw), None
    if spec.kind == "date":
        return parsing.parse_date(raw), None
    if spec.kind == "timestamp":
        return parsing.parse_timestamp(raw, source_tz), None
    if spec.kind == "count":
        return parsing.parse_count(raw)
    if spec.kind == "handle":
        return parsing.parse_handle(raw), None
    if spec.kind == "bool":
        return _parse_bool(raw), None
    raise AssertionError(spec.kind)


def preview(conn: sqlite3.Connection, entity: str, data: bytes, file_name: str, mapping: dict[str, str | None],
            provider: str = "csv_import", sheet_name: str | None = None, source_timezone: str | None = None,
            window_tz: str | None = None) -> Preview:
    if entity not in SCHEMAS:
        raise ImportBlocked(f"unknown entity {entity}")
    specs = SCHEMAS[entity]
    checksum = sha256_bytes(data)
    df = read_table(data, file_name, sheet_name)
    file_errors = []
    for col in [c for c in mapping.values() if c]:
        if col not in df.columns:
            file_errors.append(f"mapped column {col!r} not found in file")
    for spec in specs:
        if spec.required and not mapping.get(spec.name):
            file_errors.append(f"required field {spec.name!r} is not mapped")
    if entity == "posts" and not (mapping.get("permalink") or mapping.get("provider_post_id")):
        file_errors.append("posts need either 'permalink' or 'provider_post_id' mapped")
    already = conn.execute("SELECT 1 FROM import_batches WHERE file_sha256=? AND entity=?", (checksum, entity)).fetchone() is not None

    rows: list[RowResult] = []
    if file_errors:
        return Preview(entity, provider, file_name, checksum, sheet_name, mapping, source_timezone, rows, already, file_errors)

    window = window_bounds(window_tz)
    synthetic_db = db_is_synthetic(conn)
    seen_keys: set[str] = set()
    for i, rec in enumerate(df.to_dict(orient="records")):
        rr = RowResult(source_row=i + 2, values={})
        for spec in specs:
            col = mapping.get(spec.name)
            raw = rec.get(col) if col else None
            try:
                val, missing_reason = _parse_value(spec, raw, source_timezone)
            except parsing.ParseError as exc:
                rr.errors.append(f"{spec.name}: {exc}")
                val, missing_reason = None, None
            rr.values[spec.name] = val
            if spec.kind == "count":
                rr.values[f"{spec.name}_missing_reason"] = missing_reason if col else "not_provided_by_source"
            if val is None and not any(e.startswith(spec.name + ":") for e in rr.errors):
                rr.missing.append(spec.name)
                if spec.required:
                    rr.errors.append(f"{spec.name}: required value missing")
        syn = rr.values.get("is_synthetic") or 0
        if synthetic_db and not syn:
            rr.errors.append("synthetic demo database accepts only rows marked is_synthetic=TRUE")
        if not synthetic_db and syn:
            rr.errors.append("study database refuses rows marked synthetic")

        if entity == "posts" and not rr.errors:
            fmt = parsing.normalize_format(rr.values.get("media_type"), rr.values.get("media_product_type"))
            rr.values["format"] = fmt
            try:
                key = parsing.canonical_key(provider, rr.values.get("provider_post_id"), rr.values.get("permalink"))
                rr.values["canonical_key"] = key
            except parsing.ParseError as exc:
                rr.errors.append(str(exc))
                key = None
            pid = rr.values.get("player_id")
            if not pid and not rr.errors:
                row = conn.execute(
                    "SELECT player_id FROM players WHERE instagram_handle=? AND handle_verification_status='verified'",
                    (rr.values["author_handle"],)).fetchall()
                if len(row) == 1:
                    rr.values["player_id"] = row[0]["player_id"]
                else:
                    rr.errors.append(f"author_handle {rr.values['author_handle']!r} does not match exactly one verified player handle")
            elif pid and conn.execute("SELECT 1 FROM players WHERE player_id=?", (pid,)).fetchone() is None:
                rr.errors.append(f"player_id {pid!r} not in Players table; import the roster first")
            if not rr.errors:
                if fmt == "story":
                    rr.status = "excluded_scope"
                elif not window.contains(rr.values["timestamp"]):
                    rr.status = "out_of_window"
                elif key in seen_keys:
                    rr.status = "duplicate_in_file"
                else:
                    seen_keys.add(key)
        if rr.errors:
            rr.status = "rejected"
        rows.append(rr)
    return Preview(entity, provider, file_name, checksum, sheet_name, mapping, source_timezone, rows, already, file_errors)


def commit(conn: sqlite3.Connection, pv: Preview, authorization_note: str, allow_reimport: bool = False,
           store_captions: bool = True) -> dict:
    if pv.file_errors:
        raise ImportBlocked("; ".join(pv.file_errors))
    if not authorization_note or len(authorization_note.strip()) < 5:
        raise ImportBlocked("An authorization note is required (who authorized local storage of this file, and under what approval).")
    if pv.already_imported and not allow_reimport:
        raise ImportBlocked("This exact file (same SHA-256) was already imported. Tick 'allow re-import' to record a new observation batch.")
    now = utcnow()
    import_id = new_id("imp")
    valid = [r for r in pv.rows if r.status == "valid"]
    synthetic = int(db_is_synthetic(conn))
    with transaction(conn):
        conn.execute(
            "INSERT INTO import_batches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (import_id, pv.entity, pv.provider, pv.file_name, pv.file_sha256, pv.sheet_name, iso(now), len(pv.rows),
             len(valid), sum(r.status == "rejected" for r in pv.rows), json.dumps(pv.mapping), pv.source_timezone,
             authorization_note.strip(), synthetic, SCHEMA_VERSION))
        if pv.entity == "players":
            for r in valid:
                upsert_player(conn, r.values, import_id, now)
        else:
            for r in valid:
                insert_post_observation(conn, r.values, provider=pv.provider, import_id=import_id, run_id=None,
                                        source_row=r.source_row, source_sha=pv.file_sha256, now=now,
                                        store_captions=store_captions)
    return {"import_id": import_id, **pv.counts(), "committed": len(valid)}


def _d(v):
    return v.isoformat() if hasattr(v, "isoformat") and not isinstance(v, datetime) else v


def upsert_player(conn, v: dict, import_id: str | None, now: datetime) -> None:
    rec = {k: _d(v.get(k)) for k in v}
    age, auto, flags = eligibility.assess(rec)
    existing = conn.execute("SELECT eligibility_decision, eligibility_reason FROM players WHERE player_id=?",
                            (rec["player_id"],)).fetchone()
    handle_status = rec.get("handle_verification_status") or ("unverified")
    if rec.get("instagram_handle") and handle_status == "verified" and not rec.get("handle_verification_source"):
        handle_status = "unverified"   # a verified status needs a source
        flags.append("handle_marked_verified_without_source")
    conn.execute(
        """INSERT INTO players (player_id, full_name, dob, age_at_reference_date, club, roster_category, on_roster_snapshot,
               membership_start, membership_end, membership_verified_through, roster_source_url, dob_source_url,
               transaction_notes, transaction_source_url, eligibility_auto, eligibility_flags, eligibility_decision,
               eligibility_reason, instagram_handle, handle_verification_source, handle_verification_status, account_type,
               is_synthetic, import_id, updated_at_utc)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(player_id) DO UPDATE SET
               full_name=excluded.full_name, dob=excluded.dob, age_at_reference_date=excluded.age_at_reference_date,
               club=excluded.club, roster_category=excluded.roster_category, on_roster_snapshot=excluded.on_roster_snapshot,
               membership_start=excluded.membership_start, membership_end=excluded.membership_end,
               membership_verified_through=excluded.membership_verified_through,
               roster_source_url=excluded.roster_source_url, dob_source_url=excluded.dob_source_url,
               transaction_notes=excluded.transaction_notes, transaction_source_url=excluded.transaction_source_url,
               eligibility_auto=excluded.eligibility_auto, eligibility_flags=excluded.eligibility_flags,
               instagram_handle=excluded.instagram_handle, handle_verification_source=excluded.handle_verification_source,
               handle_verification_status=excluded.handle_verification_status, account_type=excluded.account_type,
               import_id=excluded.import_id, updated_at_utc=excluded.updated_at_utc""",
        (rec["player_id"], rec["full_name"], rec.get("dob"), age, rec.get("club"), rec.get("roster_category"),
         rec.get("on_roster_snapshot"), rec.get("membership_start"), rec.get("membership_end"),
         rec.get("membership_verified_through"), rec.get("roster_source_url"), rec.get("dob_source_url"),
         rec.get("transaction_notes"), rec.get("transaction_source_url"), auto, ";".join(flags),
         existing["eligibility_decision"] if existing else None, existing["eligibility_reason"] if existing else None,
         rec.get("instagram_handle"), rec.get("handle_verification_source"), handle_status,
         (rec.get("account_type") or "unknown").lower(), int(bool(rec.get("is_synthetic"))), import_id, iso(now)))
    refresh_membership(conn, rec["player_id"])


def refresh_membership(conn, player_id: str) -> None:
    p = conn.execute("SELECT * FROM players WHERE player_id=?", (player_id,)).fetchone()
    if not p:
        return
    for post in conn.execute("SELECT canonical_key, timestamp_utc FROM posts WHERE player_id=?", (player_id,)).fetchall():
        ts = parsing.parse_timestamp(post["timestamp_utc"])
        conn.execute("UPDATE posts SET membership_status=? WHERE canonical_key=?",
                     (eligibility.membership_status(ts, dict(p)), post["canonical_key"]))


def insert_post_observation(conn, v: dict, *, provider: str, import_id: str | None, run_id: str | None,
                            source_row: int | None, source_sha: str | None, now: datetime, store_captions: bool,
                            media_availability: str | None = None) -> str:
    """Insert/merge a post and append one observation. Never double-counts: the post row is unique
    by canonical key; each source capture is a separate observation with its own provenance."""
    key = v["canonical_key"]
    ts = v["timestamp"]
    player = conn.execute("SELECT * FROM players WHERE player_id=?", (v["player_id"],)).fetchone()
    mstatus = eligibility.membership_status(ts, dict(player)) if player else "unknown"
    window = window_bounds()
    caption = v.get("caption") if store_captions else None
    existing = conn.execute("SELECT * FROM posts WHERE canonical_key=?", (key,)).fetchone()
    if existing is None:
        conn.execute(
            """INSERT INTO posts (canonical_key, player_id, author_handle, timestamp_utc, permalink, shortcode, caption, format,
                   media_type, media_product_type, media_availability, in_window, membership_status, is_synthetic,
                   first_seen_at_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (key, v["player_id"], v.get("author_handle"), iso(ts), v.get("permalink"),
             parsing.shortcode_from_permalink(v.get("permalink")), caption, v.get("format"), v.get("media_type"),
             v.get("media_product_type"), media_availability, int(window.contains(ts)), mstatus,
             int(bool(v.get("is_synthetic"))), iso(now)))
    else:
        # Fill gaps only; never overwrite existing values with a different source's values.
        conn.execute(
            """UPDATE posts SET permalink=COALESCE(permalink, ?), caption=COALESCE(caption, ?),
                   media_type=COALESCE(media_type, ?), media_product_type=COALESCE(media_product_type, ?),
                   media_availability=COALESCE(media_availability, ?) WHERE canonical_key=?""",
            (v.get("permalink"), caption, v.get("media_type"), v.get("media_product_type"), media_availability, key))
    captured = v.get("captured_at")
    observed_after = None if captured is None else int(captured > ts)
    obs_id = new_id("obs")
    conn.execute(
        """INSERT INTO post_observations (observation_id, canonical_key, provider, provider_post_id, run_id, import_id,
               source_row, source_file_sha256, captured_at_utc, ingested_at_utc, likes, comments, views,
               likes_missing_reason, comments_missing_reason, views_missing_reason, followers_snapshot,
               followers_snapshot_at_utc, observed_after_posting, raw_source_ref, is_synthetic)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (obs_id, key, provider, v.get("provider_post_id"), run_id, import_id, source_row, source_sha, iso(captured),
         iso(now), v.get("likes"), v.get("comments"), v.get("views"), v.get("likes_missing_reason"),
         v.get("comments_missing_reason"), v.get("views_missing_reason"), v.get("followers_snapshot"),
         iso(v.get("followers_snapshot_at")), observed_after, v.get("raw_source_ref"), int(bool(v.get("is_synthetic")))))
    return obs_id


def preview_file(conn, entity: str, path: str | Path, mapping: dict | None = None, **kw) -> Preview:
    data = Path(path).read_bytes()
    if mapping is None:
        mapping = suggest_mapping(entity, list(read_table(data, str(path), kw.get("sheet_name")).columns))
    return preview(conn, entity, data, Path(path).name, mapping, **kw)

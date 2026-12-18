"""Timestamped Excel/CSV exports with provenance, data dictionary and source restrictions."""
from __future__ import annotations

import io
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from . import __version__
from .coding import CODEBOOK
from .config import (CODEBOOK_VERSION, MAX_AGE, MIN_AGE, REFERENCE_DATE, ROSTER_SNAPSHOT_DATE, ROSTER_SNAPSHOT_URL,
                     SCHEMA_VERSION, window_bounds)
from .db import db_is_synthetic, get_meta, iso, utcnow
from .engagement import (ENGAGEMENT_RATE_DESCRIPTION, ENGAGEMENT_RATE_LABEL, capture_time_engagement_pct,
                         total_visible_interactions)

TEXT_COLUMNS = {"player_id", "provider_post_id", "canonical_key", "shortcode", "run_id", "import_id", "coding_id",
                "observation_id", "instagram_handle", "author_handle", "handle", "file_sha256", "source_file_sha256"}

SOURCE_RESTRICTIONS = [
    ("All", "Export only data the researcher is authorized to store and share under the approved protocol. "
            "Do not export captions or identifiable data beyond what the IRB/data-use agreement permits."),
    ("Meta Business Discovery", "Official Graph API only. Professional (Business/Creator) accounts only; age-gated accounts "
                                "are not returned; hidden like/comment/view counts are omitted and must not be inferred. "
                                "Subject to Meta Platform Terms and Developer Policies."),
    ("Meta Content Library", "Raw API data may not be downloaded or exported from the Secure Research Environment. Only "
                             "approved outputs (e.g. aggregates) or explicitly authorized UI downloads may enter this app."),
    ("Brandwatch / vendor exports", "Only under the institution's license terms. Coverage (business/creator accounts, ~400-day "
                                    "history per vendor marketing page) and post-level engagement must be verified on a sample export."),
    ("Engagement", ENGAGEMENT_RATE_DESCRIPTION),
    ("CSV caution", "Opening CSVs directly in Excel can convert long numeric IDs to scientific notation. Use the XLSX file "
                    "or import CSVs with ID columns typed as text."),
]


def players_df(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM players ORDER BY club, full_name", conn, dtype={"player_id": str})


def posts_df(conn, include_captions: bool = True) -> pd.DataFrame:
    """One row per canonical post, metrics from the single most recent observation (never mixed across
    observations), plus observation count and providers seen."""
    posts = pd.read_sql_query("SELECT * FROM posts ORDER BY player_id, timestamp_utc", conn, dtype=str)
    obs = pd.read_sql_query(
        """SELECT o.*, ROW_NUMBER() OVER (PARTITION BY canonical_key
                 ORDER BY (captured_at_utc IS NULL), captured_at_utc DESC, ingested_at_utc DESC) AS rn
           FROM post_observations o""", conn, dtype={"provider_post_id": str, "canonical_key": str})
    agg = obs.groupby("canonical_key").agg(observation_count=("observation_id", "count"),
                                           providers=("provider", lambda s: ";".join(sorted(set(s))))).reset_index()
    latest = obs[obs["rn"] == 1].drop(columns=["rn", "is_synthetic"])
    latest = latest.rename(columns={"provider": "latest_obs_provider", "provider_post_id": "latest_obs_provider_post_id"})
    df = posts.merge(latest, on="canonical_key", how="left").merge(agg, on="canonical_key", how="left")
    if not include_captions:
        df["caption"] = None
    def _int(v):
        return None if pd.isna(v) else int(v)
    df["total_visible_interactions"] = [total_visible_interactions(_int(l), _int(c)) for l, c in zip(df.get("likes", []), df.get("comments", []))]
    df[ENGAGEMENT_RATE_LABEL] = [capture_time_engagement_pct(_int(l), _int(c), _int(f)) for l, c, f in
                                 zip(df.get("likes", []), df.get("comments", []), df.get("followers_snapshot", []))]
    ts = pd.to_datetime(df.get("timestamp_utc"), utc=True, errors="coerce")
    cap = pd.to_datetime(df.get("captured_at_utc"), utc=True, errors="coerce")
    df["capture_lag_days"] = ((cap - ts).dt.total_seconds() / 86400).round(1)
    for col in ("likes", "comments", "views", "followers_snapshot", "total_visible_interactions", "observation_count"):
        if col in df:
            df[col] = df[col].astype("Int64")
    return df


def coding_df(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM coding ORDER BY canonical_key, role, coder_id", conn, dtype=str)


def codebook_df() -> pd.DataFrame:
    return pd.DataFrame([{"codebook_version": CODEBOOK_VERSION, "field": k, "allowed_values": " | ".join(v["values"]),
                          "definition": v["definition"]} for k, v in CODEBOOK.items()])


def coverage_df(conn) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT ra.*, r.provider, r.window_start_utc, r.window_end_utc_exclusive FROM run_accounts ra
           JOIN collection_runs r USING(run_id) ORDER BY r.started_at_utc, ra.handle""", conn, dtype=str)


def run_metadata_df(conn) -> pd.DataFrame:
    w = window_bounds()
    rows = [
        ("export_created_at_utc", iso(utcnow())), ("app_version", __version__), ("schema_version", SCHEMA_VERSION),
        ("codebook_version", CODEBOOK_VERSION), ("database_kind", get_meta(conn, "database_kind", "study")),
        ("reference_date_for_age", REFERENCE_DATE.isoformat()), ("age_range_inclusive", f"{MIN_AGE}-{MAX_AGE}"),
        ("roster_snapshot_date", ROSTER_SNAPSHOT_DATE.isoformat()), ("roster_snapshot_url", ROSTER_SNAPSHOT_URL),
        ("observation_window", w.describe()), ("window_timezone", w.tz_name),
        ("status", "PROVISIONAL — design pending supervisor and institutional review"),
    ]
    meta = pd.DataFrame(rows, columns=["key", "value"])
    runs = pd.read_sql_query("SELECT 'collection_run' AS record_type, * FROM collection_runs", conn, dtype=str)
    imps = pd.read_sql_query("SELECT 'import_batch' AS record_type, * FROM import_batches", conn, dtype=str)
    return pd.concat([meta, runs, imps], ignore_index=True, sort=False)


def data_dictionary_df() -> pd.DataFrame:
    d = [
        ("Posts", "canonical_key", "instagram:<shortcode> if permalink known, else <provider>:<provider_post_id>. Unique per post."),
        ("Posts", "provider_post_id", "Provider media ID stored as TEXT. Never numeric."),
        ("Posts", "timestamp_utc", "Publication time, ISO-8601 UTC."),
        ("Posts", "in_window", "1 if 2026-03-01 <= timestamp < 2026-08-01T00:00:00Z (or the configured timezone equivalent)."),
        ("Posts", "membership_status", "documented / outside_membership / unknown — first-team membership at post date."),
        ("Posts", "likes, comments, views", "Counts from the latest observation. Blank = not observed (see *_missing_reason). Zero = observed zero."),
        ("Posts", "captured_at_utc", "When counts were observed. Counts are cumulative at capture, not at publication."),
        ("Posts", "observed_after_posting", "1 if captured after the post timestamp; blank if capture time unknown."),
        ("Posts", "capture_lag_days", "Days between publication and capture. Counts collected after the window closed have "
                                      "unequal exposure time (earlier posts accumulate longer); control for or report this lag."),
        ("Posts", "followers_snapshot", "Follower count at followers_snapshot_at_utc. Not historical followers at publication."),
        ("Posts", "total_visible_interactions", "likes + comments when both observed; blank otherwise."),
        ("Posts", ENGAGEMENT_RATE_LABEL, ENGAGEMENT_RATE_DESCRIPTION),
        ("Posts", "observation_count / providers", "How many source captures exist for this post and from which providers (no double counting)."),
        ("Players", "age_at_reference_date", f"Completed years on {REFERENCE_DATE.isoformat()}."),
        ("Players", "eligibility_auto", "System suggestion only. eligibility_decision is the researcher's decision."),
        ("Players", "membership_end", "Exclusive end date of first-team membership."),
        ("Coding", "role", "independent = an original coder decision (preserved); adjudicated = consensus/final label."),
        ("Coverage", "coverage", "complete (end of API pagination reached) / partial / unknown / not_accessible. "
                                 "'no_posts_returned' status is distinct from 'not_accessible'."),
    ]
    return pd.DataFrame(d, columns=["tab", "field", "definition"])


def summary_df(conn, posts: pd.DataFrame) -> pd.DataFrame:
    rows = [("players_total", len(players_df(conn))),
            ("players_decision_eligible", conn.execute("SELECT COUNT(*) FROM players WHERE eligibility_decision='eligible'").fetchone()[0]),
            ("posts_total", len(posts)),
            ("posts_in_window", int((posts["in_window"] == "1").sum()) if len(posts) else 0),
            ("posts_membership_documented", int((posts["membership_status"] == "documented").sum()) if len(posts) else 0),
            ("posts_reviewed", int((posts["review_status"] == "reviewed").sum()) if len(posts) else 0),
            ("posts_with_independent_coding", conn.execute("SELECT COUNT(DISTINCT canonical_key) FROM coding WHERE role='independent'").fetchone()[0]),
            ("observations_total", conn.execute("SELECT COUNT(*) FROM post_observations").fetchone()[0])]
    for col in ("likes", "comments", "views", "followers_snapshot", "captured_at_utc", "caption", "permalink"):
        if col in posts and len(posts):
            rows.append((f"missing_{col}", int(posts[col].isna().sum())))
    return pd.DataFrame(rows, columns=["measure", "value"])


def _write_sheet(wb: Workbook, title: str, df: pd.DataFrame, banner: str | None):
    ws = wb.create_sheet(title)
    r0 = 1
    if banner:
        ws.cell(row=1, column=1, value=banner).font = Font(bold=True, color="B00000")
        r0 = 2
    for j, col in enumerate(df.columns, start=1):
        c = ws.cell(row=r0, column=j, value=str(col))
        c.font = Font(bold=True)
    for i, rec in enumerate(df.itertuples(index=False), start=r0 + 1):
        for j, (col, v) in enumerate(zip(df.columns, rec), start=1):
            if v is None or (not isinstance(v, str) and pd.isna(v)):
                continue
            if col in TEXT_COLUMNS or isinstance(v, str):
                cell = ws.cell(row=i, column=j, value=str(v))
                cell.number_format = "@"
            else:
                cell = ws.cell(row=i, column=j, value=v.item() if hasattr(v, "item") else v)
    ws.freeze_panes = ws.cell(row=r0 + 1, column=1)
    for j, col in enumerate(df.columns, start=1):
        ws.column_dimensions[ws.cell(row=r0, column=j).column_letter].width = min(max(len(str(col)) + 2, 12), 50)
    ws.cell(row=r0, column=1).alignment = Alignment(wrap_text=False)


def build_tables(conn, include_captions: bool = True) -> dict[str, pd.DataFrame]:
    posts = posts_df(conn, include_captions)
    return {"Summary": summary_df(conn, posts), "Players": players_df(conn), "Posts": posts, "Coding": coding_df(conn),
            "Codebook": codebook_df(), "Coverage": coverage_df(conn), "Run Metadata": run_metadata_df(conn),
            "Data Dictionary": data_dictionary_df(),
            "Source Restrictions": pd.DataFrame(SOURCE_RESTRICTIONS, columns=["source", "restriction"])}


def export_xlsx(conn: sqlite3.Connection, out_dir: str | Path = "exports", include_captions: bool = True,
                now: datetime | None = None) -> Path:
    tables = build_tables(conn, include_captions)
    synthetic = db_is_synthetic(conn)
    banner = "SYNTHETIC DEMO DATA — not real athletes, not research data" if synthetic else None
    wb = Workbook()
    wb.remove(wb.active)
    for name, df in tables.items():
        _write_sheet(wb, name, df, banner)
    stamp = (now or utcnow()).strftime("%Y%m%dT%H%M%SZ")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"mls_branding_{'SYNTHETIC_' if synthetic else ''}export_{stamp}.xlsx"
    wb.save(path)
    return path


def export_csv_zip(conn: sqlite3.Connection, out_dir: str | Path = "exports", include_captions: bool = True,
                   now: datetime | None = None) -> Path:
    tables = build_tables(conn, include_captions)
    synthetic = db_is_synthetic(conn)
    stamp = (now or utcnow()).strftime("%Y%m%dT%H%M%SZ")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"mls_branding_{'SYNTHETIC_' if synthetic else ''}export_{stamp}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, df in tables.items():
            buf = io.StringIO()
            if synthetic:
                buf.write("# SYNTHETIC DEMO DATA\n")
            df.to_csv(buf, index=False, date_format="%Y-%m-%dT%H:%M:%SZ")
            z.writestr(f"{name.lower().replace(' ', '_')}.csv", buf.getvalue().encode("utf-8"))
    return path

"""Bounded collection runs: record run + per-account coverage, store in-window posts only."""
from __future__ import annotations

import sqlite3

from .config import window_bounds
from .db import db_is_synthetic, iso, new_id, transaction, utcnow
from .importer import insert_post_observation
from .providers.business_discovery import PROVIDER, AccountResult, AuthError, BusinessDiscoveryClient, live_gate_problems


class CollectionBlocked(RuntimeError):
    pass


def _record_account(conn, run_id: str, player_id: str | None, r: AccountResult) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO run_accounts (run_id, player_id, handle, status, coverage, coverage_reason, pages_retrieved,
               posts_returned, eligible_posts, followers_count, account_media_count, missing_fields, error_detail,
               started_at_utc, finished_at_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (run_id, player_id, r.handle, r.status, r.coverage, r.coverage_reason, r.pages_retrieved, r.posts_returned,
         len(r.in_window), r.followers_count, r.media_count,
         ";".join(f"{k}:{v}" for k, v in sorted(r.missing_fields.items())), r.error_detail,
         iso(r.started_at), iso(r.finished_at)))


def run_business_discovery(conn: sqlite3.Connection, client: BusinessDiscoveryClient, player_ids: list[str],
                           approval_reference: str, ui_confirmed: bool, store_captions: bool = True,
                           skip_gate: bool = False, max_accounts: int = 10) -> dict:
    """skip_gate exists only for tests with a mocked transport; the UI never sets it."""
    if not skip_gate:
        problems = live_gate_problems(ui_confirmed, approval_reference)
        if problems:
            raise CollectionBlocked("; ".join(problems))
    if db_is_synthetic(conn):
        raise CollectionBlocked("live collection into the synthetic demo database is not allowed")
    if len(player_ids) > max_accounts:
        raise CollectionBlocked(f"bounded run: at most {max_accounts} accounts per run")
    window = window_bounds()
    players = []
    for pid in player_ids:
        p = conn.execute("SELECT * FROM players WHERE player_id=?", (pid,)).fetchone()
        if p is None:
            raise CollectionBlocked(f"unknown player {pid}")
        players.append(p)

    run_id = new_id("run")
    with transaction(conn):
        conn.execute(
            """INSERT INTO collection_runs (run_id, provider, started_at_utc, window_start_utc, window_end_utc_exclusive,
                   window_timezone, api_version, fields_requested, status, approval_reference, notes)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, PROVIDER, iso(utcnow()), iso(window.start_utc), iso(window.end_utc), window.tz_name,
             client.cfg.api_version, ",".join(client.media_fields), "running", approval_reference,
             f"max_pages={client.cfg.max_pages}; page_limit={client.cfg.page_limit}"))

    statuses = []
    aborted = None
    for idx, p in enumerate(players):
        handle = p["instagram_handle"]
        if not handle or p["handle_verification_status"] != "verified":
            r = AccountResult(handle=handle or f"<none:{p['player_id']}>", status="skipped", coverage="not_accessible",
                              coverage_reason="no verified handle; not queried (handles are never guessed)",
                              started_at=utcnow(), finished_at=utcnow())
            with transaction(conn):
                _record_account(conn, run_id, p["player_id"], r)
            statuses.append(r.status)
            continue
        try:
            r = client.fetch_account(handle, window)
        except AuthError as exc:
            r = getattr(exc, "result", AccountResult(handle=handle, status="auth_error"))
            aborted = "authentication/token error — run aborted; remaining accounts not attempted"
        with transaction(conn):
            _record_account(conn, run_id, p["player_id"], r)
            for rec in r.in_window:
                rec["player_id"] = p["player_id"]
                insert_post_observation(conn, rec, provider=PROVIDER, import_id=None, run_id=run_id, source_row=None,
                                        source_sha=None, now=utcnow(), store_captions=store_captions,
                                        media_availability="api_media_record")
        statuses.append(r.status)
        if r.status == "rate_limited" and not aborted:
            aborted = "rate limit — run stopped safely; remaining accounts not attempted"
        if aborted:
            with transaction(conn):
                for q in players[idx + 1:]:
                    _record_account(conn, run_id, q["player_id"], AccountResult(
                        handle=q["instagram_handle"] or f"<none:{q['player_id']}>", status="not_attempted",
                        coverage="unknown", coverage_reason=aborted))
            break

    if aborted:
        final = "aborted"
    elif all(s == "ok" or s == "no_posts_returned" for s in statuses):
        final = "completed"
    else:
        final = "partial"
    with transaction(conn):
        conn.execute("UPDATE collection_runs SET finished_at_utc=?, status=?, fields_omitted=?, notes=COALESCE(notes,'')||? WHERE run_id=?",
                     (iso(utcnow()), final, ",".join(client.omitted_fields), f"; {aborted}" if aborted else "", run_id))
    return {"run_id": run_id, "status": final, "accounts": len(statuses), "requests": client.request_count, "log": client.log}

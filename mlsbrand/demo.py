"""Build the SYNTHETIC demo database from fixtures (never the study database)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import coding, importer
from .config import DEMO_DB_PATH
from .db import connect, set_meta

ROOT = Path(__file__).resolve().parents[1]


def build_demo_db(path: str = DEMO_DB_PATH, reset: bool = True):
    if reset and os.path.exists(path):
        os.remove(path)
    conn = connect(path)
    set_meta(conn, "database_kind", "synthetic_demo")
    note = "SYNTHETIC fixtures generated for development; no real data."
    pv = importer.preview_file(conn, "players", ROOT / "fixtures" / "SYNTHETIC_players.csv")
    importer.commit(conn, pv, note)
    pv = importer.preview_file(conn, "posts", ROOT / "fixtures" / "SYNTHETIC_posts.csv")
    importer.commit(conn, pv, note)
    m = json.loads((ROOT / "mappings" / "vendor_mapping_SYNTHETIC_EXAMPLE.json").read_text())
    data = (ROOT / "fixtures" / "SYNTHETIC_vendor_export.csv").read_bytes()
    pv = importer.preview(conn, "posts", data, "SYNTHETIC_vendor_export.csv", m["mapping"], provider=m["provider"])
    importer.commit(conn, pv, note)
    coding.refresh_rule_suggestions(conn)
    return conn


if __name__ == "__main__":
    build_demo_db()
    print(f"SYNTHETIC demo database written to {DEMO_DB_PATH}")

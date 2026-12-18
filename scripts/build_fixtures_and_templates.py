"""Generate SYNTHETIC fixtures, blank import templates, and versioned JSON schemas.

All fixture people, handles, clubs and IDs are invented. Nothing refers to a real athlete.
Run:  python scripts/build_fixtures_and_templates.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from openpyxl import Workbook  # noqa: E402

from mlsbrand.schemas import PLAYER_FIELDS, POST_FIELDS, write_schema_files  # noqa: E402

SRC = "https://example.org/SYNTHETIC-source"
PLAYERS = [
    # id, name, dob, club, category, on_snapshot, m_start, m_end, verified_through, tx_notes, handle, h_status, acct_type
    ("SYN-P01", "SYNTHETIC Player Alpha", "2004-05-10", "Synthetic FC", "Senior", "yes", "", "", "2026-07-31", "", "synthetic_alpha", "verified", "business"),
    ("SYN-P02", "SYNTHETIC Player Bravo", "2002-03-02", "Synthetic FC", "Supplemental", "yes", "", "", "2026-07-31", "", "synthetic_bravo", "verified", "creator"),
    ("SYN-P03", "SYNTHETIC Player Charlie", "2002-03-01", "Example United", "Senior", "yes", "", "", "2026-07-31", "", "synthetic_charlie", "verified", "creator"),
    ("SYN-P04", "SYNTHETIC Player Delta", "2008-03-01", "Example United", "Supplemental", "yes", "", "", "2026-07-31", "", "synthetic_delta", "verified", "personal"),
    ("SYN-P05", "SYNTHETIC Player Echo", "2008-03-02", "Example United", "Supplemental", "yes", "", "", "2026-07-31", "", "synthetic_echo", "verified", "unknown"),
    ("SYN-P06", "SYNTHETIC Player Foxtrot", "2006-07-20", "Placeholder SC", "Off-roster Homegrown", "yes", "", "", "2026-07-31", "", "synthetic_foxtrot", "verified", "creator"),
    ("SYN-P07", "SYNTHETIC Player Golf", "2005-11-11", "Placeholder SC", "Senior", "yes", "2026-02-26", "2026-05-15", "", "SYNTHETIC: loaned out 2026-05-15", "synthetic_golf", "verified", "business"),
    ("SYN-P08", "SYNTHETIC Player Hotel", "", "Placeholder SC", "Senior", "yes", "", "", "2026-07-31", "", "synthetic_hotel", "verified", "creator"),
    ("SYN-P09", "SYNTHETIC Player India", "2003-01-15", "Synthetic FC", "Senior", "yes", "", "", "2026-07-31", "", "", "unverified", "unknown"),
    ("SYN-P10", "SYNTHETIC Player Juliet", "2001-09-09", "Synthetic FC", "Senior", "yes", "", "", "2026-06-30", "", "synthetic_juliet", "verified", "business"),
]

P = "https://www.instagram.com/p/"
R = "https://www.instagram.com/reel/"
POSTS = [
    # provider_post_id, permalink, handle, timestamp, caption, media_type, mpt, likes, comments, views, captured, followers
    ("17900000000000001", P + "zzSYN_0001/", "synthetic_alpha", "2026-03-01T00:00:00Z", "SYNTHETIC matchday vibes", "IMAGE", "FEED", "1200", "45", "", "2026-12-01T12:00:00Z", "50000"),
    ("17900000000000002", P + "zzSYN_0002/", "synthetic_alpha", "2026-07-31T23:59:59Z", "SYNTHETIC recovery session #training", "CAROUSEL_ALBUM", "FEED", "0", "0", "", "2026-12-01T12:00:00Z", "50000"),
    ("17900000000000003", P + "zzSYN_0003/", "synthetic_alpha", "2026-08-01T00:00:00Z", "SYNTHETIC out of window (exclusive end)", "IMAGE", "FEED", "10", "1", "", "2026-12-01T12:00:00Z", "50000"),
    ("17900000000000004", P + "zzSYN_0004/", "synthetic_alpha", "2026-02-28T23:59:59Z", "SYNTHETIC before window", "IMAGE", "FEED", "10", "1", "", "2026-12-01T12:00:00Z", "50000"),
    ("17900000000000005", R + "zzSYN_0005/", "synthetic_alpha", "2026-04-10T18:30:00Z", "SYNTHETIC new boots day #ad @examplebrand use code SYNTH10", "VIDEO", "REELS", "3400", "120", "88000", "2026-12-01T12:00:00Z", "50000"),
    ("17900000000000006", P + "zzSYN_0006/", "synthetic_bravo", "2026-05-02T14:00:00Z", "SYNTHETIC coffee with @examplecoffee", "IMAGE", "FEED", "", "30", "", "2026-12-01T12:00:00Z", "12000"),
    ("17900000000000007", P + "zzSYN_0007/", "synthetic_bravo", "2026-05-20T14:00:00Z", "SYNTHETIC community clinic with kids", "IMAGE", "FEED", "800", "", "", "2026-12-01T12:00:00Z", "12000"),
    ("17900000000000008", P + "zzSYN_0008/", "synthetic_bravo", "2026-06-01T09:00:00Z", "SYNTHETIC story should be excluded", "IMAGE", "STORY", "1", "1", "", "2026-12-01T12:00:00Z", "12000"),
    ("17900000000000006", P + "zzSYN_0006/", "synthetic_bravo", "2026-05-02T14:00:00Z", "SYNTHETIC duplicate row of 0006", "IMAGE", "FEED", "", "30", "", "2026-12-01T12:00:00Z", "12000"),
    ("17900000000000009", P + "zzSYN_0009/", "synthetic_golf", "2026-04-01T12:00:00Z", "SYNTHETIC last game before loan", "IMAGE", "FEED", "500", "20", "", "2026-12-01T12:00:00Z", "8000"),
    ("17900000000000010", P + "zzSYN_0010/", "synthetic_golf", "2026-06-01T12:00:00Z", "SYNTHETIC first game on loan", "IMAGE", "FEED", "450", "18", "", "2026-12-01T12:00:00Z", "8000"),
    ("17900000000000011", P + "zzSYN_0011/", "synthetic_juliet", "2026-07-15T12:00:00Z", "SYNTHETIC holiday fit check link in bio", "IMAGE", "FEED", "2200", "90", "", "2026-12-01T12:00:00Z", "0"),
    ("17900000000000012", R + "zzSYN_0012/", "synthetic_delta", "2026-03-15T20:00:00Z", "SYNTHETIC first pro goal!!", "VIDEO", "REELS", "9000", "400", "", "2026-12-01T12:00:00Z", "3000"),
    ("17900000000000013", P + "zzSYN_0013/", "synthetic_delta", "2026-03-20T20:00:00", "SYNTHETIC naive timestamp row (should be rejected unless tz given)", "IMAGE", "FEED", "10", "2", "", "2026-12-01T12:00:00Z", "3000"),
    ("1.79E+16", P + "zzSYN_0014/", "synthetic_delta", "2026-03-21T20:00:00Z", "SYNTHETIC corrupted ID row", "IMAGE", "FEED", "10", "2", "", "2026-12-01T12:00:00Z", "3000"),
    ("17900000000000015", P + "zzSYN_0015/", "synthetic_unknown_handle", "2026-03-22T20:00:00Z", "SYNTHETIC unmatched handle", "IMAGE", "FEED", "10", "2", "", "2026-12-01T12:00:00Z", "3000"),
    ("17900000000000016", P + "zzSYN_0016/", "synthetic_bravo", "2026-07-04T16:00:00Z", "SYNTHETIC kit launch with the club sponsor #partner", "IMAGE", "FEED", "1.2K", "10", "", "2026-12-01T12:00:00Z", "12000"),
]

PLAYER_HEADERS = ["player_id", "full_name", "dob", "club", "roster_category", "on_roster_snapshot", "membership_start",
                  "membership_end", "membership_verified_through", "roster_source_url", "dob_source_url", "transaction_notes",
                  "transaction_source_url", "instagram_handle", "handle_verification_source", "handle_verification_status",
                  "account_type", "is_synthetic"]
POST_HEADERS = ["provider_post_id", "permalink", "author_handle", "timestamp", "caption", "media_type", "media_product_type",
                "likes", "comments", "views", "captured_at", "followers_snapshot", "followers_snapshot_at", "raw_source_ref", "is_synthetic"]


def main():
    fx = ROOT / "fixtures"
    fx.mkdir(exist_ok=True)
    with open(fx / "SYNTHETIC_players.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(PLAYER_HEADERS)
        for (pid, name, dob, club, cat, snap, ms, me, vt, tx, h, hs, at) in PLAYERS:
            w.writerow([pid, name, dob, club, cat, snap, ms, me, vt, SRC + "/roster", SRC + "/dob" if dob else "", tx,
                        SRC + "/tx" if tx else "", h, SRC + "/handle" if h else "", hs, at, "TRUE"])
    with open(fx / "SYNTHETIC_posts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(POST_HEADERS)
        for i, (pid, link, h, ts, cap, mt, mpt, l, c, v, cap_at, fol) in enumerate(POSTS, start=1):
            w.writerow([pid, link, h, ts, cap, mt, mpt, l, c, v, cap_at, fol, cap_at, f"SYNTHETIC-row-{i}", "TRUE"])
    # A differently-shaped SYNTHETIC "vendor" export, to exercise column mapping (not a real vendor schema).
    with open(fx / "SYNTHETIC_vendor_export.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Post URL", "Author", "Published (UTC)", "Post Text", "Type", "Likes", "Comments", "Exported At", "Synthetic"])
        w.writerow([P + "zzSYN_0001/", "@synthetic_alpha", "2026-03-01T00:00:00Z", "SYNTHETIC matchday vibes", "photo", "1250", "47", "2026-12-10T09:00:00Z", "yes"])
        w.writerow([P + "zzSYN_0101/", "@synthetic_bravo", "2026-06-12T10:00:00Z", "SYNTHETIC training camp", "carousel", "640", "12", "2026-12-10T09:00:00Z", "yes"])

    # Blank templates (headers + one illustrative SYNTHETIC row) in CSV and XLSX, IDs typed as text.
    tpl = ROOT / "templates"
    tpl.mkdir(exist_ok=True)
    for entity, specs, headers, example in (
            ("players", PLAYER_FIELDS, PLAYER_HEADERS, ["SYN-P99", "SYNTHETIC Example Name", "2004-01-31", "Example Club", "Senior", "yes", "", "", "2026-07-31", SRC, SRC, "", "", "", "", "unverified", "unknown", "TRUE"]),
            ("posts", POST_FIELDS, POST_HEADERS, ["17900000000000099", P + "zzSYN_0099/", "synthetic_example", "2026-03-05T18:22:11Z", "SYNTHETIC caption", "IMAGE", "FEED", "100", "5", "", "2026-12-01T12:00:00Z", "1000", "2026-12-01T12:00:00Z", "", "TRUE"])):
        with open(tpl / f"import_template_{entity}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(headers)
            w.writerow(example)
        wb = Workbook()
        ws = wb.active
        ws.title = entity
        ws.append(headers)
        ws.append(example)
        for row in ws.iter_rows():
            for cell in row:
                cell.number_format = "@"
        d = wb.create_sheet("field_guide")
        d.append(["field", "type", "required", "description"])
        for s in specs:
            d.append([s.name, s.kind, "yes" if s.required else "no", s.description])
        wb.save(tpl / f"import_template_{entity}.xlsx")

    write_schema_files(ROOT / "schemas")
    mapping = {"_comment": "SYNTHETIC example mapping. Replace only after inspecting an authorized sample export.",
               "provider": "vendor:SYNTHETIC_EXAMPLE",
               "mapping": {"permalink": "Post URL", "author_handle": "Author", "timestamp": "Published (UTC)",
                           "caption": "Post Text", "media_type": "Type", "likes": "Likes", "comments": "Comments",
                           "captured_at": "Exported At", "is_synthetic": "Synthetic"}}
    (ROOT / "mappings").mkdir(exist_ok=True)
    (ROOT / "mappings" / "vendor_mapping_SYNTHETIC_EXAMPLE.json").write_text(json.dumps(mapping, indent=2) + "\n", encoding="utf-8")
    print("fixtures, templates, schemas and example mapping written")


if __name__ == "__main__":
    main()

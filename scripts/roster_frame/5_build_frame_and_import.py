"""Turn the verified roster frame into (a) a full audit sheet and (b) the app's players import file."""
import csv, re, sys, unicodedata, collections
from datetime import date
from openpyxl import Workbook
from openpyxl.styles import Font
ART = "https://www.mlssoccer.com/news/major-league-soccer-unveils-club-roster-profiles-following-2026-roster-compliance"
BOX = "https://mlssoccer.box.com/s/8rlpwuftshm29fhixg9w08q834j491wp"
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
def age_on(d, ref=date(2026, 3, 1)):
    return ref.year - d.year - ((ref.month, ref.day) < (d.month, d.day))
def abbr(club):
    w = [x for x in re.sub(r"[^A-Z ]", "", unicodedata.normalize("NFKD", club).encode("ascii", "ignore").decode().upper()).split() if x not in {"FC", "CF", "SC"}]
    return "".join(x[0] for x in w)[:4] if len(w) > 1 else w[0][:4]
seq = collections.Counter()
frame, imp = [], []
for r in rows:
    a = abbr(r["club"]); seq[a] += 1
    pid = f"MLS26-{a}-{seq[a]:03d}"
    if r["mls_check"] == "DISAGREES_with_wikidata":
        dob, src, dsrc = "", "", f"CONFLICT wikidata={r['dob']} mls_page={r['mls_dob']}: verify manually"
    elif r["mls_check"] == "no_wikidata_dob" and r.get("mls_page_club_check") == "club_NOT_on_profile_verify_identity":
        dob, src, dsrc = r["mls_dob"], "", "mls_page_identity_unconfirmed (club differs): verify"
    elif r["mls_dob"]:
        dob, src, dsrc = r["mls_dob"], r["mls_page_url"], ("official_mls_page+wikidata_agree" if r["mls_check"] == "agrees_with_wikidata" else "official_mls_page")
    elif r["dob"]:
        dob, src, dsrc = r["dob"], r["wikidata_id"], "wikidata_only_unverified"
    else:
        dob, src, dsrc = "", "", "missing"
    age = age_on(date.fromisoformat(dob)) if dob else ""
    off = r["roster_section"].startswith("Off-roster")
    cat = "Off-roster Homegrown (Unavailable)" if off and "Homegrown" in r["roster_designation"] else (
          "Off-roster (Unavailable)" if off else r["roster_section"] + (f"; {r['roster_designation']}" if r["roster_designation"] else ""))
    if not dob or not src: band = "DOB missing/unconfirmed - verify manually"
    elif off: band = "ineligible: off-roster (not first team)"
    elif 18 <= age <= 23: band = "candidate 18-23" + (" (loan/unavailable: review)" if r["current_status"] else "")
    else: band = f"ineligible: age {age}"
    fr = {"player_id": pid, "full_name": r["full_name"], "club": r["club"].title(), "roster_section": r["roster_section"],
          "roster_designation": r["roster_designation"], "current_status_feb26": r["current_status"], "dob": dob,
          "age_at_2026_03_01": age, "dob_source": dsrc, "dob_source_url": src, "wikidata_dob": r["dob"], "mls_page_dob": r["mls_dob"],
          "dob_cross_check": r["mls_check"], "mls_page_identity_check": r.get("mls_page_club_check", ""), "wikidata_id": r["wikidata_id"], "instagram_lead_UNVERIFIED": r["wikidata_instagram_lead"],
          "screening_result": band}
    frame.append(fr)
    imp.append({"player_id": pid, "full_name": r["full_name"], "dob": dob, "club": r["club"].title(), "roster_category": cat,
                "on_roster_snapshot": "yes", "membership_start": "", "membership_end": "", "membership_verified_through": "",
                "roster_source_url": BOX, "dob_source_url": src, "transaction_notes": r["current_status"] and f"Feb 26 snapshot status: {r['current_status']}",
                "transaction_source_url": BOX if r["current_status"] else "", "instagram_handle": "", "handle_verification_source": "",
                "handle_verification_status": "unverified", "account_type": "unknown", "is_synthetic": "FALSE"})
wb = Workbook(); ws = wb.active; ws.title = "README"
for line in ["MLS 2026 sampling frame (all 894 players on the Feb 26, 2026 club roster profiles)",
             f"Roster source: {ART} -> {BOX} ('Club Roster Profiles_Feb 2026.pdf', static as of Feb 26, 2026)",
             "DOB: official mlssoccer.com player page where found (date of record); otherwise Wikidata (open data) flagged 'wikidata_only_unverified'.",
             "Age = completed years on 2026-03-01. Candidates 18-23 still need: transactions through Mar 1 and during Mar-Jul, and a VERIFIED Instagram handle.",
             "instagram_lead_UNVERIFIED comes from Wikidata and must NOT be used until confirmed on an official/verified source.",
             f"Built {date.today().isoformat()} from public sources; no Instagram data was collected."]:
    ws.append([line])
ws["A1"].font = Font(bold=True)
for name, data in (("frame_all_894", frame), ("candidates_18_23", [f for f in frame if f["screening_result"].startswith("candidate")]),
                   ("needs_manual_DOB", [f for f in frame if f["screening_result"].startswith("DOB")])):
    s = wb.create_sheet(name); s.append(list(frame[0])); [c.__setattr__("font", Font(bold=True)) for c in s[1]]
    for f in data:
        s.append([str(v) if k in ("player_id", "dob", "wikidata_dob", "mls_page_dob") else v for k, v in f.items()])
        for c in s[s.max_row]: c.number_format = "@" if isinstance(c.value, str) else c.number_format
    s.freeze_panes = "A2"
wb.save(sys.argv[2])
with open(sys.argv[3], "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(imp[0])); w.writeheader(); w.writerows(imp)
print(collections.Counter(f["screening_result"].split(" (")[0] if f["screening_result"].startswith("candidate") else f["screening_result"].split(":")[0] for f in frame))
print("candidates with loan/unavailable flag:", sum("review" in f["screening_result"] for f in frame))
print("dob sources:", collections.Counter(f["dob_source"] for f in frame))

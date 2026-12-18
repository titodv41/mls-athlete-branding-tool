import csv, re, time, subprocess, sys, unicodedata, collections
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
def toks(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return [t for t in re.findall(r"[a-z]+", s) if t not in {"fc", "cf", "sc", "football", "club", "city", "new", "united", "real"}]
n = collections.Counter()
for r in rows:
    r["mls_page_club_check"] = ""
    if r["mls_check"] != "no_wikidata_dob":
        continue
    html = subprocess.run(["curl", "-sL", "--max-time", "20", "-H", "User-Agent: Mozilla/5.0 (academic research roster verification)", r["mls_page_url"]],
                          capture_output=True, text=True).stdout
    flat = unicodedata.normalize("NFKD", html).encode("ascii", "ignore").decode().lower()
    m = re.search(r'mls-o-masthead__text[^>]*>(.*?)</div>', flat, re.S)
    masthead = m.group(1) if m else ""
    bio2026 = " ".join(re.findall(r"2026 \(([^)]{2,60})\)", flat))
    key = toks(r["club"]) or [r["club"].lower()]
    if all(k in masthead for k in key):
        r["mls_page_club_check"] = "club_in_profile_header"
    elif all(k in bio2026 for k in key):
        r["mls_page_club_check"] = "club_in_2026_bio_line"
    else:
        r["mls_page_club_check"] = "club_NOT_on_profile_verify_identity"
    n[r["mls_page_club_check"]] += 1
    time.sleep(1)
w = csv.DictWriter(open(sys.argv[2], "w", newline="", encoding="utf-8"), fieldnames=list(rows[0]))
w.writeheader(); w.writerows(rows)
print(n)
for r in rows:
    if r["mls_page_club_check"] == "club_NOT_on_profile_verify_identity": print("  verify:", r["full_name"], "|", r["club"], "|", r["mls_page_url"])

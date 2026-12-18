import csv, re, time, unicodedata, subprocess, sys
from datetime import date
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
def slug(n):
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", n).strip("-")
def near(d):
    d = date.fromisoformat(d)
    return any(abs((d - date(y, 3, 1)).days) <= 31 for y in (2002, 2008))
def need(r):
    a = r["age_at_2026_03_01"]
    return (a == "") or (17 <= int(a) <= 24) or (r["dob"] and near(r["dob"]))
todo = [r for r in rows if need(r)]
print("pages to check:", len(todo), flush=True)
for i, r in enumerate(rows):
    r.update(mls_page_url="", mls_dob="", mls_check="not_checked")
    if r not in todo:
        continue
    url = f"https://www.mlssoccer.com/players/{slug(r['full_name'])}/"
    out = subprocess.run(["curl", "-sL", "--max-time", "20", "-H", "User-Agent: Mozilla/5.0 (academic research roster verification)",
                          "-w", "\n%{http_code}", url], capture_output=True, text=True).stdout
    code = out.rsplit("\n", 1)[-1]
    m = re.search(r"Date of Birth\s*</[^>]+>\s*<[^>]+>\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", out)
    if code == "200" and m:
        club_ok = True
        r.update(mls_page_url=url, mls_dob=date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat())
        r["mls_check"] = "agrees_with_wikidata" if r["mls_dob"] == r["dob"] else ("no_wikidata_dob" if not r["dob"] else "DISAGREES_with_wikidata")
    else:
        r["mls_check"] = f"page_not_found_http_{code}" if code != "200" else "page_has_no_dob"
    time.sleep(1)
w = csv.DictWriter(open(sys.argv[2], "w", newline="", encoding="utf-8"), fieldnames=list(rows[0]))
w.writeheader(); w.writerows(rows)
import collections
print(collections.Counter(r["mls_check"] for r in rows))

import csv, sys, unicodedata, re, collections
from datetime import date
def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", "", s.replace("-", " ")).split()
def key(s): return " ".join(norm(s))
def club_key(s):
    t = set(norm(s)) - {"fc", "cf", "sc", "football", "club", "soccer", "city"}
    return t
roster = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
wd = list(csv.DictReader(open(sys.argv[2], encoding="utf-8")))
by_name = collections.defaultdict(list)
for w in wd:
    by_name[key(w["playerLabel"])].append(w)
def age_on(dob, ref=date(2026, 3, 1)):
    y = ref.year - dob.year
    return y - ((ref.month, ref.day) < (dob.month, dob.day))
out, stats = [], collections.Counter()
for r in roster:
    cands = by_name.get(key(r["full_name"]), [])
    ents = {}
    for c in cands:
        ents.setdefault(c["player"], []).append(c)
    if len(ents) > 1:  # disambiguate by club
        ck = club_key(r["club"])
        ents = {e: v for e, v in ents.items() if any(club_key(x["teamLabel"]) & ck for x in v)} or ents
    rec = dict(r, wikidata_id="", dob="", dob_precision="", age_at_2026_03_01="", wikidata_instagram_lead="", dob_match="")
    if len(ents) == 1:
        (e, v), = ents.items()
        dobs = {(x["dob"][:10], x["prec"]) for x in v}
        if len(dobs) == 1:
            d, prec = dobs.pop()
            rec.update(wikidata_id=e, dob_precision="day" if prec == "11" else f"precision_{prec}",
                       wikidata_instagram_lead=";".join(sorted({x["ig"] for x in v if x["ig"]})))
            if prec == "11":
                dd = date.fromisoformat(d)
                rec.update(dob=d, age_at_2026_03_01=age_on(dd), dob_match="matched_day_precision")
            else:
                rec["dob_match"] = "matched_imprecise_date"
        else:
            rec["dob_match"] = "conflicting_dobs_in_wikidata"; rec["wikidata_id"] = e
    elif len(ents) > 1:
        rec["dob_match"] = "ambiguous_name"
    else:
        rec["dob_match"] = "not_found"
    stats[rec["dob_match"]] += 1
    out.append(rec)
w = csv.DictWriter(open(sys.argv[3], "w", newline="", encoding="utf-8"), fieldnames=list(out[0]))
w.writeheader(); w.writerows(out)
print(stats)
ages = collections.Counter()
for r in out:
    a = r["age_at_2026_03_01"]
    if a != "":
        ages["18-23" if 18 <= a <= 23 else ("<18" if a < 18 else ">23")] += 1
print("age bands among matched:", ages)
elig = [r for r in out if r["age_at_2026_03_01"] != "" and 18 <= r["age_at_2026_03_01"] <= 23]
print("18-23 by section:", collections.Counter(r["roster_section"] for r in elig))
print("18-23 with loan/unavailable status:", sum(1 for r in elig if r["current_status"]))
print("18-23 with a Wikidata IG lead:", sum(1 for r in elig if r["wikidata_instagram_lead"]))

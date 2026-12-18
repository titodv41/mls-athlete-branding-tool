import re, sys, csv, collections
txt = open(sys.argv[1], encoding="utf-8").read().splitlines()
SECTIONS = {"SENIOR ROSTER": "Senior", "SUPPLEMENTAL ROSTER": "Supplemental", "SUPPLEMENTAL SPOT 31": "Supplemental Spot 31"}
club = section = None
rows, unknown_headers = [], collections.Counter()
for raw in txt:
    m = re.match(r"^\s*(.+?) \| ROSTER PROFILE \(as of (.+?)\)", raw)
    if m:
        club, section = m.group(1).strip(), None
        continue
    if club is None:
        continue
    left = raw[:100].rstrip()
    head = left.strip()
    first = re.split(r"\s{2,}", head)[0]
    if first.startswith("OFF-ROSTER"):
        section = "Off-roster " + first[len("OFF-ROSTER"):].strip(" ()").title()
        continue
    if first in SECTIONS:
        section = SECTIONS[first]
        continue
    if first == "NAME":
        continue
    if not left or left[0] == " " or section is None or head.startswith(("NAME", "Roster Construction")):
        if left and left[0] != " " and re.match(r"^[A-Z][A-Z ]+$", head):
            unknown_headers[head] += 1
        continue
    parts = re.split(r"\s{2,}", left)
    name = parts[0]
    rest = parts[1:]
    desig = next((p for p in rest if re.search(r"Designated|U22|TAM|Homegrown|Generation", p)), "")
    status = next((p for p in rest if re.search(r"Loan|Unavailable|Injur|Season", p, re.I)), "")
    years = [p for p in rest if re.search(r"\d{4}", p) and p not in (desig, status)]
    rows.append({"club": club, "roster_section": section, "full_name": name, "roster_designation": desig,
                 "current_status": status, "contract_thru": years[0] if years else "",
                 "option_years": years[1] if len(years) > 1 else ""})
w = csv.DictWriter(open(sys.argv[2], "w", newline="", encoding="utf-8"), fieldnames=list(rows[0]))
w.writeheader(); w.writerows(rows)
c = collections.Counter(r["club"] for r in rows)
print("clubs:", len(c), "players:", len(rows))
print("per club min/max:", min(c.values()), max(c.values()))
print(collections.Counter(r["roster_section"] for r in rows))
print("status:", collections.Counter(r["current_status"] for r in rows if r["current_status"]))
print("unrecognised all-caps lines:", dict(unknown_headers))

#!/usr/bin/env bash
# Rebuild the MLS 2026 sampling frame from public sources. Needs: curl, pdftotext (poppler), python3 + openpyxl.
# Usage: bash scripts/roster_frame/run.sh data/roster_frame      (~15 min; MLS pages fetched at 1 request/second)
set -euo pipefail
OUT="${1:-data/roster_frame}"; HERE="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$OUT"; cd "$OUT"
SHARE=8rlpwuftshm29fhixg9w08q834j491wp
curl -sL "https://mlssoccer.box.com/s/$SHARE" -o box.html
FID=$(grep -oE '"typedID":"f_[0-9]+"' box.html | head -1 | grep -oE '[0-9]+')
curl -sL "https://mlssoccer.box.com/index.php?rm=box_download_shared_file&shared_name=$SHARE&file_id=f_$FID" -o roster.pdf
sha256sum roster.pdf > roster.pdf.sha256
pdftotext -layout roster.pdf roster.txt
python3 "$HERE/1_parse_roster_pdf.py" roster.txt roster_feb26.csv
curl -s -G https://query.wikidata.org/sparql --data-urlencode "query@$HERE/wikidata_mls_players.rq" \
  -H "Accept: text/csv" -H "User-Agent: research-roster-check/0.1 (academic research tool)" -o wikidata.csv
python3 "$HERE/2_match_wikidata.py" roster_feb26.csv wikidata.csv roster_matched.csv
python3 "$HERE/3_verify_mls_pages.py" roster_matched.csv roster_verified.csv
python3 "$HERE/4_check_page_identity.py" roster_verified.csv roster_verified2.csv
python3 "$HERE/5_build_frame_and_import.py" roster_verified2.csv MLS_2026_sampling_frame.xlsx players_import_MLS2026.csv
echo "Done: $OUT/MLS_2026_sampling_frame.xlsx and $OUT/players_import_MLS2026.csv"

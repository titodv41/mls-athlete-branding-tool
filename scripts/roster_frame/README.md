# Roster sampling frame (public sources only, no Instagram data)

Builds the 2026 MLS sampling frame and a players import file for the app.

1. **Roster:** the official "Club Roster Profiles_Feb 2026.pdf" (static as of Feb 26, 2026), linked from the MLS release. It has 894 players across 30 clubs: Senior, Supplemental, Supplemental Spot 31 and Off-roster (Unavailable) sections, plus the loan/injury status columns. **The PDF has no dates of birth.**
2. **First-pass DOB:** one Wikidata SPARQL query (open CC0 data). Names are matched within MLS-club players, and only day-precision dates are used.
3. **DOB of record:** the official mlssoccer.com player page, fetched at 1 request/second (robots.txt allows `/players/`). This runs for every player Wikidata places at age 17–24, anyone born within 31 days of a cutoff, and every unresolved player. Players Wikidata places at 25 or older are not re-checked (their source stays Wikidata), since a days-level error can't bring them into range.
4. **Conflicts:** any Wikidata/MLS disagreement blanks the DOB, so the app flags it for manual review. In the Dec 2026 run there were 14, including day/month swaps and one name collision.
5. **Identity check:** a date found only on the MLS page is used only if the profile header (or the "2026 (Club)" bio line) names the same club. Otherwise it is flagged.

Run: `bash scripts/roster_frame/run.sh data/roster_frame`. Output goes to `data/`, which git ignores.

Still manual: transactions through Mar 1 and during Mar–Jul, and **verified Instagram handles**. Wikidata handle leads are kept as `instagram_lead_UNVERIFIED` and must not be imported as verified.

# STATUS (2026-12-18)

## Implemented and tested (offline, synthetic data only)
`python -m pytest`: **62 passed**. The Streamlit app launches and all 5 pages render with no exceptions (checked headlessly and in a browser).

| Area | Tested behaviour |
|---|---|
| Age / eligibility | Age on 2026-03-01 at the 18/23 boundaries and Feb-29 birthdays. Off-roster Homegrown flagged ineligible. Loans, transfers, missing DOB or missing source flagged for review. Researcher decisions survive a re-import. |
| Window | Start inclusive, end exclusive (`2026-08-01T00:00:00Z`). A non-UTC study timezone is converted and documented. |
| Counts | Zero vs missing kept apart. `1.2K`, negatives and decimals rejected. Engagement is never imputed; zero followers gives blank. |
| Import | Schema/mapping validation, preview before commit, SHA-256 re-import block, required authorization note, naive timestamps rejected unless a timezone is given, unmatched handles rejected, stories excluded, in-file duplicates. |
| IDs | Text throughout. Scientific-notation, float and >15-digit numeric cells rejected. The Excel round trip keeps 17-digit IDs as text (`@` format). |
| Dedup / provenance | The same post from two providers gives one post with two observations. The first source's caption is never overwritten. |
| Business Discovery (mocked HTTP) | Cursor pagination with `media.after()`, local window filtering, repeated cursor, max-page bound, mid-run error gives partial, handle lookup failure (not_accessible, not "no posts"), zero posts, hidden likes, `media_count` gap, dropping and documenting an unsupported optional field, bounded backoff, rate limit exhausted, usage-header stop, invalid token (redacted, run aborted), missing or placeholder token, live gate. |
| Coding | κ against a textbook example (0.40), undefined/small-n caveats, a tag alone is never confirmed, independent vs adjudicated rows kept, audit log, AI hook disabled. |
| Export | XLSX with all tabs, SYNTHETIC banner, UTF-8 CSV zip, captions excludable, one row per post. |

## Blocked: needs permissions, not code
1. **Ethics / IRB clearance and supervisor approval.** No real data has been collected or imported.
2. **Business Discovery live access:** a researcher-authorized professional IG account linked to a Facebook Page, a Meta app, and a token with `instagram_basic`, `instagram_manage_insights` and `pages_read_engagement` (+ `ads_read`/`ads_management` for Business Manager roles). App review and access level are unconfirmed. **No live run has been attempted; live data access is UNVERIFIED.**
3. **Atlas Lab / Brandwatch:** unknown whether UF's license includes post-level exports for non-owned athlete accounts. A representative authorized sample export is needed before writing a vendor mapping.
4. **Meta Content Library:** needs an application (about 4–6 weeks) and runs only in Meta's secure environment. Raw data cannot be exported.

## Still to validate
- **Pagination syntax:** the `media.after(<cursor>)` field-expansion form is not shown verbatim on the Business Discovery page (which confirms cursors but no next/previous URLs). Confirm in Meta's Postman workspace during the first authorized call.
- Real error codes for unknown or personal handles. All non-auth, non-rate-limit lookup errors are currently classed `not_accessible`.
- Whether `view_count` and `media_product_type` are returned for every account at v27.0. A fallback exists.
- **Roster source:** the MLS profiles (Box link, static as of Feb 26) cover off-roster Homegrown players but **may not include DOB**. Every DOB needs its own cited source, and transactions need checking through March 1 and during the window.
- **Measurement timing:** the window closed on 2026-07-31. Any collection now measures cumulative counts months after posting, with longer exposure for earlier posts, and follower counts as of today. Report `capture_lag_days`, and make no claims about engagement at publication.
- **Time-sensitive:** Brandwatch advertises up to 400 days of history, so March 2026 posts may drop out around 2027-04-05.
- Business Discovery covers only Business/Creator accounts. Personal and age-gated players will be excluded and must be reported, not dropped silently.
- The codebook (`0.1.0-provisional`) needs supervisor review and a pilot double-coding round before κ means anything.

## Roster sampling frame (built 2026-12-18, public sources only)
`scripts/roster_frame/` rebuilds it. Result of the Dec 18 run:
- 894 players on the Feb 26 MLS roster profiles (30 clubs). The PDF has **no DOB**.
- DOB of record from official mlssoccer.com pages. 328 agree with Wikidata, 106 are MLS-only (club confirmed), 14 conflicts are blanked for manual review, and 71 have a missing or unconfirmed DOB.
- 304 on-roster candidates aged 18–23 on 2026-03-01, of which 51 have a loan or unavailable status to review. App suggestion after import: 253 eligible, 108 needs review, 533 ineligible.
- **No Instagram handles are verified yet** (30 unverified Wikidata leads among the candidates). Transactions during Mar–Jul are not yet checked.

## Next step once authorized
Run the feasibility test on 3–5 verified accounts of different account types, then expand toward 10. Compare against a permitted manual reference for 2–3 accounts. Fill in `docs/feasibility_report_TEMPLATE.md`, including coverage, date completeness, field availability, duplicates and every exclusion.

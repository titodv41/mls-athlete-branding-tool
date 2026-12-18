# Meta Content Library (MCL): secure-environment workflow (documentation only)

**Status: not implemented in this app, by design.** Checked against Meta's MCL pages on 2026-12-18 (API overview, getting-started, IG posts guide, FAQ). Re-verify before applying.

## Why there is no local downloader
- The MCL API runs only inside Meta's **Secure Research Environment** (a JupyterLab cleanroom in an Amazon WorkSpaces Secure Browser).
- FAQ: *"Download or export of Content Library API data from the Secure Research Environment is not permitted."* You also may not upload data into that environment when working with Content Library API data.
- This app therefore never pulls MCL raw data. Only **approved outputs** (for example aggregates allowed under the Meta Research Tools Terms) or **explicitly authorized UI downloads** may enter it, through the vendor-mapping importer with an authorization note.

## Access (verify current terms)
- Apply through Meta's Research Tools Manager as a researcher at a qualified academic institution (accredited, degree-granting, not-for-profit). CASD reviews the application (about 2–3 weeks), then Meta processes it (about 2–3 weeks). No fees.
- Account coverage for Instagram: public professional accounts (business and creator), plus some public personal accounts that are verified or above a follower threshold (v6.0: 100 or more followers; v5.0: 1,000 or more).
- Limits: 60 synchronous calls per minute, 1 asynchronous call per minute, 500,000 records per rolling 7 days. Files in the environment are deleted every 30 days.

## Proposed notebook workflow (inside the secure environment)
1. Search Instagram posts by the researcher-verified **account IDs** of eligible players (at most 250 IDs per query), with `SINCE`/`UNTIL` in UTC set to `2026-03-01T00:00:00Z` and `2026-08-01T00:00:00Z` (exclusive). Confirm in the docs whether the bounds are inclusive or exclusive.
2. Request documented fields only. Verified so far: `id`, `text`, `creation_time`, `multimedia{...}`. **Not yet verified** (the data dictionary page did not load): exact field names for likes, comments, views, owner username, follower count and media type. Read the data dictionary inside the environment before you write any code against those fields.
3. Code posts inside the environment, or compute only the approved aggregates (for example, counts by theme and player-level summaries).
4. Export only outputs that the terms and your approval allow. Record what left the environment, when, and under what approval, then import it here with that note.
5. Do not download multimedia unless the terms explicitly allow it for your project. The IG posts guide mentions `download_multimedia_by_content_ids()`, which sits uneasily with the export ban. Ask Meta.

## Open questions for the supervisor
- Is an MCL application worth starting now as a fallback, if Business Discovery misses personal or age-gated accounts?
- Can coding be done entirely inside the environment, with only aggregates exported?

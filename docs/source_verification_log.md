# Source verification log

Checked 2026-12-18 by fetching the public pages. "Verified" means the page says it. "Not verified" means it could not be confirmed and must be checked before use.

| Source | Verified | Not verified / caveats |
|---|---|---|
| MLS release, Feb 27 2026 ([link](https://www.mlssoccer.com/news/major-league-soccer-unveils-club-roster-profiles-following-2026-roster-compliance)) | Profiles are "static as of Feb. 26, 2026". Roster Compliance was on Feb 20. Profiles cover Senior and Supplemental rosters **and Off-roster Homegrown** players. Unavailable players (loan, Season-Ending Injury list) are marked. All profiles are in one Box link. | Box link holds one 33-page PDF, opened on 2026-12-18. **It has no date of birth column (confirmed)**, so DOB needs a separate cited source per player. Exact designation values are unknown. |
| Business Discovery reference | `GET graph.facebook.com/{ig-user-id}?fields=business_discovery.username(X){...}`. Permissions: `instagram_basic`, `instagram_manage_insights`, `pages_read_engagement` (+ `ads_management`/`ads_read` for Business Manager roles). Business/Creator targets only. Age-gated accounts are not returned. Cursor pagination returns before/after cursors but **no next/previous URLs**. `view_count` is available via Business Discovery. | The `media.after(cursor)` and `media.limit(n)` syntax is **not shown on the page**. Rate limits, app-review requirements and error codes are not documented there. The IG Media page leaves `instagram_manage_insights` out of its permission list. |
| IG Media reference | Latest version is v27.0. `like_count` is omitted when the owner hides likes. Owners can hide likes, comments and views, and the fields are then not returned. `media_product_type` (FEED/REELS/STORY/AD) is Facebook Login only. | Insights metric names. |
| MCL API, IG posts guide, FAQ | See `meta_content_library_workflow.md`. Export of API data is not permitted. | Data dictionary (the page did not load). |
| Brandwatch Instagram page (marketing) | Consumer Research covers public Instagram **Business** accounts with **up to 400 days** of history. Listen covers 12 months of Business/Creator data. | Post-level likes/comments for non-owned accounts. Personal accounts are not mentioned. **What UF's license covers is unknown.** |
| Postman workspace | Not opened. | Use it during the feasibility run to confirm the pagination syntax. |
| Arai et al. 2014; Doyle et al. 2020 | Cited as theoretical starting points only. | The codebook does not reproduce either instrument. |

**Time-sensitive:** with a 400-day history window, posts from March 2026 leave Brandwatch's range in early April 2027 (2026-03-01 + 400 days = 2027-04-05). The 12-month Listen product loses them around March 2027.

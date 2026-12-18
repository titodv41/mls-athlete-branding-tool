# MLS Athlete Branding Research Tool (local, provisional)

A local, reproducible research application for a proposed University of Florida study, supervised by Dr. Norm O'Reilly. It examines how emerging MLS players (aged 18–23 on 2026-03-01) communicate their personal brands on Instagram, and how that content relates to visible engagement and individual sponsorship activation.

**Every design choice is provisional until supervisor and institutional (IRB) review.** No real study data has been collected. Development uses SYNTHETIC fixtures only (invented players, handles and IDs).

## Install and launch

Requires Python 3.11+. Tested here on Python 3.13 on Linux.

```bash
python -m venv .venv
```
```bash
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```
```bash
pip install -r requirements.lock  # exact versions; or: pip install -r requirements.txt
```
```bash
cp .env.example .env              # Windows: copy .env.example .env
```
```bash
streamlit run app.py
```

The app opens at http://localhost:8501 in the **Synthetic demo** database, which is rebuilt from `fixtures/` on first use. Switch to **Study (real data)** in the sidebar only once data permissions exist.

Run the tests:
```bash
python -m pytest
```

Regenerate the fixtures, templates and JSON schemas:
```bash
python scripts/build_fixtures_and_templates.py
```

## Pages
| Page | Purpose |
|---|---|
| Roster | Import a historical roster (CSV/XLSX, with column mapping). Ages are computed on 2026-03-01 and eligibility *suggestions* carry review flags. You edit the decision, reason, verified handle (never guessed), account type and membership dates. |
| Collect | Import authorized CSV/XLSX or vendor exports without a token. Run bounded Business Discovery collections, which stay disabled until `.env`, an approval reference and a confirmation checkbox are all present. Shows run and coverage status. |
| Posts | A searchable grid with player, date, format, membership and missingness filters, permalinks, metrics, provenance, and a review status per record. |
| Review | Per-coder independent coding against the provisional codebook. Rule-based suggestions are shown separately and are never decisions. Adjudication keeps the originals. Cohen's κ is reported with n and caveats. The AI hook is disabled. |
| Export | Timestamped XLSX (Summary, Players, Posts, Coding, Codebook, Coverage, Run Metadata, Data Dictionary, Source Restrictions) or a ZIP of UTF-8 CSVs. IDs are written as text and dates as ISO. |

## Key rules the code enforces
- **Window:** `[2026-03-01T00:00:00Z, 2026-08-01T00:00:00Z)`, defined in `STUDY_TIMEZONE` (default UTC) and stored in UTC. The API is never assumed to return posts in date order; filtering happens locally.
- **Missing ≠ zero:** blank counts stay blank, each with a `*_missing_reason`. Total interactions exist only when likes and comments were both observed. `capture_time_follower_normalized_engagement_pct` needs a positive follower snapshot. It is *not* engagement at publication; see `capture_lag_days`.
- **IDs:** always text. The importer rejects scientific notation, float-converted IDs, and numeric spreadsheet cells over 15 digits.
- **Provenance:** every import stores the file's SHA-256, column mapping, source row, ingestion time and authorization note. Each API capture stores run ID, capture time and follower snapshot time. Duplicate posts merge on `instagram:<shortcode>`, with one observation per source, so nothing is counted twice.
- **Coverage:** `no_posts_returned` is kept distinct from `not_accessible`. Repeated cursors, page bounds, mid-run errors and `media_count` gaps mark a run `partial`. Rate limits and token errors stop the run safely and are logged per account.
- **Sponsorship:** a tag or mention alone is never confirmed sponsorship. `confirmed_observable_evidence` requires evidence plus a disclosure, a paid-partnership marker or an explicit statement.
- **Separation:** the synthetic database accepts only synthetic rows, and the study database refuses them.

## Layout
```
app.py                     Streamlit entry (5 pages in app_pages/)
mlsbrand/                  config, db (SQLite schema), parsing, eligibility, importer,
                           providers/business_discovery.py, collection, coding, engagement, export, demo
schemas/                   versioned JSON import schemas (v1.0.0)
templates/                 import templates (CSV + XLSX with a field guide)
fixtures/                  SYNTHETIC players/posts/vendor export
mappings/                  example vendor column mapping (SYNTHETIC)
docs/                      source verification log, MCL workflow, feasibility report template
tests/                     pytest suite (62 tests, includes headless UI tests)
```

See **STATUS.md** for what is done, blocked and still unvalidated.

# CG Vote

This repository was empty when connected on 2026-12-27. The first commit establishes a source-preserving import pipeline for the public member directory of the Iranian Animation Guild.

## Member source

- Directory: https://www.animationguild.ir/user
- Source organization: انجمن صنفی فیلم‌سازان انیمیشن ایران
- Imported records are source records, not Votera identity-verified accounts.
- Repeated names are preserved as separate source entries. No identity merge is performed from name similarity alone.
- Missing profile details remain empty; no biography, photo, work history, or project is fabricated.

## Run locally

Python 3.11+:

```bash
python -m pip install -r requirements.txt
python scripts/import_members.py
```

The importer writes:
- `data/members.json` — canonical source records
- `data/members.csv` — spreadsheet-friendly export
- `data/members.sqlite3` — SQLite staging database

Use `--details` to visit each linked QR profile and capture its public text. This makes many requests; run it deliberately and respect the source website's availability.

## GitHub Actions

Run the workflow manually from Actions. It refreshes the directory snapshot and commits generated data. Enable the optional profile-detail crawl only when explicitly selected.

## Data status

The workflow code is committed separately from its generated output. The first workflow run is required to populate the full live snapshot. The website source currently lists hundreds of members; the scraper records the exact count returned at runtime.

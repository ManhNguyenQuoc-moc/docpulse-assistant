# DocPulse Assistant

Automated documentation ingestion pipeline that fetches Help Center articles via the Zendesk API, normalizes them into clean Markdown, and delta-syncs them into a **Google Gemini File Search Store** on a daily schedule.

## 1. Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.sample .env
```

Set `GEMINI_API_KEY` (or `API_KEY`) in `.env` (leave `FILE_SEARCH_STORE_NAME` blank — it is auto-created on first run). Never commit `.env` or hard-code keys.

## 2. Run Locally

### Python
```bash
python main.py --scrape-only                     # Scrape & clean Markdown only
python main.py                                   # Full scrape + delta sync to Gemini Vector Store
python ask.py "How do I add a YouTube video?"    # Sanity-check query with citations
pytest -v                                        # Run unit tests (7/7 passing)
```

### Docker
```bash
docker build -t docpulse-sync .
docker run --rm -e API_KEY="your_gemini_api_key" docpulse-sync main.py
```
Runs once, logs `added`, `updated`, `skipped`, `files_embedded`, and `chunks_embedded`, and exits with code `0`.

## 3. Chunking & Delta Sync Strategy

- **Chunking:** Configured via Gemini File Search Store `white_space_config` with `max_tokens_per_chunk=500` and `max_overlap_tokens=50` (10% overlap) — balancing step-by-step procedural context with high retrieval precision.
- **Citation Metadata:** Each `.md` file embeds an `Article URL:` header so the assistant always cites exact article links without hallucinating URLs.
- **Stateless Delta Sync:** Each uploaded document stores `article_id` and SHA-256 `content_hash` (excluding volatile timestamps) in Gemini `custom_metadata`. Each daily run queries store metadata and uploads only `added` or `updated` articles (deleting stale versions first) while skipping unchanged ones.

## 4. Daily Job Deployment & Logs

- **Schedule:** Daily (`0 2 * * *` UTC) via Docker on **GitHub Actions** ([daily-sync.yml](.github/workflows/daily-sync.yml)).
- **Public Job Logs & Artifact:** [GitHub Actions Runs](https://github.com/ManhNguyenQuoc-moc/docpulse-assistant/actions/workflows/daily-sync.yml) · [Last Run Log (`docs/last-run-log.txt`)](docs/last-run-log.txt)

![Daily Job Log](docs/daily-job-log.png)

Delta upload proof (`added=1 | skipped=50 | files_embedded=1 | chunks_embedded=7`):

![Delta Upload Log](docs/delta-upload-log.jpg)

## 5. Assistant Sanity Check

Sample query: *"How do I add a YouTube video?"*

![Assistant Screenshot](docs/screenshot.png)

## 6. Extra Credit (Beyond Core Scope)

- **Live Interactive Demo on Render:** https://docpulse-assistant.onrender.com/ — hosts a 3-tab Streamlit UI (`app.py`) connected to the same Gemini File Search Store so reviewers can test chat live, inspect Markdown data quality & cloud documents, and trigger on-demand delta sync logs without local setup (`streamlit run app.py` or `docker compose up -d --build`).
- **Standalone Data Quality Visualizer:** `python visualize.py` generates an interactive HTML audit report (`docs/data-quality-report.html`).
- **Automated Unit Tests (+5 Bonus):** `pytest -v` verifies HTML-to-Markdown cleaning, hash stability, and stateless `added / updated / skipped` sync logic (also executed inside Docker on every CI run).

![Live Assistant UI on Render](docs/ui-screenshot.png)

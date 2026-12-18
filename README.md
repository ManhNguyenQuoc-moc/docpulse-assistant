# KB Delta Sync Worker

Automated documentation ingestion pipeline that fetches Help Center articles via the Zendesk API, normalizes them into clean Markdown, and delta-syncs them into a **Google Gemini File Search Store** on a daily schedule.

## 1. Setup

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
cp .env.sample .env
```

Set `GEMINI_API_KEY` (or `API_KEY`) in `.env` (leave `FILE_SEARCH_STORE_NAME` blank — it is auto-created on first run). Never commit `.env` or hard-code keys.

## 2. Run Locally

### Python
```bash
# Scrape only (verify Markdown output without calling Gemini)
python main.py --scrape-only

# Full scrape + delta sync to Gemini File Search Store
python main.py

# Sanity-check query against the synced File Search Store
python ask.py "How do I add a YouTube video?"

# Optional: Launch Streamlit chat UI locally (http://localhost:8501)
streamlit run app.py

# Run unit tests
pytest -v
```

### Docker
```bash
# Daily sync job (runs once and exits 0)
docker build -t kb-delta-sync .
docker run --rm -e API_KEY="your_gemini_api_key" kb-delta-sync main.py

# Optional: Launch Streamlit UI via Docker Compose (http://localhost:8501)
docker compose up -d --build
```
Runs once, logs `added`, `updated`, `skipped`, `files_embedded`, and `chunks_embedded`, and exits with code `0`.

## 3. Chunking & Delta Sync Strategy

- **Chunking:** Configured via Gemini File Search Store `white_space_config` with `max_tokens_per_chunk=500` and `max_overlap_tokens=50` (10% overlap). This balances step-by-step procedural context with high retrieval precision while keeping citations focused.
- **Citation Metadata:** Each `.md` file embeds its `Article URL:` header so the assistant always cites exact article links.
- **Stateless Delta Sync:** Each uploaded document stores `article_id` and SHA-256 `content_hash` in Gemini `custom_metadata`. On each daily run, the job queries existing store documents and uploads only `added` or `updated` articles (deleting stale versions before re-uploading) while skipping unchanged ones.

## 4. Daily Job Deployment & Logs

- **Schedule:** Daily (`0 2 * * *` UTC) via Docker container on **GitHub Actions** ([daily-sync.yml](.github/workflows/daily-sync.yml)).
- **Job Logs / Last Run Artifact:** [GitHub Actions Runs](https://github.com/ManhNguyenQuoc-moc/docpulse-assistant/actions/workflows/daily-sync.yml) · [Last Run Log (`docs/last-run-log.txt`)](docs/last-run-log.txt)
- **Live Assistant UI (Extra Credit):** https://docpulse-assistant.onrender.com/

![Daily Job Log](docs/daily-job-log.png)

## 5. Assistant Sanity Check

Sample query: *"How do I add a YouTube video?"*

![Assistant Screenshot](docs/screenshot.png)

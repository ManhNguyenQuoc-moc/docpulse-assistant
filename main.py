"""Daily scraper + Gemini File Search Store delta sync entrypoint."""

from __future__ import annotations

import argparse
import logging
import sys

from src.config import Settings
from src.scraper import ZendeskScraper
from src.vector_store import GeminiVectorStoreSync

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("main")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scrape Zendesk Help Center articles and delta-sync to Gemini File Search Store."
    )
    parser.add_argument(
        "--scrape-only",
        action="store_true",
        help="Only scrape and save clean Markdown files locally (skip Gemini API upload).",
    )
    return parser.parse_args()


def run(scrape_only: bool = False) -> int:
    settings = Settings.from_env(require_api_key=not scrape_only)

    logger.info(
        "Starting scrape from %s (locale=%s, max_articles=%d)...",
        settings.zendesk_base_url,
        settings.zendesk_locale,
        settings.max_articles,
    )
    scraper = ZendeskScraper(
        base_url=settings.zendesk_base_url,
        locale=settings.zendesk_locale,
    )
    articles = scraper.scrape_to_markdown(
        output_dir=settings.output_dir,
        max_articles=settings.max_articles,
    )

    if not articles:
        logger.error("No articles were scraped. Aborting.")
        return 1

    if scrape_only:
        logger.info("Scrape-only mode complete: %d Markdown files saved.", len(articles))
        return 0

    syncer = GeminiVectorStoreSync(
        api_key=settings.api_key,
        store_display_name=settings.store_display_name,
        store_name=settings.store_name,
        chunk_max_tokens=settings.chunk_max_tokens,
        chunk_overlap_tokens=settings.chunk_overlap_tokens,
    )
    stats = syncer.sync(articles)

    print(
        f"RESULT: store={stats.store_name} | "
        f"added={stats.added} | updated={stats.updated} | skipped={stats.skipped} | "
        f"failed={stats.failed} | files_embedded={stats.files_embedded} | "
        f"chunks_embedded={stats.chunks_embedded}"
    )

    if stats.failed > 0 and stats.added == 0 and stats.updated == 0 and stats.skipped == 0:
        return 1
    return 0


def main() -> None:
    args = parse_args()
    try:
        exit_code = run(scrape_only=args.scrape_only)
    except Exception as exc:
        logger.exception("Fatal error during sync job: %s", exc)
        sys.exit(1)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()

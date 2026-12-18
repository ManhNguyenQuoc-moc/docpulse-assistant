"""Zendesk Help Center API scraper that normalizes articles into clean Markdown files."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from src.cleaner import build_article_markdown, make_slug

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScrapedArticle:
    article_id: str
    title: str
    slug: str
    html_url: str
    updated_at: str
    markdown: str
    content_hash: str
    file_path: Path


class ZendeskScraper:
    """Fetches published articles from a Zendesk Help Center public API."""

    def __init__(
        self,
        base_url: str = "https://support.optisigns.com",
        locale: str = "en-us",
        timeout: float = 30.0,
        max_retries: int = 3,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.locale = locale
        self.timeout = timeout
        self.max_retries = max_retries

    def _get_json(self, client: httpx.Client, url: str) -> dict[str, Any]:
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = client.get(url)
                if resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", attempt * 2))
                    logger.warning("Rate limited (429). Sleeping %ss...", retry_after)
                    time.sleep(retry_after)
                    continue
                resp.raise_for_status()
                return resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                wait = attempt * 1.5
                logger.warning(
                    "Request failed (attempt %d/%d): %s — retrying in %.1fs",
                    attempt,
                    self.max_retries,
                    exc,
                    wait,
                )
                time.sleep(wait)
        raise RuntimeError(f"Failed to fetch {url} after {self.max_retries} attempts") from last_exc

    def fetch_raw_articles(
        self,
        max_articles: int = 50,
        ensure_queries: tuple[str, ...] = ("YouTube",),
    ) -> list[dict[str, Any]]:
        """Fetch published, non-empty articles from Zendesk API with pagination."""
        articles_by_id: dict[int, dict[str, Any]] = {}
        next_url: str | None = (
            f"{self.base_url}/api/v2/help_center/{self.locale}/articles.json?per_page=100"
        )

        headers = {"User-Agent": "kb-delta-sync/1.0 (+https://support.optisigns.com)"}
        with httpx.Client(timeout=self.timeout, headers=headers, follow_redirects=True) as client:
            # First ensure key topic articles (e.g. YouTube) are included when capped
            for query in ensure_queries:
                search_url = (
                    f"{self.base_url}/api/v2/help_center/articles/search.json"
                    f"?query={query}&locale={self.locale}&per_page=5"
                )
                try:
                    data = self._get_json(client, search_url)
                    for item in data.get("results", []):
                        if self._is_valid_article(item):
                            articles_by_id[int(item["id"])] = item
                except Exception as exc:
                    logger.warning("Optional search query '%s' failed: %s", query, exc)

            # Paginate main articles list until max_articles is reached
            while next_url and (max_articles <= 0 or len(articles_by_id) < max_articles):
                data = self._get_json(client, next_url)
                for item in data.get("articles", []):
                    if not self._is_valid_article(item):
                        continue
                    articles_by_id[int(item["id"])] = item
                    if max_articles > 0 and len(articles_by_id) >= max_articles:
                        break
                next_url = data.get("next_page")

        logger.info("Fetched %d published articles from Zendesk API.", len(articles_by_id))
        return list(articles_by_id.values())

    @staticmethod
    def _is_valid_article(item: dict[str, Any]) -> bool:
        if item.get("draft") or item.get("outdated"):
            return False
        body = item.get("body")
        return bool(body and isinstance(body, str) and body.strip())

    def scrape_to_markdown(
        self,
        output_dir: Path,
        max_articles: int = 50,
    ) -> list[ScrapedArticle]:
        """Fetch articles, convert each to clean Markdown, and save as <slug>.md."""
        output_dir.mkdir(parents=True, exist_ok=True)
        raw_articles = self.fetch_raw_articles(max_articles=max_articles)

        results: list[ScrapedArticle] = []
        for item in raw_articles:
            article_id = int(item["id"])
            title = str(item.get("title") or f"Article {article_id}").strip()
            html_url = str(item.get("html_url") or "").strip()
            updated_at = str(item.get("updated_at") or "").strip()
            html_body = str(item.get("body") or "")

            markdown, content_hash = build_article_markdown(
                title=title,
                html_url=html_url,
                updated_at=updated_at,
                html_body=html_body,
            )
            slug = make_slug(article_id=article_id, title=title, html_url=html_url)
            file_path = output_dir / f"{slug}.md"
            file_path.write_text(markdown, encoding="utf-8")

            results.append(
                ScrapedArticle(
                    article_id=str(article_id),
                    title=title,
                    slug=slug,
                    html_url=html_url,
                    updated_at=updated_at,
                    markdown=markdown,
                    content_hash=content_hash,
                    file_path=file_path,
                )
            )

        logger.info("Saved %d clean Markdown files to %s", len(results), output_dir)
        return results

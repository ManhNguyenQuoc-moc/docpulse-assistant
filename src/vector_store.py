"""Programmatic Gemini File Search Store uploader with stateless delta sync."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from google import genai

from src.cleaner import estimate_chunk_count
from src.scraper import ScrapedArticle

logger = logging.getLogger(__name__)


@dataclass
class RemoteDocInfo:
    doc_name: str
    article_id: str
    content_hash: str
    updated_at: str


@dataclass
class SyncStats:
    store_name: str
    added: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    files_embedded: int = 0
    chunks_embedded: int = 0


def _extract_metadata_dict(custom_metadata: Any) -> dict[str, str]:
    """Normalize SDK CustomMetadata objects or dicts into a plain key->value mapping."""
    result: dict[str, str] = {}
    if not custom_metadata:
        return result
    for entry in custom_metadata:
        if isinstance(entry, dict):
            key = entry.get("key")
            val = entry.get("string_value")
        else:
            key = getattr(entry, "key", None)
            val = getattr(entry, "string_value", None)
        if key and val is not None:
            result[str(key)] = str(val)
    return result


class GeminiVectorStoreSync:
    """Syncs cleaned Markdown articles to a Gemini File Search Store via API."""

    def __init__(
        self,
        api_key: str,
        store_display_name: str = "optibot-kb-store",
        store_name: str | None = None,
        chunk_max_tokens: int = 500,
        chunk_overlap_tokens: int = 50,
        poll_interval: float = 2.0,
        poll_timeout: float = 180.0,
        client: Any | None = None,
    ) -> None:
        self.store_display_name = store_display_name
        self.store_name = store_name
        self.chunk_max_tokens = chunk_max_tokens
        self.chunk_overlap_tokens = chunk_overlap_tokens
        self.poll_interval = poll_interval
        self.poll_timeout = poll_timeout
        self.client = client if client is not None else genai.Client(api_key=api_key)

    def ensure_store(self) -> str:
        """Return existing File Search Store resource name or create a new one."""
        if self.store_name:
            logger.info("Using configured File Search Store: %s", self.store_name)
            return self.store_name

        for store in self.client.file_search_stores.list():
            if getattr(store, "display_name", None) == self.store_display_name:
                self.store_name = store.name
                logger.info(
                    "Found existing File Search Store '%s': %s",
                    self.store_display_name,
                    self.store_name,
                )
                return self.store_name

        created = self.client.file_search_stores.create(
            config={"display_name": self.store_display_name}
        )
        self.store_name = created.name
        logger.info(
            "Created new File Search Store '%s': %s",
            self.store_display_name,
            self.store_name,
        )
        return self.store_name

    def list_remote_documents(self, store_name: str) -> dict[str, RemoteDocInfo]:
        """Fetch existing documents and their content hashes from the Gemini store."""
        docs_by_article_id: dict[str, RemoteDocInfo] = {}
        for doc in self.client.file_search_stores.documents.list(parent=store_name):
            meta = _extract_metadata_dict(getattr(doc, "custom_metadata", None))
            article_id = meta.get("article_id")
            if not article_id:
                continue
            docs_by_article_id[article_id] = RemoteDocInfo(
                doc_name=doc.name,
                article_id=article_id,
                content_hash=meta.get("content_hash", ""),
                updated_at=meta.get("updated_at", ""),
            )
        logger.info(
            "Found %d tracked documents currently in store %s.",
            len(docs_by_article_id),
            store_name,
        )
        return docs_by_article_id

    def delete_document(self, doc_name: str) -> None:
        """Delete an outdated document from the File Search Store."""
        self.client.file_search_stores.documents.delete(
            name=doc_name,
            config={"force": True},
        )
        logger.info("Deleted outdated remote document: %s", doc_name)

    def upload_article(self, store_name: str, article: ScrapedArticle) -> int:
        """Upload and index a single Markdown file with chunking & metadata config."""
        config = {
            "display_name": f"{article.slug}.md",
            "mime_type": "text/markdown",
            "chunking_config": {
                "white_space_config": {
                    "max_tokens_per_chunk": self.chunk_max_tokens,
                    "max_overlap_tokens": self.chunk_overlap_tokens,
                }
            },
            "custom_metadata": [
                {"key": "article_id", "string_value": article.article_id},
                {"key": "content_hash", "string_value": article.content_hash},
                {"key": "updated_at", "string_value": article.updated_at},
                {"key": "article_url", "string_value": article.html_url},
            ],
        }

        operation = self.client.file_search_stores.upload_to_file_search_store(
            file=str(article.file_path),
            file_search_store_name=store_name,
            config=config,
        )

        deadline = time.monotonic() + self.poll_timeout
        while not getattr(operation, "done", False):
            if time.monotonic() > deadline:
                raise TimeoutError(
                    f"Timed out waiting for indexing operation on {article.slug}.md"
                )
            time.sleep(self.poll_interval)
            operation = self.client.operations.get(operation)

        op_error = getattr(operation, "error", None)
        if op_error:
            raise RuntimeError(f"Indexing failed for {article.slug}.md: {op_error}")

        chunks = estimate_chunk_count(
            article.markdown,
            max_tokens=self.chunk_max_tokens,
            overlap_tokens=self.chunk_overlap_tokens,
        )
        logger.info("Embedded %s.md (~%d chunks)", article.slug, chunks)
        return chunks

    def sync(self, articles: list[ScrapedArticle]) -> SyncStats:
        """Perform delta sync: upload only new or updated articles, skip unchanged."""
        store_name = self.ensure_store()
        remote_docs = self.list_remote_documents(store_name)
        stats = SyncStats(store_name=store_name)

        for article in articles:
            existing = remote_docs.get(article.article_id)

            if existing is None:
                try:
                    chunks = self.upload_article(store_name, article)
                    stats.added += 1
                    stats.files_embedded += 1
                    stats.chunks_embedded += chunks
                except Exception as exc:
                    stats.failed += 1
                    logger.error("Failed to add article %s: %s", article.article_id, exc)
                continue

            if existing.content_hash != article.content_hash:
                try:
                    self.delete_document(existing.doc_name)
                    chunks = self.upload_article(store_name, article)
                    stats.updated += 1
                    stats.files_embedded += 1
                    stats.chunks_embedded += chunks
                except Exception as exc:
                    stats.failed += 1
                    logger.error("Failed to update article %s: %s", article.article_id, exc)
                continue

            stats.skipped += 1

        logger.info(
            "Sync summary | store=%s | added=%d updated=%d skipped=%d failed=%d | "
            "files_embedded=%d chunks_embedded=%d",
            stats.store_name,
            stats.added,
            stats.updated,
            stats.skipped,
            stats.failed,
            stats.files_embedded,
            stats.chunks_embedded,
        )
        return stats

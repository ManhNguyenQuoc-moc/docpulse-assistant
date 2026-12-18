"""Unit tests for Gemini File Search Store delta sync (added, updated, skipped)."""

from pathlib import Path
from types import SimpleNamespace

from src.scraper import ScrapedArticle
from src.vector_store import GeminiVectorStoreSync


class FakeDocumentsAPI:
    def __init__(self, docs):
        self._docs = list(docs)
        self.deleted = []

    def list(self, parent: str):
        return list(self._docs)

    def delete(self, name: str, config: dict | None = None):
        self.deleted.append((name, config))
        self._docs = [d for d in self._docs if d.name != name]


class FakeFileSearchStoresAPI:
    def __init__(self, stores=None, docs=None):
        self._stores = list(stores or [])
        self.documents = FakeDocumentsAPI(docs or [])
        self.uploads = []

    def list(self):
        return list(self._stores)

    def create(self, config: dict):
        store = SimpleNamespace(
            name="fileSearchStores/created-store-1",
            display_name=config["display_name"],
        )
        self._stores.append(store)
        return store

    def upload_to_file_search_store(self, file: str, file_search_store_name: str, config: dict):
        self.uploads.append((file, file_search_store_name, config))
        return SimpleNamespace(done=True, error=None)


class FakeOperationsAPI:
    def get(self, operation):
        return operation


class FakeGenAIClient:
    def __init__(self, stores=None, docs=None):
        self.file_search_stores = FakeFileSearchStoresAPI(stores=stores, docs=docs)
        self.operations = FakeOperationsAPI()


def _make_article(tmp_path: Path, article_id: str, content_hash: str, body: str = "hello") -> ScrapedArticle:
    md_path = tmp_path / f"{article_id}-sample.md"
    md_path.write_text(body, encoding="utf-8")
    return ScrapedArticle(
        article_id=article_id,
        title=f"Title {article_id}",
        slug=f"{article_id}-sample",
        html_url=f"https://support.optisigns.com/hc/en-us/articles/{article_id}-sample",
        updated_at="2026-01-01T00:00:00Z",
        markdown=body,
        content_hash=content_hash,
        file_path=md_path,
    )


def test_delta_sync_adds_updates_and_skips(tmp_path: Path):
    existing_store = SimpleNamespace(
        name="fileSearchStores/store-123",
        display_name="optibot-kb-store",
    )
    existing_docs = [
        SimpleNamespace(
            name="fileSearchStores/store-123/documents/doc-1",
            custom_metadata=[
                SimpleNamespace(key="article_id", string_value="1"),
                SimpleNamespace(key="content_hash", string_value="hash-unchanged"),
            ],
        ),
        SimpleNamespace(
            name="fileSearchStores/store-123/documents/doc-2",
            custom_metadata=[
                SimpleNamespace(key="article_id", string_value="2"),
                SimpleNamespace(key="content_hash", string_value="hash-old"),
            ],
        ),
    ]
    fake_client = FakeGenAIClient(stores=[existing_store], docs=existing_docs)

    articles = [
        _make_article(tmp_path, "1", "hash-unchanged"),  # skipped
        _make_article(tmp_path, "2", "hash-new"),        # updated
        _make_article(tmp_path, "3", "hash-added"),      # added
    ]

    syncer = GeminiVectorStoreSync(
        api_key="dummy-key",
        store_display_name="optibot-kb-store",
        client=fake_client,
    )
    stats = syncer.sync(articles)

    assert stats.store_name == "fileSearchStores/store-123"
    assert stats.skipped == 1
    assert stats.updated == 1
    assert stats.added == 1
    assert stats.failed == 0
    assert stats.files_embedded == 2
    assert stats.chunks_embedded >= 2

    # Outdated doc-2 must be deleted with force=True before re-upload
    assert fake_client.file_search_stores.documents.deleted == [
        ("fileSearchStores/store-123/documents/doc-2", {"force": True})
    ]
    # Only article 2 and article 3 should be uploaded
    uploaded_files = [Path(u[0]).name for u in fake_client.file_search_stores.uploads]
    assert uploaded_files == ["2-sample.md", "3-sample.md"]


def test_delta_sync_creates_store_if_missing(tmp_path: Path):
    fake_client = FakeGenAIClient(stores=[], docs=[])
    articles = [_make_article(tmp_path, "10", "hash-10")]

    syncer = GeminiVectorStoreSync(
        api_key="dummy-key",
        store_display_name="brand-new-store",
        client=fake_client,
    )
    stats = syncer.sync(articles)

    assert stats.store_name == "fileSearchStores/created-store-1"
    assert stats.added == 1
    assert stats.files_embedded == 1

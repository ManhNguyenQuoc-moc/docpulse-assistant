"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

SYSTEM_PROMPT = """You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply."""


@dataclass(frozen=True)
class Settings:
    api_key: str
    store_display_name: str
    store_name: str | None
    zendesk_base_url: str
    zendesk_locale: str
    max_articles: int
    output_dir: Path
    chunk_max_tokens: int
    chunk_overlap_tokens: int
    gemini_model: str

    @classmethod
    def from_env(cls, require_api_key: bool = True) -> "Settings":
        api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("API_KEY") or "").strip()
        if require_api_key and not api_key:
            raise ValueError(
                "Missing API key. Set GEMINI_API_KEY (or API_KEY) in environment or .env."
            )

        store_name = (os.getenv("FILE_SEARCH_STORE_NAME") or "").strip() or None

        return cls(
            api_key=api_key,
            store_display_name=os.getenv(
                "FILE_SEARCH_STORE_DISPLAY_NAME", "optibot-kb-store"
            ).strip(),
            store_name=store_name,
            zendesk_base_url=os.getenv(
                "ZENDESK_BASE_URL", "https://support.optisigns.com"
            ).rstrip("/"),
            zendesk_locale=os.getenv("ZENDESK_LOCALE", "en-us").strip(),
            max_articles=int(os.getenv("MAX_ARTICLES", "50")),
            output_dir=Path(os.getenv("OUTPUT_DIR", "data/articles")),
            chunk_max_tokens=int(os.getenv("CHUNK_MAX_TOKENS", "500")),
            chunk_overlap_tokens=int(os.getenv("CHUNK_OVERLAP_TOKENS", "50")),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        )

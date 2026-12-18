"""Sanity-check CLI to query the Gemini assistant backed by the File Search Store."""

from __future__ import annotations

import sys

from google import genai
from google.genai import types

from src.config import SYSTEM_PROMPT, Settings
from src.vector_store import GeminiVectorStoreSync


def ask_question(question: str) -> str:
    settings = Settings.from_env(require_api_key=True)
    syncer = GeminiVectorStoreSync(
        api_key=settings.api_key,
        store_display_name=settings.store_display_name,
        store_name=settings.store_name,
    )
    store_name = syncer.ensure_store()

    client = genai.Client(api_key=settings.api_key)
    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[
                types.Tool(
                    file_search=types.FileSearch(
                        file_search_store_names=[store_name],
                    )
                )
            ],
        ),
    )
    return response.text or "(No response text returned)"


def main() -> None:
    question = (
        " ".join(sys.argv[1:]).strip()
        if len(sys.argv) > 1
        else "How do I add a YouTube video?"
    )
    print(f"Question: {question}\n")
    answer = ask_question(question)
    print(answer)


if __name__ == "__main__":
    main()

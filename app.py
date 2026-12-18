"""Streamlit Web UI for OptiBot Mini-Clone: Chat + Data Quality Visualization."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from ask import ask_question
from src.config import Settings
from src.scraper import ZendeskScraper
from src.vector_store import GeminiVectorStoreSync
from visualize import TOPIC_KEYWORDS, analyze_article

SAMPLE_QUESTIONS = [
    "How do I add a YouTube video?",
    "How do I create an operational schedule?",
    "How do I use the Designer app?",
]

st.set_page_config(
    page_title="OptiBot Mini-Clone",
    page_icon="O",
    layout="wide",
)


@st.cache_resource(show_spinner=False)
def get_store_info() -> tuple[str, str]:
    settings = Settings.from_env(require_api_key=True)
    syncer = GeminiVectorStoreSync(
        api_key=settings.api_key,
        store_display_name=settings.store_display_name,
        store_name=settings.store_name,
    )
    return settings.gemini_model, syncer.ensure_store()


@st.cache_data(show_spinner=False)
def load_article_metrics(articles_dir: str) -> list[dict]:
    folder = Path(articles_dir)
    if not folder.exists():
        return []
    return [analyze_article(p) for p in sorted(folder.glob("*.md"))]


@st.cache_data(ttl=60, show_spinner=False)
def load_cloud_documents(store_name: str) -> list[dict]:
    settings = Settings.from_env(require_api_key=True)
    syncer = GeminiVectorStoreSync(
        api_key=settings.api_key,
        store_display_name=settings.store_display_name,
        store_name=store_name,
    )
    docs = syncer.list_remote_documents(store_name)
    return [
        {
            "article_id": d.article_id,
            "content_hash": d.content_hash[:12] + "...",
            "updated_at": d.updated_at,
            "document_name": d.doc_name,
        }
        for d in sorted(docs.values(), key=lambda x: x.article_id)
    ]


settings = Settings.from_env(require_api_key=False)

st.title("OptiBot Mini-Clone")
st.caption("Customer-support assistant grounded on Help Center docs via Gemini File Search Store.")

store_name: str | None = None
with st.sidebar:
    st.subheader("Configuration")
    try:
        model_name, store_name = get_store_info()
        st.success("Connected to Vector Store")
        st.markdown(f"**Model:** `{model_name}`")
        st.markdown(f"**Store:** `{store_name}`")
    except Exception as exc:
        st.error(f"Config error: {exc}")
        st.info("Set `GEMINI_API_KEY` (or `API_KEY`) in `.env` or container environment.")

    st.divider()
    st.subheader("Quick Questions")
    for q in SAMPLE_QUESTIONS:
        if st.button(q, use_container_width=True):
            st.session_state["pending_prompt"] = q

    st.divider()
    if st.button("Clear Chat", use_container_width=True):
        st.session_state["messages"] = []
        st.rerun()

tab_chat, tab_viz = st.tabs(["Chat (OptiBot)", "Data Quality & Visualization"])

# ---------------------------------------------------------------------------
# Tab 1: OptiBot Chat
# ---------------------------------------------------------------------------
with tab_chat:
    if "messages" not in st.session_state:
        st.session_state["messages"] = []

    for msg in st.session_state["messages"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    prompt = st.chat_input("Ask an OptiSigns support question...")
    if not prompt and st.session_state.get("pending_prompt"):
        prompt = st.session_state.pop("pending_prompt")

    if prompt:
        st.session_state["messages"].append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Searching knowledge base..."):
                try:
                    answer = ask_question(prompt)
                except Exception as exc:
                    answer = f"Error querying assistant: `{exc}`"
            st.markdown(answer)

        st.session_state["messages"].append({"role": "assistant", "content": answer})

# ---------------------------------------------------------------------------
# Tab 2: Data Quality & Visualization
# ---------------------------------------------------------------------------
with tab_viz:
    col_head, col_btn = st.columns([4, 1])
    with col_head:
        st.subheader("Scraped Markdown Data Quality")
        st.caption(f"Inspecting `{settings.output_dir}` before/after Gemini Vector Store ingestion.")
    with col_btn:
        if st.button("Re-scrape Articles", use_container_width=True):
            with st.spinner("Scraping Zendesk Help Center..."):
                scraper = ZendeskScraper(
                    base_url=settings.zendesk_base_url,
                    locale=settings.zendesk_locale,
                )
                scraper.scrape_to_markdown(
                    output_dir=settings.output_dir,
                    max_articles=settings.max_articles,
                )
            load_article_metrics.clear()
            st.rerun()

    records = load_article_metrics(str(settings.output_dir))

    if not records:
        st.warning(
            f"No `.md` files found in `{settings.output_dir}`. "
            "Click **Re-scrape Articles** above or run `python main.py --scrape-only`."
        )
    else:
        total = len(records)
        url_ok = sum(1 for r in records if r["has_url"])
        total_raw_html = sum(r["raw_html"] for r in records)
        total_invisible = sum(r["invisible"] for r in records)
        total_empty_links = sum(r["empty_links"] for r in records)
        total_chunks = sum(r["chunks"] for r in records)
        pass_count = sum(1 for r in records if r["status"] == "PASS")
        warn_count = total - pass_count

        k1, k2, k3, k4, k5, k6 = st.columns(6)
        k1.metric("Total Articles", total, delta=f"{pass_count} PASS / {warn_count} WARN")
        k2.metric("Article URL", f"{url_ok}/{total}", delta="100%" if url_ok == total else "Missing")
        k3.metric("Raw HTML Tags", total_raw_html)
        k4.metric("Invisible Chars", total_invisible)
        k5.metric("Empty Links []()", total_empty_links)
        k6.metric("Est. Chunks", total_chunks)

        st.divider()

        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("**Chunk Distribution (500 / 50 tokens)**")
            buckets = {"1": 0, "2-3": 0, "4-6": 0, "7-10": 0, "11+": 0}
            for r in records:
                c = r["chunks"]
                if c <= 1:
                    buckets["1"] += 1
                elif c <= 3:
                    buckets["2-3"] += 1
                elif c <= 6:
                    buckets["4-6"] += 1
                elif c <= 10:
                    buckets["7-10"] += 1
                else:
                    buckets["11+"] += 1
            st.bar_chart(buckets)

        with c2:
            st.markdown("**Preserved Markdown Elements**")
            st.bar_chart(
                {
                    "Headings": sum(r["headings"] for r in records),
                    "Links": sum(r["links"] for r in records),
                    "Images": sum(r["images"] for r in records),
                    "Code Blocks": sum(r["code_blocks"] for r in records),
                }
            )

        with c3:
            st.markdown("**Topic Coverage**")
            topic_counts = {t: 0 for t in TOPIC_KEYWORDS}
            for r in records:
                for t in r["topics"]:
                    topic_counts[t] += 1
            st.bar_chart(topic_counts)

        st.divider()
        st.markdown("**Article Inspector**")
        f1, f2 = st.columns([3, 1])
        search_q = f1.text_input("Filter by title, filename, or topic", placeholder="e.g. youtube")
        status_opt = f2.selectbox("Status", ["ALL", "PASS", "WARN"])

        filtered = [
            r
            for r in records
            if (status_opt == "ALL" or r["status"] == status_opt)
            and (
                not search_q.strip()
                or search_q.lower() in r["title"].lower()
                or search_q.lower() in r["file"].lower()
                or search_q.lower() in " ".join(r["topics"]).lower()
            )
        ]

        table_rows = [
            {
                "Title": r["title"],
                "Status": r["status"],
                "Words": r["words"],
                "Chunks": r["chunks"],
                "Headings": r["headings"],
                "Links": r["links"],
                "Code": r["code_blocks"],
                "Notes": ", ".join(r["warnings"]) if r["warnings"] else "Clean",
            }
            for r in filtered
        ]
        st.dataframe(table_rows, use_container_width=True, hide_index=True)

        if filtered:
            selected_title = st.selectbox(
                "Preview cleaned Markdown file",
                options=[r["file"] for r in filtered],
            )
            chosen = next(r for r in filtered if r["file"] == selected_title)
            with st.expander(f"Markdown Preview: {chosen['file']}", expanded=False):
                if chosen["url"]:
                    st.markdown(f"Source: [{chosen['url']}]({chosen['url']})")
                st.code(chosen["preview"], language="markdown")

    if store_name:
        st.divider()
        with st.expander(f"Cloud Vector Store Inspector ({store_name})", expanded=False):
            try:
                cloud_docs = load_cloud_documents(store_name)
                st.caption(f"Total tracked documents in Gemini File Search Store: **{len(cloud_docs)}**")
                st.dataframe(cloud_docs, use_container_width=True, hide_index=True)
            except Exception as exc:
                st.error(f"Could not fetch store documents: {exc}")

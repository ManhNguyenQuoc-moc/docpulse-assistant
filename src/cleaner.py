"""HTML-to-Markdown cleaning and normalization utilities."""

from __future__ import annotations

import hashlib
import math
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag
from markdownify import MarkdownConverter

REMOVE_TAGS = {
    "script",
    "style",
    "nav",
    "footer",
    "aside",
    "noscript",
    "svg",
    "form",
    "button",
    "input",
}

NOISE_PATTERN = re.compile(
    r"(^|[-_\s])(ad|ads|advert|advertisement|banner|cookie|sidebar|breadcrumb|navbar|promo|share-buttons)($|[-_\s])",
    re.IGNORECASE,
)

VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "loom.com", "wistia.com")


class CleanMarkdownConverter(MarkdownConverter):
    """MarkdownConverter tuned for Help Center articles."""

    def convert_pre(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        if not text:
            return ""
        code_el = el.find("code")
        lang = ""
        if isinstance(code_el, Tag):
            for cls in code_el.get("class") or []:
                if cls.startswith(("language-", "lang-")):
                    lang = cls.split("-", 1)[1].strip()
                    break
            code_text = code_el.get_text()
        else:
            code_text = el.get_text()
        code_text = code_text.strip("\n")
        return f"\n\n```{lang}\n{code_text}\n```\n\n"

    def convert_img(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        src = (el.get("src") or "").strip()
        if not src or src.startswith("data:"):
            return ""
        alt = (el.get("alt") or "").strip().replace("\n", " ")
        return f"![{alt}]({src})"


def _is_noise_element(tag: Tag) -> bool:
    if not isinstance(tag, Tag) or tag.attrs is None:
        return False
    classes = " ".join(tag.get("class") or [])
    el_id = str(tag.get("id") or "")
    role = str(tag.get("role") or "")
    if role.lower() in {"navigation", "banner", "complementary"}:
        return True
    return bool(NOISE_PATTERN.search(classes) or NOISE_PATTERN.search(el_id))


def clean_html_to_markdown(html: str) -> str:
    """Convert raw article HTML to clean, normalized Markdown.

    Preserves headings, code blocks, lists, tables, and relative links while
    stripping nav/ads/scripts/styles and redundant inline formatting wrappers.
    """
    if not html or not html.strip():
        return ""

    soup = BeautifulSoup(html, "lxml")

    # Remove unwanted tags completely
    for tag in soup.find_all(list(REMOVE_TAGS)):
        tag.decompose()

    # Remove ad/nav/boilerplate containers
    for tag in list(soup.find_all(True)):
        if tag.parent is not None and _is_noise_element(tag):
            tag.decompose()

    # Convert embedded video iframes to plain links; drop other iframes
    for iframe in list(soup.find_all("iframe")):
        src = (iframe.get("src") or "").strip()
        if src and any(host in src.lower() for host in VIDEO_HOSTS):
            link = soup.new_tag("a", href=src)
            link.string = iframe.get("title") or "Embedded Video"
            iframe.replace_with(link)
        else:
            iframe.decompose()

    # Unwrap purely presentational spans/fonts while keeping inner content
    for wrapper in list(soup.find_all(["span", "font"])):
        wrapper.unwrap()

    body = soup.body if soup.body else soup
    converter = CleanMarkdownConverter(
        heading_style="ATX",
        bullets="-",
        strip=[],
    )
    markdown = converter.convert_soup(body)

    return normalize_markdown(markdown)


def normalize_markdown(text: str) -> str:
    """Normalize whitespace, line endings, and invisible unicode characters."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    lines = [line.rstrip() for line in text.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def build_article_markdown(
    title: str,
    html_url: str,
    updated_at: str,
    html_body: str,
) -> tuple[str, str]:
    """Build final Markdown document with metadata header and return (markdown, content_hash).

    The content hash is computed from title, URL, and cleaned body (excluding
    volatile timestamps) so delta sync detects real content changes.
    """
    clean_body = clean_html_to_markdown(html_body)
    clean_title = title.strip()

    canonical_payload = f"# {clean_title}\n\nArticle URL: {html_url}\n\n{clean_body}"
    content_hash = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()

    full_markdown = (
        f"# {clean_title}\n\n"
        f"Article URL: {html_url}\n"
        f"Last Updated: {updated_at}\n\n"
        f"---\n\n"
        f"{clean_body}\n"
    )
    return full_markdown, content_hash


def make_slug(article_id: int, title: str, html_url: str = "") -> str:
    """Create a filesystem-safe, collision-free slug for an article."""
    if html_url:
        path_part = urlparse(html_url).path.rstrip("/").split("/")[-1]
        if path_part:
            slug = re.sub(r"[^a-zA-Z0-9-]+", "-", path_part).strip("-").lower()
            if slug:
                return slug[:120]

    base = re.sub(r"[^a-zA-Z0-9]+", "-", title).strip("-").lower()
    base = base[:100] if base else "article"
    return f"{article_id}-{base}"


def estimate_chunk_count(
    text: str,
    max_tokens: int = 500,
    overlap_tokens: int = 50,
) -> int:
    """Estimate the number of chunks generated for a document under whitespace chunking."""
    if not text or not text.strip():
        return 0
    approx_tokens = max(1, math.ceil(len(text.split()) * 1.3))
    if approx_tokens <= max_tokens:
        return 1
    step = max(1, max_tokens - overlap_tokens)
    return 1 + math.ceil((approx_tokens - max_tokens) / step)

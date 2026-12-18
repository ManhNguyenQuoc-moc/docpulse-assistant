"""Unit tests for HTML-to-Markdown cleaning, slugging, hashing, and chunk estimation."""

from src.cleaner import (
    build_article_markdown,
    clean_html_to_markdown,
    estimate_chunk_count,
    make_slug,
)


def test_clean_html_preserves_headings_links_and_code_blocks():
    html = """
    <nav class="navbar"><a href="/home">Home</a></nav>
    <div class="ad-banner">Buy Now!</div>
    <script>alert("xss")</script>
    <style>.foo { color: red; }</style>
    <h2><span style="color: #434343;">Getting Started</span></h2>
    <p>See the <a href="/hc/en-us/articles/123-setup">Setup Guide</a> or jump to <a href="#step-2">Step 2</a>.</p>
    <pre><code class="language-bash">echo "hello world"</code></pre>
    <footer>Copyright 2026</footer>
    """
    md = clean_html_to_markdown(html)

    assert "## Getting Started" in md
    assert "[Setup Guide](/hc/en-us/articles/123-setup)" in md
    assert "[Step 2](#step-2)" in md
    assert "```bash\necho \"hello world\"\n```" in md
    assert "Buy Now!" not in md
    assert "alert(" not in md
    assert "Copyright 2026" not in md
    assert "Home" not in md


def test_clean_html_converts_youtube_iframe_to_link():
    html = '<iframe title="Demo Video" src="https://www.youtube.com/embed/abc123"></iframe>'
    md = clean_html_to_markdown(html)
    assert "[Demo Video](https://www.youtube.com/embed/abc123)" in md


def test_build_article_markdown_includes_url_and_stable_hash():
    url = "https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube"
    md1, hash1 = build_article_markdown(
        title="How to Use YouTube",
        html_url=url,
        updated_at="2026-01-01T00:00:00Z",
        html_body="<p>Step 1: Open YouTube app.</p>",
    )
    md2, hash2 = build_article_markdown(
        title="How to Use YouTube",
        html_url=url,
        updated_at="2026-02-01T00:00:00Z",  # timestamp changed, content unchanged
        html_body="<p>Step 1: Open YouTube app.</p>",
    )
    _, hash3 = build_article_markdown(
        title="How to Use YouTube",
        html_url=url,
        updated_at="2026-02-01T00:00:00Z",
        html_body="<p>Step 1: Open YouTube app and paste link.</p>",
    )

    assert f"Article URL: {url}" in md1
    assert hash1 == hash2
    assert hash1 != hash3


def test_make_slug_prefers_url_slug():
    slug = make_slug(
        article_id=360051014713,
        title="How to Use YouTube with OptiSigns",
        html_url="https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns",
    )
    assert slug == "360051014713-how-to-use-youtube-with-optisigns"


def test_estimate_chunk_count():
    assert estimate_chunk_count("", max_tokens=500, overlap_tokens=50) == 0
    assert estimate_chunk_count("short text here", max_tokens=500, overlap_tokens=50) == 1
    long_text = " ".join(["word"] * 1000)  # ~1300 tokens
    assert estimate_chunk_count(long_text, max_tokens=500, overlap_tokens=50) >= 3

"""Standalone Data Quality Visualizer for scraped Markdown articles.

Reads cleaned Markdown files from data/articles/ and generates a self-contained
interactive HTML report at docs/data-quality-report.html.

Usage:
    python visualize.py
    python visualize.py --input-dir data/articles --output docs/data-quality-report.html
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

from src.cleaner import estimate_chunk_count

RAW_HTML_RE = re.compile(
    r"<(div|span|script|style|iframe|table|tr|td|nav|aside|footer|form)\b",
    re.IGNORECASE,
)
HEADING_RE = re.compile(r"^#{1,6}\s+", re.MULTILINE)
IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
LINK_RE = re.compile(r"(?<!\!)\[[^\]]+\]\([^)]+\)")
REL_LINK_RE = re.compile(r"(?<!\!)\[[^\]]+\]\(/[^)]+\)")
EMPTY_LINK_RE = re.compile(r"(?<!\!)\[\s*\]\([^)]+\)")
CODE_FENCE_RE = re.compile(r"^```", re.MULTILINE)
ARTICLE_URL_RE = re.compile(r"^Article URL:\s*(https?://\S+)", re.MULTILINE)
TITLE_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)

TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "YouTube": ("youtube",),
    "Designer / Canvas": ("designer", "template", "canvas"),
    "Schedule / Playlist": ("schedule", "playlist", "operational"),
    "Devices / Player": ("player", "device", "tv", "firestick", "android", "windows", "roku", "brightsign"),
    "Calendar / Apps": ("calendar", "outlook", "google", "app", "eventbrite", "instagram", "power bi"),
    "Troubleshooting / Support": ("troubleshoot", "error", "fix", "issue", "faq"),
    "AI / OptiBot": ("optibot", "ai "),
}


def analyze_article(path: Path) -> dict:
    """Compute data-quality and structure metrics for a single Markdown file."""
    text = path.read_text(encoding="utf-8")
    words = len(text.split())
    chunks = estimate_chunk_count(text, max_tokens=500, overlap_tokens=50)

    url_match = ARTICLE_URL_RE.search(text)
    title_match = TITLE_RE.search(text)

    raw_html_count = len(RAW_HTML_RE.findall(text))
    invisible_count = text.count("\u00a0") + text.count("\u200b")
    empty_links = len(EMPTY_LINK_RE.findall(text))
    headings = len(HEADING_RE.findall(text))
    images = len(IMAGE_RE.findall(text))
    links = len(LINK_RE.findall(text))
    rel_links = len(REL_LINK_RE.findall(text))
    code_blocks = len(CODE_FENCE_RE.findall(text)) // 2

    warnings: list[str] = []
    if not url_match:
        warnings.append("Missing Article URL")
    if raw_html_count > 0:
        warnings.append(f"{raw_html_count} raw HTML tags")
    if invisible_count > 0:
        warnings.append(f"{invisible_count} invisible chars")
    if empty_links > 0:
        warnings.append(f"{empty_links} empty link(s)")
    if words < 50:
        warnings.append(f"Very short ({words} words)")

    lowered = f"{path.name} {text[:2000]}".lower()
    topics = [
        topic
        for topic, kws in TOPIC_KEYWORDS.items()
        if any(kw in lowered for kw in kws)
    ]

    return {
        "file": path.name,
        "title": title_match.group(1).strip() if title_match else path.stem,
        "url": url_match.group(1).strip() if url_match else "",
        "has_url": bool(url_match),
        "bytes": path.stat().st_size,
        "words": words,
        "chunks": chunks,
        "headings": headings,
        "links": links,
        "rel_links": rel_links,
        "images": images,
        "code_blocks": code_blocks,
        "raw_html": raw_html_count,
        "invisible": invisible_count,
        "empty_links": empty_links,
        "status": "WARN" if warnings else "PASS",
        "warnings": warnings,
        "topics": topics,
        "preview": text[:6000] + ("\n\n... [truncated preview]" if len(text) > 6000 else ""),
    }


def build_report_html(records: list[dict], input_dir: Path) -> str:
    """Render a self-contained interactive HTML data quality report."""
    total = len(records)
    url_ok = sum(1 for r in records if r["has_url"])
    total_raw_html = sum(r["raw_html"] for r in records)
    total_invisible = sum(r["invisible"] for r in records)
    total_empty_links = sum(r["empty_links"] for r in records)
    total_chunks = sum(r["chunks"] for r in records)
    total_headings = sum(r["headings"] for r in records)
    total_links = sum(r["links"] for r in records)
    total_images = sum(r["images"] for r in records)
    total_code_blocks = sum(r["code_blocks"] for r in records)
    total_kb = sum(r["bytes"] for r in records) / 1024
    avg_words = round(sum(r["words"] for r in records) / total) if total else 0
    pass_count = sum(1 for r in records if r["status"] == "PASS")
    warn_count = total - pass_count

    # Chunk distribution buckets
    buckets = {"1 chunk": 0, "2–3 chunks": 0, "4–6 chunks": 0, "7–10 chunks": 0, "11+ chunks": 0}
    for r in records:
        c = r["chunks"]
        if c <= 1:
            buckets["1 chunk"] += 1
        elif c <= 3:
            buckets["2–3 chunks"] += 1
        elif c <= 6:
            buckets["4–6 chunks"] += 1
        elif c <= 10:
            buckets["7–10 chunks"] += 1
        else:
            buckets["11+ chunks"] += 1

    # Topic coverage counts
    topic_counts = {t: 0 for t in TOPIC_KEYWORDS}
    for r in records:
        for t in r["topics"]:
            topic_counts[t] += 1

    def render_hbar(items: list[tuple[str, int, str]]) -> str:
        max_val = max((v for _, v, _ in items), default=1) or 1
        rows = []
        for label, val, color in items:
            pct = round((val / max_val) * 100, 1)
            rows.append(
                f"""<div class="bar-row">
                  <div class="bar-label">{html.escape(label)}</div>
                  <div class="bar-track"><div class="bar-fill" style="width:{pct}%;background:{color};"></div></div>
                  <div class="bar-val">{val}</div>
                </div>"""
            )
        return "\n".join(rows)

    chunk_bars = render_hbar([(k, v, "#2563eb") for k, v in buckets.items()])
    structure_bars = render_hbar([
        ("Headings (#)", total_headings, "#7c3aed"),
        ("Links ([a](b))", total_links, "#0891b2"),
        ("Images (![]())", total_images, "#059669"),
        ("Code Blocks (```)", total_code_blocks, "#d97706"),
    ])
    topic_bars = render_hbar([
        (k, v, "#dc2626" if k == "YouTube" else "#475569")
        for k, v in sorted(topic_counts.items(), key=lambda x: -x[1])
    ])

    records_json = json.dumps(records, ensure_ascii=False).replace("</", "<\\/")

    def kpi_class(ok: bool) -> str:
        return "kpi-pass" if ok else "kpi-warn"

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Markdown Data Quality Report</title>
<style>
  :root {{
    --bg: #f8fafc; --card: #ffffff; --border: #e2e8f0;
    --text: #0f172a; --muted: #64748b;
    --green: #16a34a; --green-bg: #dcfce7;
    --amber: #d97706; --amber-bg: #fef3c7;
    --blue: #2563eb;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; }}
  .wrap {{ max-width: 1200px; margin: 0 auto; padding: 24px; }}
  header {{ display: flex; justify-content: space-between; align-items: flex-end; flex-wrap: wrap; gap: 12px; margin-bottom: 20px; }}
  h1 {{ margin: 0; font-size: 1.6rem; }}
  .sub {{ color: var(--muted); font-size: 0.92rem; margin-top: 4px; }}
  .pill {{ display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 0.8rem; font-weight: 600; }}
  .pill-pass {{ background: var(--green-bg); color: var(--green); }}
  .pill-warn {{ background: var(--amber-bg); color: var(--amber); }}

  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-bottom: 20px; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px; box-shadow: 0 1px 2px rgba(15,23,42,.04); }}
  .kpi-title {{ font-size: 0.8rem; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }}
  .kpi-value {{ font-size: 1.65rem; font-weight: 700; margin: 6px 0 2px; }}
  .kpi-sub {{ font-size: 0.8rem; color: var(--muted); }}
  .kpi-pass {{ border-left: 4px solid var(--green); }}
  .kpi-warn {{ border-left: 4px solid var(--amber); }}

  .charts {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; margin-bottom: 20px; }}
  .card h2 {{ margin: 0 0 12px; font-size: 1.05rem; }}
  .bar-row {{ display: grid; grid-template-columns: 145px 1fr 48px; align-items: center; gap: 10px; margin-bottom: 9px; font-size: 0.88rem; }}
  .bar-label {{ color: #334155; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .bar-track {{ background: #e2e8f0; height: 10px; border-radius: 999px; overflow: hidden; }}
  .bar-fill {{ height: 100%; border-radius: 999px; }}
  .bar-val {{ text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; }}

  .toolbar {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 12px; }}
  input[type="search"], select {{ padding: 8px 12px; border: 1px solid var(--border); border-radius: 8px; font-size: 0.9rem; background: #fff; }}
  input[type="search"] {{ flex: 1; min-width: 240px; }}
  .table-wrap {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
  th, td {{ padding: 10px 10px; border-bottom: 1px solid var(--border); text-align: left; }}
  th {{ background: #f1f5f9; font-weight: 600; color: #334155; cursor: pointer; user-select: none; white-space: nowrap; }}
  tr:hover td {{ background: #f8fafc; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .btn {{ padding: 4px 10px; border: 1px solid var(--border); border-radius: 6px; background: #fff; cursor: pointer; font-size: 0.82rem; }}
  .btn:hover {{ background: #eff6ff; border-color: var(--blue); color: var(--blue); }}

  dialog {{ max-width: 860px; width: 92vw; border: 1px solid var(--border); border-radius: 12px; padding: 0; box-shadow: 0 20px 50px rgba(15,23,42,.25); }}
  dialog::backdrop {{ background: rgba(15,23,42,.45); }}
  .modal-head {{ display: flex; justify-content: space-between; align-items: center; padding: 14px 18px; border-bottom: 1px solid var(--border); background: #f8fafc; }}
  .modal-body {{ padding: 16px 18px; max-height: 70vh; overflow: auto; }}
  pre {{ margin: 0; white-space: pre-wrap; word-break: break-word; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.84rem; background: #0f172a; color: #e2e8f0; padding: 14px; border-radius: 8px; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>Markdown Data Quality Report</h1>
      <div class="sub">Source: <code>{html.escape(str(input_dir))}</code> · Total size: {total_kb:.1f} KB · Avg length: {avg_words} words/article</div>
    </div>
    <div>
      <span class="pill pill-pass">{pass_count} PASS</span>
      <span class="pill pill-warn">{warn_count} WARN</span>
    </div>
  </header>

  <section class="kpi-grid">
    <div class="card {kpi_class(total >= 30)}">
      <div class="kpi-title">Total Articles</div>
      <div class="kpi-value">{total}</div>
      <div class="kpi-sub">Requirement: &ge; 30</div>
    </div>
    <div class="card {kpi_class(url_ok == total and total > 0)}">
      <div class="kpi-title">Article URL Coverage</div>
      <div class="kpi-value">{url_ok}/{total}</div>
      <div class="kpi-sub">Prevents citation hallucination</div>
    </div>
    <div class="card {kpi_class(total_raw_html == 0)}">
      <div class="kpi-title">Leaked Raw HTML</div>
      <div class="kpi-value">{total_raw_html}</div>
      <div class="kpi-sub">Target: 0 tags</div>
    </div>
    <div class="card {kpi_class(total_invisible == 0)}">
      <div class="kpi-title">Invisible Chars</div>
      <div class="kpi-value">{total_invisible}</div>
      <div class="kpi-sub">\\u00A0 / \\u200B count</div>
    </div>
    <div class="card {kpi_class(total_empty_links == 0)}">
      <div class="kpi-title">Empty Links []()</div>
      <div class="kpi-value">{total_empty_links}</div>
      <div class="kpi-sub">Excludes valid ![]() images</div>
    </div>
    <div class="card kpi-pass">
      <div class="kpi-title">Est. Total Chunks</div>
      <div class="kpi-value">{total_chunks}</div>
      <div class="kpi-sub">500 tokens / 50 overlap</div>
    </div>
  </section>

  <section class="charts">
    <div class="card">
      <h2>Chunk Distribution (500 / 50 tokens)</h2>
      {chunk_bars}
    </div>
    <div class="card">
      <h2>Preserved Markdown Elements</h2>
      {structure_bars}
    </div>
    <div class="card">
      <h2>Topic Coverage (YouTube Highlighted)</h2>
      {topic_bars}
    </div>
  </section>

  <section class="card">
    <h2>Article Inspector ({total} files)</h2>
    <div class="toolbar">
      <input id="search" type="search" placeholder="Search by title, filename, topic (e.g. youtube)..." />
      <select id="statusFilter">
        <option value="ALL">All Statuses</option>
        <option value="PASS">PASS only</option>
        <option value="WARN">WARN only</option>
      </select>
      <span id="shownCount" class="sub"></span>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th data-sort="title">Article Title</th>
            <th data-sort="status">Status</th>
            <th data-sort="words" class="num">Words</th>
            <th data-sort="chunks" class="num">Chunks</th>
            <th data-sort="headings" class="num">Headings</th>
            <th data-sort="links" class="num">Links</th>
            <th data-sort="code_blocks" class="num">Code</th>
            <th>Notes</th>
            <th>Preview</th>
          </tr>
        </thead>
        <tbody id="tbody"></tbody>
      </table>
    </div>
  </section>
</div>

<dialog id="modal">
  <div class="modal-head">
    <div>
      <strong id="modalTitle"></strong>
      <div id="modalMeta" class="sub"></div>
    </div>
    <button class="btn" onclick="document.getElementById('modal').close()">Close</button>
  </div>
  <div class="modal-body">
    <pre id="modalContent"></pre>
  </div>
</dialog>

<script>
const DATA = {records_json};
let sortKey = 'chunks';
let sortDir = -1;

const tbody = document.getElementById('tbody');
const searchEl = document.getElementById('search');
const filterEl = document.getElementById('statusFilter');
const shownEl = document.getElementById('shownCount');

function esc(s) {{
  return String(s).replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
}}

function openPreview(idx) {{
  const r = DATA[idx];
  document.getElementById('modalTitle').textContent = r.title;
  document.getElementById('modalMeta').innerHTML = `${{esc(r.file)}} · ${{r.words}} words · ${{r.chunks}} chunks · ` +
    (r.url ? `<a href="${{esc(r.url)}}" target="_blank" rel="noopener">Open Source</a>` : 'No URL');
  document.getElementById('modalContent').textContent = r.preview;
  document.getElementById('modal').showModal();
}}

function render() {{
  const q = searchEl.value.trim().toLowerCase();
  const st = filterEl.value;
  const indexed = DATA.map((r, i) => ({{ r, i }}))
    .filter(({{ r }}) => (st === 'ALL' || r.status === st))
    .filter(({{ r }}) => !q || r.title.toLowerCase().includes(q) || r.file.toLowerCase().includes(q) || r.topics.join(' ').toLowerCase().includes(q));

  indexed.sort((a, b) => {{
    const va = a.r[sortKey], vb = b.r[sortKey];
    if (typeof va === 'number') return (va - vb) * sortDir;
    return String(va).localeCompare(String(vb)) * sortDir;
  }});

  shownEl.textContent = `Showing ${{indexed.length}} / ${{DATA.length}}`;
  tbody.innerHTML = indexed.map(({{ r, i }}) => `
    <tr>
      <td><strong>${{esc(r.title)}}</strong><div class="sub">${{esc(r.file)}}</div></td>
      <td><span class="pill ${{r.status === 'PASS' ? 'pill-pass' : 'pill-warn'}}">${{r.status}}</span></td>
      <td class="num">${{r.words}}</td>
      <td class="num">${{r.chunks}}</td>
      <td class="num">${{r.headings}}</td>
      <td class="num">${{r.links}}</td>
      <td class="num">${{r.code_blocks}}</td>
      <td>${{r.warnings.length ? esc(r.warnings.join(', ')) : '<span class="sub">Clean</span>'}}</td>
      <td><button class="btn" onclick="openPreview(${{i}})">View .md</button></td>
    </tr>
  `).join('');
}}

document.querySelectorAll('th[data-sort]').forEach(th => {{
  th.addEventListener('click', () => {{
    const k = th.dataset.sort;
    if (sortKey === k) sortDir *= -1;
    else {{ sortKey = k; sortDir = typeof DATA[0]?.[k] === 'number' ? -1 : 1; }}
    render();
  }});
}});

searchEl.addEventListener('input', render);
filterEl.addEventListener('change', render);
render();
</script>
</body>
</html>
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate interactive Markdown Data Quality Report.")
    parser.add_argument("--input-dir", default="data/articles", help="Directory containing scraped .md files.")
    parser.add_argument("--output", default="docs/data-quality-report.html", help="Output HTML report path.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    input_dir = Path(args.input_dir)
    if not input_dir.exists():
        print(f"ERROR: Directory not found: {input_dir}. Run `python main.py --scrape-only` first.", file=sys.stderr)
        return 1

    md_files = sorted(input_dir.glob("*.md"))
    if not md_files:
        print(f"ERROR: No .md files found in {input_dir}.", file=sys.stderr)
        return 1

    records = [analyze_article(p) for p in md_files]
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(build_report_html(records, input_dir), encoding="utf-8")

    pass_count = sum(1 for r in records if r["status"] == "PASS")
    warn_count = len(records) - pass_count
    total_chunks = sum(r["chunks"] for r in records)
    print(f"Generated report: {output_path}")
    print(f"Summary: {len(records)} articles | {pass_count} PASS | {warn_count} WARN | {total_chunks} est. chunks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

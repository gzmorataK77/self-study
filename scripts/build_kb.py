#!/usr/bin/env python3
"""本地知识库增量构建器。

扫描 docs/ 下的 Markdown 文档，只为新增/变更/删除的文档重新解析，
然后生成：
  - kb/INDEX.md              可被 GitHub 直接浏览的索引
  - kb/search-index.json     结构化索引（供其他工具/脚本消费）
  - kb/site/index.html       本地可搜索的静态知识库站点

用法：
  python scripts/build_kb.py             # 增量构建
  python scripts/build_kb.py --force     # 强制全量重建
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import sys
from pathlib import Path

STATE_VERSION = 1
ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "docs"
KB_DIR = ROOT / "kb"
SITE_DIR = KB_DIR / "site"
STATE_PATH = ROOT / ".kb-state.json"


# ---------- Markdown 解析 ----------

def parse_frontmatter(text: str) -> tuple[dict, str]:
    meta: dict[str, str] = {}
    body = text
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.S)
    if match:
        for line in match.group(1).splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                meta[key.strip().lower()] = value.strip()
        body = text[match.end():]
    return meta, body


def parse_tags(value: str) -> list[str]:
    if not value:
        return []
    value = value.strip().strip("[]")
    return [tag.strip().strip("\"'") for tag in value.split(",") if tag.strip()]


def md_to_text(md: str) -> str:
    text = re.sub(r"```.*?```", " ", md, flags=re.S)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[#>*_`~|\-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def inline_html(text: str) -> str:
    text = html.escape(text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"(?<!_)_([^_]+)_(?!_)", r"<em>\1</em>", text)
    text = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        r'<a href="\2" target="_blank" rel="noopener">\1</a>',
        text,
    )
    return text


def md_to_html(md: str) -> str:
    """轻量 Markdown -> HTML，覆盖知识库常用的块级与行内语法。"""
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    para: list[str] = []
    i, n = 0, len(lines)

    def flush() -> None:
        if para:
            out.append("<p>" + "<br>".join(inline_html(x) for x in para) + "</p>")
            para.clear()

    while i < n:
        line = lines[i].rstrip()

        if not line.strip():
            flush()
            i += 1
            continue

        if line.startswith("```"):
            flush()
            lang = line[3:].strip()
            i += 1
            code: list[str] = []
            while i < n and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code))}</code></pre>")
            continue

        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            flush()
            level = len(heading.group(1))
            out.append(f"<h{level}>{inline_html(heading.group(2))}</h{level}>")
            i += 1
            continue

        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", line.strip()):
            flush()
            out.append("<hr>")
            i += 1
            continue

        if line.lstrip().startswith(">"):
            flush()
            quoted: list[str] = []
            while i < n and lines[i].lstrip().startswith(">"):
                quoted.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append("<blockquote>" + "<br>".join(inline_html(x) for x in quoted) + "</blockquote>")
            continue

        if "|" in line and i + 1 < n and re.match(r"^\s*\|?[\s:|\-]+\|", lines[i + 1]):
            flush()
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            th = "".join(f"<th>{inline_html(c)}</th>" for c in header)
            trs = "".join(
                "<tr>" + "".join(f"<td>{inline_html(c)}</td>" for c in row) + "</tr>"
                for row in rows
            )
            out.append(f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>")
            continue

        item = re.match(r"^\s*([-*+]|\d+\.)\s+(.*)$", line)
        if item:
            flush()
            ordered = bool(re.match(r"^\d+\.", item.group(1)))
            tag = "ol" if ordered else "ul"
            items: list[str] = []
            while i < n:
                match = re.match(r"^\s*([-*+]|\d+\.)\s+(.*)$", lines[i])
                if not match:
                    break
                items.append(f"<li>{inline_html(match.group(2))}</li>")
                i += 1
            out.append(f"<{tag}>" + "".join(items) + f"</{tag}>")
            continue

        para.append(line.strip())
        i += 1

    flush()
    return "\n".join(out)


def parse_doc(path: Path, root: Path) -> dict:
    raw = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    meta, body = parse_frontmatter(raw)
    heading = re.search(r"^#\s+(.+)$", body, re.M)
    title = meta.get("title") or (heading.group(1).strip() if heading else path.stem)
    text = md_to_text(body)
    description = meta.get("description") or meta.get("desc") or ""
    excerpt = description or (text[:160] + ("…" if len(text) > 160 else ""))
    date = meta.get("date") or dt.datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")
    return {
        "hash": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "path": path.relative_to(root).as_posix(),
        "title": title,
        "tags": parse_tags(meta.get("tags", "")),
        "date": date,
        "excerpt": excerpt,
        "text": text,
        "html": md_to_html(body),
    }


# ---------- 输出渲染 ----------

def render_index_md(docs: list[dict], now: str) -> str:
    by_tag: dict[str, list[dict]] = {}
    for doc in docs:
        for tag in doc["tags"]:
            by_tag.setdefault(tag, []).append(doc)

    lines = [
        "# 知识库索引",
        "",
        "> 本文件由脚本自动生成，请勿手动编辑。",
        "> 源文档位于 `docs/`；更新索引：`python scripts/build_kb.py`。",
        "",
        f"- 文档数：**{len(docs)}**",
        f"- 标签数：**{len(by_tag)}**",
        f"- 最近构建：{now}",
        "",
    ]
    if by_tag:
        lines += ["## 按标签浏览", ""]
        for tag in sorted(by_tag, key=lambda t: (-len(by_tag[t]), t)):
            lines.append(f"### {tag}（{len(by_tag[tag])}）")
            lines.append("")
            for doc in by_tag[tag]:
                lines.append(
                    f'- [{doc["title"]}](../{doc["path"]}) — {doc["date"]} — {doc["excerpt"][:80]}'
                )
            lines.append("")
    lines += [
        "## 全部文档",
        "",
        "| 标题 | 路径 | 更新日期 | 标签 |",
        "| --- | --- | --- | --- |",
    ]
    for doc in docs:
        tags = ", ".join(doc["tags"]) or "-"
        lines.append(
            f'| [{doc["title"]}](../{doc["path"]}) | `{doc["path"]}` | {doc["date"]} | {tags} |'
        )
    return "\n".join(lines) + "\n"


SITE_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>我的知识库</title>
<style>
:root{--bg:#f7f8fa;--panel:#fff;--ink:#1f2329;--muted:#646a73;--line:#e5e6eb;--accent:#2563eb;--accent-soft:#e8f0fe;--code:#f2f3f5}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--ink);font-size:14px;line-height:1.65}
header{background:var(--panel);border-bottom:1px solid var(--line);padding:14px 22px;display:flex;align-items:baseline;gap:16px;position:sticky;top:0;z-index:5}
header h1{font-size:17px;margin:0}
header .meta{color:var(--muted);font-size:12px}
.layout{display:grid;grid-template-columns:300px 1fr;min-height:calc(100vh - 52px)}
aside{background:var(--panel);border-right:1px solid var(--line);padding:16px;overflow:auto;max-height:calc(100vh - 52px);position:sticky;top:52px}
input[type=search]{width:100%;padding:9px 11px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink);outline:none}
input[type=search]:focus{border-color:var(--accent)}
.tags{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}
.tag{border:1px solid var(--line);background:var(--bg);border-radius:999px;padding:3px 10px;font-size:12px;cursor:pointer;color:var(--muted)}
.tag:hover,.tag.on{background:var(--accent-soft);border-color:var(--accent);color:var(--accent)}
.doclist{list-style:none;margin:0;padding:0}
.doclist li{padding:9px 10px;border-radius:8px;cursor:pointer;margin-bottom:3px}
.doclist li:hover{background:var(--bg)}
.doclist li.on{background:var(--accent-soft)}
.doclist .t{font-weight:600}
.doclist .s{color:var(--muted);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.doclist .d{color:var(--muted);font-size:11px;margin-top:2px}
main{padding:26px 34px;max-width:900px}
article{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:26px 30px}
article h1{font-size:24px;margin:0 0 6px}
article .meta{color:var(--muted);font-size:12px;margin-bottom:20px}
article h2,article h3{border-bottom:1px solid var(--line);padding-bottom:6px;margin-top:26px}
pre{background:var(--code);padding:14px;border-radius:8px;overflow:auto}
code{background:var(--code);padding:1px 5px;border-radius:4px;font-family:Consolas,Monaco,monospace}
pre code{background:none;padding:0}
blockquote{border-left:3px solid var(--accent);margin:14px 0;padding:6px 14px;background:var(--accent-soft);color:var(--muted)}
table{border-collapse:collapse;width:100%;margin:14px 0}
th,td{border:1px solid var(--line);padding:7px 10px;text-align:left}
th{background:var(--bg)}
a{color:var(--accent)}
.src{display:inline-block;margin-top:24px;font-size:12px;color:var(--muted)}
mark{background:#fff3a3;padding:0 1px}
.empty{color:var(--muted);padding:30px;text-align:center}
@media(max-width:800px){.layout{grid-template-columns:1fr}aside{position:static;max-height:none;border-right:none;border-bottom:1px solid var(--line)}main{padding:18px}}
</style>
</head>
<body>
<header><h1>我的知识库</h1><span class="meta">__STATS__ · 构建于 __BUILD_TIME__</span></header>
<div class="layout">
<aside>
<input type="search" id="q" placeholder="搜索标题、正文或标签…" autocomplete="off">
<div class="tags" id="tags"></div>
<ul class="doclist" id="list"></ul>
</aside>
<main id="article"></main>
</div>
<script>
const DOCS = __DATA__;
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let activeTag = '', query = '', activePath = null;
function initTags(){
  const counts = {};
  DOCS.forEach(d => d.tags.forEach(t => counts[t] = (counts[t]||0)+1));
  const box = document.getElementById('tags');
  box.innerHTML = '<span class="tag on" data-tag="">全部 ' + DOCS.length + '</span>' +
    Object.entries(counts).sort((a,b)=>b[1]-a[1]).map(([t,n]) => '<span class="tag" data-tag="'+esc(t)+'">'+esc(t)+' '+n+'</span>').join('');
  box.querySelectorAll('.tag').forEach(el => el.onclick = () => {
    activeTag = el.dataset.tag;
    box.querySelectorAll('.tag').forEach(x => x.classList.toggle('on', x === el));
    renderList();
  });
}
function hl(s){
  if(!query) return esc(s);
  const i = s.toLowerCase().indexOf(query.toLowerCase());
  if(i<0) return esc(s);
  return esc(s.slice(0,i)) + '<mark>' + esc(s.slice(i,i+query.length)) + '</mark>' + esc(s.slice(i+query.length));
}
function renderList(){
  const q = query.trim().toLowerCase();
  const items = DOCS.filter(d =>
    (!activeTag || d.tags.includes(activeTag)) &&
    (!q || (d.title + ' ' + d.tags.join(' ') + ' ' + d.text).toLowerCase().includes(q))
  );
  document.getElementById('list').innerHTML = items.length ? items.map(d =>
    '<li data-path="'+esc(d.path)+'" class="'+(d.path===activePath?'on':'')+'"><div class="t">'+hl(d.title)+'</div><div class="s">'+hl(d.excerpt)+'</div><div class="d">'+esc(d.date)+(d.tags.length?' · '+d.tags.map(esc).join(', '):'')+'</div></li>'
  ).join('') : '<li class="empty">没有匹配的文档</li>';
  document.querySelectorAll('#list li[data-path]').forEach(li => li.onclick = () => show(li.dataset.path));
}
function show(path){
  const d = DOCS.find(x => x.path === path);
  if(!d) return;
  activePath = path;
  document.getElementById('article').innerHTML =
    '<article><h1>'+esc(d.title)+'</h1><div class="meta">'+esc(d.date)+(d.tags.length?' · '+d.tags.map(esc).join(' · '):'')+' · '+esc(d.path)+'</div>'+
    d.html + '<a class="src" href="../../'+esc(d.path)+'" target="_blank">查看源文档 ↗</a></article>';
  renderList();
}
document.getElementById('q').addEventListener('input', e => { query = e.target.value.trim(); renderList(); });
initTags();
renderList();
if(DOCS.length) show(DOCS[0].path);
</script>
</body>
</html>
"""


def render_site(docs: list[dict], now: str) -> str:
    payload = [
        {
            "path": d["path"],
            "title": d["title"],
            "tags": d["tags"],
            "date": d["date"],
            "excerpt": d["excerpt"],
            "text": d["text"],
            "html": d["html"],
        }
        for d in docs
    ]
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    tag_count = len({tag for d in docs for tag in d["tags"]})
    return (
        SITE_TEMPLATE.replace("__DATA__", data)
        .replace("__STATS__", f"{len(docs)} 篇文档 · {tag_count} 个标签")
        .replace("__BUILD_TIME__", now)
    )


# ---------- 构建主流程 ----------

def load_state() -> dict[str, dict]:
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if state.get("version") != STATE_VERSION:
            return {}
        return state.get("docs", {})
    except (OSError, ValueError, TypeError):
        return {}


def build(force: bool = False) -> int:
    previous = {} if force else load_state()
    paths: list[Path] = []
    if DOCS_DIR.exists():
        paths = sorted(
            (p for p in DOCS_DIR.rglob("*") if p.suffix.lower() in {".md", ".markdown"}),
            key=lambda p: p.relative_to(ROOT).as_posix(),
        )

    docs: list[dict] = []
    stats = {"new": 0, "updated": 0, "unchanged": 0, "removed": 0}
    for path in paths:
        rel = path.relative_to(ROOT).as_posix()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        cached = previous.get(rel)
        if cached and cached.get("hash") == digest:
            doc = cached
            stats["unchanged"] += 1
        else:
            doc = parse_doc(path, ROOT)
            doc["hash"] = digest
            stats["updated" if cached else "new"] += 1
        docs.append(doc)

    stats["removed"] = len(set(previous) - {d["path"] for d in docs})
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    KB_DIR.mkdir(parents=True, exist_ok=True)
    SITE_DIR.mkdir(parents=True, exist_ok=True)
    (KB_DIR / "INDEX.md").write_text(render_index_md(docs, now), encoding="utf-8")
    (KB_DIR / "search-index.json").write_text(
        json.dumps(
            {"generated_at": now, "count": len(docs), "documents": docs},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (SITE_DIR / "index.html").write_text(render_site(docs, now), encoding="utf-8")
    STATE_PATH.write_text(
        json.dumps({"version": STATE_VERSION, "last_build": now, "docs": {d["path"]: d for d in docs}},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        f"构建完成：{len(docs)} 篇文档（新增 {stats['new']} / 更新 {stats['updated']} / "
        f"未变 {stats['unchanged']} / 删除 {stats['removed']}）"
    )
    return 0


def main() -> int:
    global ROOT, DOCS_DIR, KB_DIR, SITE_DIR, STATE_PATH
    parser = argparse.ArgumentParser(description="本地知识库增量构建")
    parser.add_argument("--force", action="store_true", help="忽略缓存，强制全量重建")
    parser.add_argument("--root", default=str(ROOT), help="项目根目录（默认脚本上一级）")
    args = parser.parse_args()
    ROOT = Path(args.root).resolve()
    DOCS_DIR = ROOT / "docs"
    KB_DIR = ROOT / "kb"
    SITE_DIR = KB_DIR / "site"
    STATE_PATH = ROOT / ".kb-state.json"
    return build(args.force)


if __name__ == "__main__":
    sys.exit(main())

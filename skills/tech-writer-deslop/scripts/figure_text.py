#!/usr/bin/env python3
"""把说明图的 HTML 源投影成可扫描的纯文本。

文字为主的说明图（tech-writer 的 references/visuals.md）通常一套写在一个 HTML 里，
每张图一个 `<main id>`。图里的字和正文一样会有 AI 味、会生硬，作者读文章时也不分
「这句在图里」还是「在正文里」。所以去味和调语气要连图一起扫。

投影规则：
- 每张图（`<main>` / `<figure>` / `<section>` / `<article>`）是一段，段前一行
  `## 图 <id>`。这是标题行，各脚本统计段落时会跳过它，只用来告诉读报告的人在哪张图。
- 图里每个块级元素和每个 `<br>` 各占一行：卡片上的一行字本来就是一句独立的话。
- `<code>` 包成反引号，扫描器照常当行内代码跳过，fidelity 照常逐字比对。
- `<style>` `<script>` `<head>` 不扫。

返回 (text, line_map)：line_map[i] 是投影第 i+1 行在 HTML 源里的行号。
扫描器据此把报告里的行号换回图源，读者点过去就是那一行。
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

HTML_SUFFIXES = {".html", ".htm"}

_SKIP = {"style", "script", "head", "title", "template", "noscript"}
_FIGURE = {"main", "figure", "section", "article"}
_BLOCK = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "div", "header",
    "footer", "td", "th", "tr", "table", "blockquote", "figcaption", "dt", "dd",
    "pre", "nav", "aside",
} | _FIGURE
_SPACE = re.compile(r"\s+")


def is_html(path: str | Path) -> bool:
    return Path(path).suffix.lower() in HTML_SUFFIXES


class _Projector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.line_map: list[int] = []
        self.buf: list[str] = []
        self.buf_line = 0
        self.skip = 0
        self.figures = 0

    def _emit(self, text: str, src_line: int) -> None:
        self.lines.append(text)
        self.line_map.append(src_line)

    def _flush(self) -> None:
        text = _SPACE.sub(" ", "".join(self.buf)).strip()
        if text and text.strip("` "):
            self._emit(text, self.buf_line)
        self.buf = []

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "br":
            self._flush()
        elif tag in _FIGURE:
            self._flush()
            line = self.getpos()[0]
            name = dict(attrs).get("id") or f"#{self.figures + 1}"
            self.figures += 1
            if self.lines and self.lines[-1] != "":
                self._emit("", line)
            self._emit(f"## 图 {name}", line)
        elif tag in _BLOCK:
            self._flush()
        elif tag == "code":
            self._data("`")

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag == "code":
            self._data("`")
        elif tag in _FIGURE:
            self._flush()
            self._emit("", self.getpos()[0])
        elif tag in _BLOCK:
            self._flush()

    def handle_data(self, data):
        if not self.skip:
            self._data(data)

    def _data(self, data: str) -> None:
        if not self.buf and not data.strip():
            return
        if not self.buf:
            self.buf_line = self.getpos()[0]
        self.buf.append(data)


def project(html: str) -> tuple[str, list[int]]:
    p = _Projector()
    p.feed(html)
    p.close()
    p._flush()
    while p.lines and p.lines[-1] == "":
        p.lines.pop()
        p.line_map.pop()
    return "\n".join(p.lines), p.line_map


def load(path: str | Path) -> tuple[str, list[int] | None]:
    """读一个待扫描的文件。Markdown 原样返回；HTML 图源返回投影和行号映射。"""
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    if is_html(path):
        return project(raw)
    return raw, None


def remap(line: int, line_map: list[int] | None) -> int:
    """投影行号（1-based）换回 HTML 源行号；Markdown 不变。"""
    if not line_map or not 1 <= line <= len(line_map):
        return line
    return line_map[line - 1]


if __name__ == "__main__":
    import sys

    for arg in sys.argv[1:]:
        text, mapping = load(arg)
        for i, row in enumerate(text.split("\n"), 1):
            print(f"{remap(i, mapping):>5}  {row}")

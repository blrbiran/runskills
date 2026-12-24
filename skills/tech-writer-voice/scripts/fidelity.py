#!/usr/bin/env python3
"""技术保真检查：确认语体改写没有顺手改掉技术内容。

语体改写最大的风险不是改不动，是**改的时候顺手改掉事实**。一个被「改得更通顺」
的命令行参数，读者照着敲会失败，而这个错误由作者署名承担。这类错误肉眼极难发现，
所以每次改完都跑一遍——不是不信任你，是这种错误的代价不对称。

用法：
    python3 fidelity.py 改前.md 改后.md
    python3 fidelity.py 改前.md 改后.md --json
    python3 fidelity.py 改前.html 改后.html      说明图的 HTML 源：比对命令和数字

改过的图按约定另存成带新版本号的文件名（tech-writer 的 references/visuals.md）。
正文里只差版本号的图片引用（`-v14-` → `-v15-`）算换版，新图存在就不算改坏。

退出码：全 PASS 返回 0，有 FAIL 返回 1（可以挂进 CI 或 pre-commit）。
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

FENCE_RE = re.compile(r"^([ \t]*)(`{3,}|~{3,})(.*)$")
INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)([^\n]+?)(?<!`)\1(?!`)")
URL_RE = re.compile(r"https?://[^\s)\]<>，。；、！？：]+")
NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(?:[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"|(?:v[0-9]+(?:\.[0-9]+)+|[0-9]+(?:\.[0-9]+){2,})(?:-[a-zA-Z0-9.]+)?"
    r"|[+\-−]?[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?(?:[ \t]*[%％]|[A-Za-zµμ]+)?)"
    r"(?![A-Za-z0-9_]|\.[0-9])"
)
NUMBERING_RE = re.compile(r"(?m)^ {0,3}(?:#{1,6}[ \t]+[0-9]+(?:\.[0-9]+)+\.?|"
                         r"(?:#{1,6}[ \t]+)?[0-9]+[.)、])[ \t]+")
# Focus on inline destinations and reference definitions; this is not a full Markdown parser.
LABEL_TEXT = r"(?:\\.|[^\[\]\\\n])*"
LABEL = r"\[((?:\\.|[^\[\]\\\n]|\[" + LABEL_TEXT + r"\])*)\]"
DESTINATION = r"(<[^<>\n]+>|(?:\\.|[^\s()\\<>]|\([^()\s]*\))+)"
TITLE = r"(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*"
INLINE_LINK = re.compile(r"(?<!\\)(!?)" + LABEL + r"\([ \t]*" + DESTINATION + TITLE + r"\)")
REFERENCE_DEF = re.compile(r"(?m)^ {0,3}" + LABEL + r":[ \t]*(?:\n[ \t]*)?" + DESTINATION + TITLE + r"$")
REFERENCE_USE = re.compile(r"(?<!\\)(!?)" + LABEL + r"(?:" + LABEL + r")?(?!\()")
VERSION_TOKEN = re.compile(r"(?<![A-Za-z0-9])v[0-9]+(?![A-Za-z0-9])")


def split_fenced_code(text: str) -> tuple[list[str], str]:
    """Apply the same fence boundaries to code extraction and prose masking."""
    blocks, prose, current = [], [], []
    marker = ""
    max_indent = 3
    for raw_line in text.split("\n"):
        line = raw_line.removesuffix("\r")
        match = FENCE_RE.match(line)
        if marker:
            if match:
                indent, run, suffix = match.groups()
                if (run.startswith(marker) and not suffix.strip(" \t")
                        and len(indent.expandtabs(4)) <= max_indent):
                    blocks.append("\n".join(current))
                    marker = ""
                    continue
            current.append(raw_line)
        elif match and (match[2][0] == "~" or "`" not in match[3]):
            marker, current = match[2], []
            # Preserve fences in indented/list content, but don't treat an
            # indented code line in a top-level fence as its closing delimiter.
            max_indent = max(3, len(match[1].expandtabs(4)))
        else:
            prose.append(line)
    if marker:
        blocks.append("\n".join(current))
    return blocks, "\n".join(prose)


def markdown_targets(prose: str) -> tuple[Counter, str]:
    """Count link/image destinations but leave their display text editable."""
    targets = Counter()
    references = {}

    def key(label):
        return " ".join(label.split()).casefold()

    def definition(match):
        label, target = match.groups()
        target = target.removeprefix("<").removesuffix(">")
        references.setdefault(key(label), target)
        targets["引用定义", target] += 1
        return ""

    def inline(match):
        image, label, target = match.groups()
        targets["图片" if image else "链接", target.removeprefix("<").removesuffix(">")] += 1
        return INLINE_LINK.sub(inline, label) if not image else label

    def reference(match):
        image, label, ref = match.groups()
        target = references.get(key(ref or label))
        if target is None:
            return match[0]
        targets["图片" if image else "链接", target] += 1
        return label

    prose = REFERENCE_DEF.sub(definition, prose)
    prose = INLINE_LINK.sub(inline, prose)
    return targets, REFERENCE_USE.sub(reference, prose)


def relative_image(directory: Path, target: str) -> Path | None:
    """Resolve a local image without fetching remote resources."""
    parts = urlsplit(re.sub(r"\\([()\\ ])", r"\1", target))
    path = Path(unquote(parts.path))
    if parts.scheme or parts.netloc or not parts.path or path.is_absolute():
        return None
    return directory / path


def version_swaps(old_links: Counter, new_links: Counter, new_dir: Path) -> tuple:
    """把只差版本号的图片引用配对，从两边的计数里拿掉。

    返回 (换版列表, 新图找不到的列表)。没有版本号的图片不参与配对：
    换成一张名字完全不同的图，仍然要作者看过才算数。
    """
    swaps, missing = [], []
    for kind, old_target in sorted((old_links - new_links).elements()):
        if kind != "图片" or not VERSION_TOKEN.search(old_target):
            continue
        key = VERSION_TOKEN.sub("v#", old_target)
        match = next((t for k, t in sorted((new_links - old_links).elements())
                      if k == kind and t != old_target
                      and VERSION_TOKEN.sub("v#", t) == key), None)
        if match is None:
            continue
        old_links[kind, old_target] -= 1
        new_links[kind, match] -= 1
        swaps.append(f"{old_target} → {match}")
        image = relative_image(new_dir, match)
        if image and not image.is_file():
            missing.append(match)
    return swaps, missing


def read_source(path: Path) -> str:
    """Markdown 原样读；说明图的 HTML 源先投影成文本，<code> 变成行内代码。"""
    if path.suffix.lower() in {".html", ".htm"}:
        from voice import figure_text_module

        ft = figure_text_module()
        if ft is None:
            raise OSError("比对图源 HTML 需要 tech-writer-deslop/scripts/figure_text.py，没找到")
        return ft.load(path)[0]
    return path.read_bytes().decode("utf-8")


def check(old_path: str, new_path: str) -> tuple:
    old_file, new_file = Path(old_path), Path(new_path)
    old = read_source(old_file)
    new = read_source(new_file)
    results = []

    def add(name, ok, detail=""):
        results.append({"check": name, "passed": ok, "detail": detail})

    # 1. 代码块逐字节
    bo, old_prose = split_fenced_code(old)
    bn, new_prose = split_fenced_code(new)
    if len(bo) != len(bn):
        add("代码块数量", False, f"{len(bo)} → {len(bn)}，块被增删了")
    else:
        bad = [i for i, (a, b) in enumerate(zip(bo, bn)) if a != b]
        add("代码块逐字节保真",
            not bad,
            f"{len(bn)} 块全部一致" if not bad else f"第 {bad} 块被改动")

    def compare(name, before, after, repeats_ok=False):
        lost, gained = before - after, after - before
        # 口语化常把原文已有的命令或数字再提一次，没有丢失就不算改坏；
        # 有丢失时照旧全部报出，「5 改成 6」不会因为别处有 6 而漏掉。
        if repeats_ok and gained and not lost and all(before[k] for k in gained):
            add(name, True, f"一致，另外重复提到：{sorted(gained)}")
            return
        detail = "；".join(f"{direction}：{sorted(values.elements())}"
                          for direction, values in (("丢失", lost), ("新增", gained)) if values)
        add(name, not (lost or gained), detail or "一致")

    # Compare opaque tokens in both directions. Surrounding prose may be reordered.
    compare("行内代码", *(Counter(m[2] for m in INLINE_CODE_RE.finditer(t))
                        for t in (old_prose, new_prose)), repeats_ok=True)
    old_links, old_text = markdown_targets(INLINE_CODE_RE.sub(" ", old_prose))
    new_links, new_text = markdown_targets(INLINE_CODE_RE.sub(" ", new_prose))
    swaps, missing = version_swaps(old_links, new_links, new_file.parent)
    if swaps:
        detail = "；".join(swaps)
        if missing:
            detail += f"；新图找不到：{missing}"
        add("图片换成新版本", not missing, detail)
    compare("Markdown 链接与图片目标", +old_links, +new_links)
    compare("正文 URL", *(Counter(URL_RE.findall(t)) for t in (old_text, new_text)))
    compare("数字、百分比、版本与日期", *(
        Counter(NUM_RE.findall(NUMBERING_RE.sub("", URL_RE.sub(" ", t))))
        for t in (old_text, new_text)
    ), repeats_ok=True)

    # A same-spelled relative URL can break solely because the output moved.
    broken = []
    for kind, target in old_links & new_links:
        if kind == "图片":
            before = relative_image(old_file.parent, target)
            after = relative_image(new_file.parent, target)
            if before and after and before.is_file() and not after.is_file():
                broken.append(target)
    add("原本存在的相对图片仍可打开", not broken, f"找不到：{sorted(broken)}" if broken else "无失联")

    ok = all(r["passed"] for r in results)
    return ok, results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="语体改写的技术保真检查")
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    try:
        ok, results = check(a.old, a.new)
    except OSError as e:
        print(f"读不了文件：{e}", file=sys.stderr)
        return 1

    if a.json:
        print(json.dumps({"passed": ok, "checks": results},
                         ensure_ascii=False, indent=2))
    else:
        print(f"技术保真：{a.old}  →  {a.new}")
        for r in results:
            print(f"  {'PASS' if r['passed'] else 'FAIL'}  {r['check']}"
                  f"{'：' + r['detail'] if r['detail'] else ''}")
        print(f"\n结果：{'PASS' if ok else 'FAIL —— 改坏了技术内容，修完重跑'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""技术保真检查：确认语体改写没有顺手改掉技术内容。

语体改写最大的风险不是改不动，是**改的时候顺手改掉事实**。一个被「改得更通顺」
的命令行参数，读者照着敲会失败，而这个错误由作者署名承担。这类错误肉眼极难发现，
所以每次改完都跑一遍——不是不信任你，是这种错误的代价不对称。

用法：
    python3 fidelity.py 改前.md 改后.md
    python3 fidelity.py 改前.md 改后.md --json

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

FENCE_RE = re.compile(r"^(\s*)(```+|~~~+)")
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


def code_blocks(text: str) -> list:
    """按出现顺序返回围栏代码块内容（不含围栏行本身）。"""
    out, cur, in_fence, marker = [], [], False, ""
    for line in text.split("\n"):
        m = FENCE_RE.match(line)
        if m:
            if not in_fence:
                in_fence, marker, cur = True, m.group(2), []
                continue
            if m.group(2) == marker:
                in_fence = False
                out.append("\n".join(cur))
                continue
        if in_fence:
            cur.append(line)
    return out


def strip_code(text: str) -> str:
    """去掉围栏代码块，留下散文（用来采集散文里的行内 code）。"""
    out, in_fence, marker = [], False, ""
    for line in text.split("\n"):
        m = FENCE_RE.match(line)
        if m:
            if not in_fence:
                in_fence, marker = True, m.group(2)
            elif m.group(2) == marker:
                in_fence = False
            continue
        if not in_fence:
            out.append(line)
    return "\n".join(out)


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


def check(old_path: str, new_path: str) -> tuple:
    old_file, new_file = Path(old_path), Path(new_path)
    old = old_file.read_bytes().decode("utf-8")
    new = new_file.read_bytes().decode("utf-8")
    results = []

    def add(name, ok, detail=""):
        results.append({"check": name, "passed": ok, "detail": detail})

    # 1. 代码块逐字节
    bo, bn = code_blocks(old), code_blocks(new)
    if len(bo) != len(bn):
        add("代码块数量", False, f"{len(bo)} → {len(bn)}，块被增删了")
    else:
        bad = [i for i, (a, b) in enumerate(zip(bo, bn)) if a != b]
        add("代码块逐字节保真",
            not bad,
            f"{len(bn)} 块全部一致" if not bad else f"第 {bad} 块被改动")

    def compare(name, before, after):
        lost, gained = before - after, after - before
        detail = "；".join(f"{direction}：{sorted(values.elements())}"
                          for direction, values in (("丢失", lost), ("新增", gained)) if values)
        add(name, not (lost or gained), detail or "一致")

    # Compare opaque tokens in both directions. Surrounding prose may be reordered.
    old_prose, new_prose = (strip_code(t.replace("\r\n", "\n")) for t in (old, new))
    compare("行内代码", *(Counter(m[2] for m in INLINE_CODE_RE.finditer(t))
                        for t in (old_prose, new_prose)))
    old_links, old_text = markdown_targets(INLINE_CODE_RE.sub(" ", old_prose))
    new_links, new_text = markdown_targets(INLINE_CODE_RE.sub(" ", new_prose))
    compare("Markdown 链接与图片目标", old_links, new_links)
    compare("正文 URL", *(Counter(URL_RE.findall(t)) for t in (old_text, new_text)))
    compare("数字、百分比、版本与日期", *(
        Counter(NUM_RE.findall(NUMBERING_RE.sub("", URL_RE.sub(" ", t))))
        for t in (old_text, new_text)
    ))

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

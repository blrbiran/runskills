#!/usr/bin/env python3
"""Check that every conclusion in a research report says how it is known and what it is.

Each list item outside the skipped sections must carry one grade (how we know it):
  〔算〕       computed from data; must name the script, command or data file in `backticks`
  〔查·高/中/低〕 looked up; must link the source and state a confidence
  〔告〕       told by the author or someone involved (their own backend numbers, account history)
  〔判〕       our own judgement or guess
and, on a second axis, what it is. Unmarked means a checkable fact; otherwise:
  ·观点  on 查/告: someone else's opinion; must say whose (「X 认为」「X 说」)
  ·主观  on 算: the computation has a subjective step; must spell out 「主观步骤：…」
  〔判〕 is always our opinion.
A nested item inherits its parent's grade. Tables and code blocks are data, not claims.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SKIP_SECTIONS = ('要回答的问题', '还没核实的', '信息源')
GRADE = re.compile(r'〔(算|查|告|判)(?:[·・]([^〕]*))?〕')
ITEM = re.compile(r'^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$')
LINK = re.compile(r'https?://')
CODE = re.compile(r'`[^`]+`')
LEVELS = ('高', '中', '低')
ATTRIBUTION = re.compile(r'认为|觉得|说|指出|表示|批评|评价|预测|主张|声称|建议')


def check(text: str, skip=SKIP_SECTIONS):
    counts = {'算': 0, '查': 0, '告': 0, '判': 0}
    confidence = {k: 0 for k in LEVELS}
    nature = {'事实': 0, '别人的观点': 0, '含主观步骤的计算': 0, '我们的判断': 0}
    problems = []
    in_code = False
    skipping = False
    parents = []  # (indent, graded)
    for no, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith('```'):
            in_code = not in_code
            continue
        if in_code:
            continue
        if line.startswith('#'):
            skipping = any(s in line for s in skip)
            parents = []
            continue
        m = ITEM.match(line)
        if not m:
            if line.strip() and not line.startswith((' ', '\t')):
                parents = []  # a paragraph or table ends the list
            continue
        if skipping:
            continue
        indent, body = len(m.group(1).expandtabs(4)), m.group(2)
        while parents and parents[-1][0] >= indent:
            parents.pop()
        grades = GRADE.findall(body)
        inherited = any(g for _, g in parents)
        parents.append((indent, bool(grades) or inherited))
        if not grades:
            if not inherited:
                problems.append({'line': no, 'text': body, 'reason': '没有分级：标〔算〕〔查·高/中/低〕〔告〕或〔判〕'})
            continue
        for kind, mods in grades:
            mods = set(re.split(r'[·・]', mods)) if mods else set()
            level = next((m for m in mods if m in LEVELS), None)
            counts[kind] += 1
            if kind == '判':
                nature['我们的判断'] += 1
            elif '观点' in mods:
                nature['别人的观点'] += 1
                if not ATTRIBUTION.search(GRADE.sub('', body)):
                    problems.append({'line': no, 'text': body, 'reason': '观点没写是谁的观点：用「X 认为」「X 说」点名'})
            elif kind == '算' and '主观' in mods:
                nature['含主观步骤的计算'] += 1
                if '主观步骤' not in body:
                    problems.append({'line': no, 'text': body, 'reason': '〔算·主观〕没写出主观步骤：加「主观步骤：…」'})
            else:
                nature['事实'] += 1
            if kind == '查':
                if level is None:
                    problems.append({'line': no, 'text': body, 'reason': '〔查〕缺置信度：写成〔查·高〕〔查·中〕或〔查·低〕'})
                else:
                    confidence[level] += 1
                if not LINK.search(body):
                    problems.append({'line': no, 'text': body, 'reason': '〔查〕缺出处链接'})
            elif kind == '算' and not CODE.search(body):
                problems.append({'line': no, 'text': body, 'reason': '〔算〕没写怎么复现：用反引号写出脚本、命令或数据文件'})
    return {'counts': counts, 'confidence': confidence, 'nature': nature, 'problems': problems}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('report', type=Path)
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()
    result = check(args.report.read_text(encoding='utf-8'))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        c, conf = result['counts'], result['confidence']
        print(f"怎么知道的：算 {c['算']} · 查 {c['查']}（高 {conf['高']} / 中 {conf['中']} / 低 {conf['低']}）· 告 {c['告']} · 判 {c['判']}")
        print('是什么：' + ' · '.join(f'{k} {v}' for k, v in result['nature'].items()))
        for p in result['problems']:
            print(f"L{p['line']}  {p['reason']}\n      {p['text'][:80]}")
        if not result['problems']:
            print('每条结论都分了级。')
    sys.exit(1 if result['problems'] else 0)


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Top Hacker News stories of the last N days, filtered to AI topics, via the public
Algolia API (no login). Each row carries both the article link and the HN discussion
link: points and comments measure what the English tech crowd argued about, not
whether the article is right.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.parse
import urllib.request

API = 'https://hn.algolia.com/api/v1/search'
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) article-research/1.0'
DEFAULT_MATCH = (r'\b(ai|llms?|agents?|agentic|claude|anthropic|openai|gpt|chatgpt|gemini|deepmind|'
                 r'llama|mistral|deepseek|qwen|codex|copilot|mcp|model|models|inference|rag|'
                 r'transformer|prompt|vibe coding)\b')


def fetch(days, min_points, now):
    since = int(now) - days * 86400
    q = urllib.parse.urlencode({'tags': 'story', 'hitsPerPage': 1000,
                                'numericFilters': f'created_at_i>{since},points>{min_points}'})
    req = urllib.request.Request(f'{API}?{q}', headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def rows_of(data, match):
    pat = re.compile(match, re.I)
    rows = []
    for h in data.get('hits', []):
        title = h.get('title') or ''
        if not pat.search(title):
            continue
        hn = f"https://news.ycombinator.com/item?id={h['objectID']}"
        rows.append({'date': (h.get('created_at') or '')[:10], 'points': h.get('points') or 0,
                     'comments': h.get('num_comments') or 0, 'title': title,
                     'url': h.get('url') or hn, 'hn': hn})
    if not data.get('hits'):
        raise SystemExit('Algolia 没有返回任何帖子：检查网络或调低 --min-points')
    return sorted(rows, key=lambda r: r['points'], reverse=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--days', type=int, default=7)
    ap.add_argument('--min-points', type=int, default=100)
    ap.add_argument('--match', default=DEFAULT_MATCH, help='标题正则（默认一组 AI 关键词）')
    ap.add_argument('--limit', type=int, default=30)
    ap.add_argument('--file', help='离线解析已保存的 Algolia JSON')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    data = json.load(open(a.file, encoding='utf-8')) if a.file else fetch(a.days, a.min_points, time.time())
    rows = rows_of(data, a.match)[:a.limit]
    fetched = dt.datetime.now().strftime('%Y-%m-%d %H:%M')
    if a.json:
        print(json.dumps({'fetched_at': fetched, 'days': a.days, 'rows': rows}, ensure_ascii=False, indent=2))
        return
    print(f'## Hacker News AI 热帖（最近 {a.days} 天，≥{a.min_points} 分，抓取于 {fetched}）\n')
    print('| 日期 | 分 | 评论 | 标题 | 讨论 |\n|---|---|---|---|---|')
    for r in rows:
        print(f"| {r['date']} | {r['points']} | {r['comments']} | [{r['title'].replace('|', '/')}]({r['url']}) | [HN]({r['hn']}) |")
    print(f'\n出处：Hacker News，经 Algolia 接口 {API}')


if __name__ == '__main__':
    main()

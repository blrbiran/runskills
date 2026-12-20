#!/usr/bin/env python3
"""Merge WeChat article search hits into an article list and an account ranking.

Input: one or more JSON / JSONL files of search hits, as recorded while searching.
Each hit needs `url` and `title`; `query`, `date`, `account` and `excerpt` are
optional. A saved web_search result (`{"results": [...]}` with `excerpts` and
`publish_date`) is read as is, so search output can be saved straight to a file.

What the script does that is easy to get wrong by hand:
- the same article under several URLs (`/s/<id>?...`, `/s?__biz=..&mid=..&idx=..`)
  counts once;
- the account is read from the article header (`原创 作者 账号 _日期_`) when the hit
  does not name it, and a repost page (36Kr etc.) is credited to the account it says
  it came from (`本文来自微信公众号“新智元”`), counted as a repost signal;
- accounts are ranked by public signals only: distinct articles plus reposts
  elsewhere, then distinct queries that found them, then latest date. There are no read counts.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from collections import defaultdict
from pathlib import Path

MONTHS = {m: i for i, m in enumerate(
    'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(), 1)}
HEADER = re.compile(r'(?:原创|Original)\s+(?:(\S+)\s+)?(\S+)\s+_([^_]+)_')
# 36kr: 本文来自微信公众号“新智元”; huxiu: 本文来自微信公众号： [全天候科技](link) ，作者：…
REPOST = re.compile(r'来自微信公众号\s*[：:]?\s*[\[“"「]*\s*([^”"」\]\s，,：:（(]+)')


def load(paths):
    hits = []
    for p in paths:
        text = Path(p).read_text(encoding='utf-8').strip()
        if not text:
            continue
        if text[0] == '{' and '\n{' not in text:
            data = json.loads(text)
            hits += data.get('results', [data]) if isinstance(data, dict) else data
        elif text[0] == '[':
            hits += json.loads(text)
        else:
            hits += [json.loads(line) for line in text.splitlines() if line.strip()]
    return hits


def article_key(url):
    u = urllib.parse.urlsplit(url)
    if u.netloc != 'mp.weixin.qq.com':
        return None
    m = re.match(r'/s/([\w-]+)', u.path)
    if m:
        return 's/' + m.group(1)
    q = urllib.parse.parse_qs(u.query)
    if q.get('__biz') and q.get('mid'):
        return f'{q["__biz"][0]}/{q["mid"][0]}/{q.get("idx", ["1"])[0]}'
    return None


def parse_date(text):
    if not text:
        return ''
    m = re.search(r'(\d{4})[-年/](\d{1,2})[-月/](\d{1,2})', text)
    if m:
        return f'{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}'
    m = re.search(r'([A-Z][a-z]{2})\w* (\d{1,2}), (\d{4})', text)
    if m and m.group(1) in MONTHS:
        return f'{m.group(3)}-{MONTHS[m.group(1)]:02d}-{int(m.group(2)):02d}'
    return ''


def excerpt_of(hit):
    ex = hit.get('excerpt') or hit.get('excerpts') or hit.get('content') or ''
    return '\n'.join(ex) if isinstance(ex, list) else ex


def merge(hits):
    articles, reposts = {}, defaultdict(set)
    for h in hits:
        url, ex = h.get('url', ''), excerpt_of(h)
        key = article_key(url)
        if key is None:
            found = REPOST.search(ex)
            if found:
                reposts[found.group(1).strip()].add(urllib.parse.urlsplit(url).netloc)
            continue
        head = HEADER.search(ex[:600])
        account = (h.get('account') or (head.group(2) if head else '')).strip()
        title = h.get('title') or ''
        if title.startswith('Weixin Official Accounts Platform'):
            title = ''
        if not title:
            t = re.search(r'^#\s*(.+)$', ex, re.M)
            title = t.group(1).strip() if t else ''
        date = parse_date(h.get('date') or h.get('publish_date') or '') or \
            (parse_date(head.group(3)) if head else '')
        a = articles.setdefault(key, {'url': url.split('?')[0] if key.startswith('s/') else url,
                                      'title': title, 'account': account, 'date': date, 'queries': set()})
        a['title'] = a['title'] or title
        a['account'] = a['account'] or account
        a['date'] = a['date'] or date
        if h.get('query'):
            a['queries'].add(h['query'])
    return list(articles.values()), reposts


def rank(articles, reposts):
    acc = defaultdict(lambda: {'articles': 0, 'queries': set(), 'latest': '', 'titles': []})
    for a in articles:
        name = a['account'] or '（未识别）'
        r = acc[name]
        r['articles'] += 1
        r['queries'] |= a['queries']
        r['latest'] = max(r['latest'], a['date'])
        r['titles'].append(a['title'])
    for name, sites in reposts.items():
        acc[name]['reposted_on'] = sorted(sites)
    rows = [{'account': n, 'articles': r['articles'], 'queries': len(r['queries']),
             'reposted_on': r.get('reposted_on', []), 'latest': r['latest'], 'titles': r['titles']}
            for n, r in acc.items()]
    # A repost by a big platform is as strong a signal as one more article of its own.
    rows.sort(key=lambda r: (r['account'] == '（未识别）', -(r['articles'] + len(r['reposted_on'])),
                             -r['queries'], r['latest'] == '', [-ord(c) for c in r['latest']]))
    return rows


def cell(text):
    return (text or '').replace('|', '\\|').replace('\n', ' ')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('files', nargs='+', help='hit files (JSON, JSONL, or saved web_search output)')
    ap.add_argument('--since', help='drop articles dated before YYYY-MM-DD (undated ones are kept and marked)')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()

    articles, reposts = merge(load(args.files))
    if args.since:
        articles = [a for a in articles if not a['date'] or a['date'] >= args.since]
    if not articles:
        print('FAIL: 没有一条公众号文章（mp.weixin.qq.com）命中；换关键词再搜，别据此下「没人写过」的结论',
              file=sys.stderr)
        return 1
    articles.sort(key=lambda a: a['date'] or '0000', reverse=True)
    accounts = rank(articles, reposts)
    if args.json:
        for a in articles:
            a['queries'] = sorted(a['queries'])
        print(json.dumps({'articles': articles, 'accounts': accounts}, ensure_ascii=False, indent=1))
        return 0
    print(f'## 文章（{len(articles)} 篇，去重后）\n')
    print('| 日期 | 公众号 | 标题 | 命中查询数 |\n|---|---|---|---|')
    for a in articles:
        print(f'| {a["date"] or "日期未知"} | {cell(a["account"]) or "（未识别）"} | '
              f'[{cell(a["title"]) or "（无标题）"}]({a["url"]}) | {len(a["queries"])} |')
    print('\n## 账号（按公开信号排序：篇数加被转载数 → 命中查询数 → 最近日期；没有阅读数）\n')
    print('| 公众号 | 篇数 | 被转载到 | 命中查询数 | 最近一篇 |\n|---|---|---|---|---|')
    for r in accounts:
        print(f'| {cell(r["account"])} | {r["articles"]} | {", ".join(r["reposted_on"]) or "—"} | '
              f'{r["queries"]} | {r["latest"] or "未知"} |')
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""List GitHub Trending repositories, or look up given repositories, as a table or JSON.

Trending has no API: this reads the public page https://github.com/trending and fails
loudly when the page no longer parses, rather than returning an empty list.
`--enrich` adds creation date, last push, topics and homepage through the `gh` CLI
(needs `gh auth login`); `--repos` skips Trending and looks up the named repos only,
e.g. to check a star count before quoting it in an article.

Numbers are as of the moment of the run: the output carries the fetch time, and an
article should quote them with that date.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request

URL = 'https://github.com/trending'
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) article-research/1.0'
PERIOD = {'daily': 'today', 'weekly': 'this week', 'monthly': 'this month'}


def number(text):
    return int(text.replace(',', '')) if text else None


def text_of(fragment):
    return html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', fragment))).strip()


def parse(page):
    rows = []
    for chunk in page.split('<article class="Box-row">')[1:]:
        chunk = re.sub(r'<svg.*?</svg>', '', chunk, flags=re.S)
        name = re.search(r'<h2[^>]*>.*?href="/([^/"]+/[^/"]+)"', chunk, re.S)
        if not name:
            continue
        full = name.group(1)
        desc = re.search(r'<p class="col-9[^"]*">(.*?)</p>', chunk, re.S)
        lang = re.search(r'itemprop="programmingLanguage">([^<]+)<', chunk)
        stars = re.search(rf'href="/{re.escape(full)}/stargazers"[^>]*>\s*([\d,]+)', chunk)
        forks = re.search(rf'href="/{re.escape(full)}/forks"[^>]*>\s*([\d,]+)', chunk)
        gained = re.search(r'([\d,]+) stars (?:today|this week|this month)', chunk)
        rows.append({'repo': full, 'url': f'https://github.com/{full}',
                     'description': text_of(desc.group(1)) if desc else '',
                     'language': lang.group(1).strip() if lang else '',
                     'stars': number(stars.group(1)) if stars else None,
                     'forks': number(forks.group(1)) if forks else None,
                     'stars_in_period': number(gained.group(1)) if gained else None})
    return rows


def fetch(since, language, spoken):
    path = URL + (f'/{urllib.parse.quote(language)}' if language else '')
    query = {'since': since, **({'spoken_language_code': spoken} if spoken else {})}
    req = urllib.request.Request(f'{path}?{urllib.parse.urlencode(query)}', headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode('utf-8', 'replace')


def enrich(row):
    out = subprocess.run(['gh', 'api', f'repos/{row["repo"]}'], capture_output=True, text=True)
    if out.returncode:
        row['enrich_error'] = (out.stderr.strip() or 'gh api failed')[:200]
        return row
    data = json.loads(out.stdout)
    row.setdefault('url', data.get('html_url'))
    row.setdefault('description', data.get('description') or '')
    row.setdefault('language', data.get('language') or '')
    row['stars'] = data.get('stargazers_count')
    row['forks'] = data.get('forks_count')
    row.update(created=(data.get('created_at') or '')[:10], pushed=(data.get('pushed_at') or '')[:10],
               topics=data.get('topics') or [], homepage=data.get('homepage') or '',
               owner_type=(data.get('owner') or {}).get('type', ''), archived=data.get('archived', False))
    return row


def markdown(rows, title):
    lines = [f'## {title}', '', '| # | 仓库 | 语言 | 总星 | 期间新增 | 简介 |', '|---|---|---|---|---|---|']
    for i, r in enumerate(rows, 1):
        extra = f'（建于 {r["created"]}）' if r.get('created') else ''
        desc = (r.get('description') or '').replace('|', '\\|')
        lines.append(f'| {i} | [{r["repo"]}]({r["url"]}){extra} | {r.get("language", "")} | '
                     f'{r.get("stars") if r.get("stars") is not None else "?"} | '
                     f'{r.get("stars_in_period") if r.get("stars_in_period") is not None else ""} | {desc} |')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--since', choices=list(PERIOD), default='daily')
    ap.add_argument('--language', help='e.g. python, typescript, rust (Trending URL slug)')
    ap.add_argument('--spoken', help='spoken language code, e.g. zh')
    ap.add_argument('--match', help='keep rows whose name or description matches this regex (case-insensitive)')
    ap.add_argument('--enrich', action='store_true', help='add created/pushed/topics via gh api')
    ap.add_argument('--repos', nargs='+', metavar='OWNER/NAME', help='look up these repos instead of Trending')
    ap.add_argument('--html', help='parse a saved Trending page instead of fetching (offline / tests)')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()

    fetched = dt.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M %Z')
    if args.repos:
        rows = [enrich({'repo': r}) for r in args.repos]
        bad = [r['repo'] for r in rows if 'enrich_error' in r]
        title = f'仓库核实（{fetched}）'
    else:
        page = open(args.html, encoding='utf-8').read() if args.html else fetch(args.since, args.language, args.spoken)
        rows = parse(page)
        if not rows:
            print('FAIL: Trending 页面没解析出任何仓库，可能是页面结构变了；别当成「今天没有热门项目」',
                  file=sys.stderr)
            return 1
        if args.match:
            pat = re.compile(args.match, re.I)
            rows = [r for r in rows if pat.search(r['repo'] + ' ' + r['description'])]
        if args.enrich:
            rows = [enrich(r) for r in rows]
        bad = [r['repo'] for r in rows if 'enrich_error' in r]
        scope = ' / '.join(x for x in (args.language, args.spoken and f'spoken={args.spoken}') if x)
        title = f'GitHub Trending {args.since}{"（" + scope + "）" if scope else ""}，抓取于 {fetched}'

    if args.json:
        print(json.dumps({'title': title, 'fetched': fetched, 'rows': rows}, ensure_ascii=False, indent=1))
    else:
        print(markdown(rows, title))
    if bad:
        print(f'WARN: 这些仓库没查到详情（gh 未登录或仓库不存在）：{bad}', file=sys.stderr)
        return 1 if args.repos else 0
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Hugging Face signals through its public API (no login):

  papers  most-upvoted Daily Papers over the last N days (one API call per day)
  models  currently trending models (trending score is "now", not a time window)

Every row links to its Hugging Face page, which is the citation for the number.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import urllib.parse
import urllib.request

API = 'https://huggingface.co/api'
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) article-research/1.0'


def get(path, **params):
    req = urllib.request.Request(f'{API}/{path}?{urllib.parse.urlencode(params)}', headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def papers_of(days_data):
    seen, rows = set(), []
    for day in days_data:
        for p in day:
            paper = p.get('paper') or {}
            pid = paper.get('id')
            if not pid or pid in seen:
                continue
            seen.add(pid)
            rows.append({'date': (p.get('publishedAt') or paper.get('publishedAt') or '')[:10],
                         'upvotes': paper.get('upvotes') or 0, 'title': p.get('title') or paper.get('title', ''),
                         'url': f'https://huggingface.co/papers/{pid}', 'arxiv': f'https://arxiv.org/abs/{pid}'})
    return sorted(rows, key=lambda r: r['upvotes'], reverse=True)


def models_of(data):
    return [{'model': m['id'], 'task': m.get('pipeline_tag') or '', 'likes': m.get('likes') or 0,
             'downloads': m.get('downloads') or 0, 'created': (m.get('createdAt') or '')[:10],
             'url': f"https://huggingface.co/{m['id']}"} for m in data]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=['papers', 'models'])
    ap.add_argument('--days', type=int, default=7, help='papers：往回看几天')
    ap.add_argument('--limit', type=int, default=20)
    ap.add_argument('--file', help='离线解析已保存的 API JSON（papers 时是一天的列表）')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    fetched = dt.datetime.now().strftime('%Y-%m-%d %H:%M')
    if a.what == 'papers':
        if a.file:
            days = [json.load(open(a.file, encoding='utf-8'))]
        else:
            today = dt.date.today()
            days = [get('daily_papers', date=(today - dt.timedelta(days=i)).isoformat(), limit=100)
                    for i in range(a.days)]
        rows = papers_of(days)[:a.limit]
        head = f'## Hugging Face Daily Papers 高赞（最近 {a.days} 天，抓取于 {fetched}）\n\n| 日期 | 赞 | 标题 |\n|---|---|---|'
        line = lambda r: f"| {r['date']} | {r['upvotes']} | [{r['title'].replace('|', '/')}]({r['url']}) |"
        src = f'{API}/daily_papers?date=YYYY-MM-DD'
    else:
        data = json.load(open(a.file, encoding='utf-8')) if a.file else get(
            'models', sort='trendingScore', limit=a.limit, full='false')
        rows = models_of(data)[:a.limit]
        head = f'## Hugging Face 热门模型（抓取于 {fetched}）\n\n| 模型 | 任务 | 赞 | 下载 | 创建 |\n|---|---|---|---|---|'
        line = lambda r: f"| [{r['model']}]({r['url']}) | {r['task']} | {r['likes']} | {r['downloads']} | {r['created']} |"
        src = f'{API}/models?sort=trendingScore'
    if not rows:
        sys.exit('Hugging Face 接口没有返回任何条目')
    if a.json:
        print(json.dumps({'fetched_at': fetched, 'rows': rows}, ensure_ascii=False, indent=2))
        return
    print(head)
    for r in rows:
        print(line(r))
    print(f'\n出处：{src}')


if __name__ == '__main__':
    main()

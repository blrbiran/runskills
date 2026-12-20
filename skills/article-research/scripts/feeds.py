#!/usr/bin/env python3
"""Recent posts from official AI blogs and a few curated blogs, read through RSS/Atom.

Every row keeps the post's own link and the feed it came from, so a report can cite
each claim. A feed that fails is listed under "抓取失败" instead of silently dropping
out; the run fails only when every feed fails.

Anthropic publishes no feed: read https://www.anthropic.com/news with a fetch tool.
"""
from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import gzip
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) article-research/1.0'
# (name, feed url, kind). kind: official = vendor's own announcement; blog = curated
# practitioner; zh-media = Chinese tech media.
FEEDS = [
    ('OpenAI', 'https://openai.com/news/rss.xml', 'official'),
    ('Google DeepMind', 'https://deepmind.google/blog/rss.xml', 'official'),
    ('Google AI Blog', 'https://blog.google/technology/ai/rss/', 'official'),
    ('Mistral', 'https://mistral.ai/rss.xml', 'official'),
    ('Hugging Face Blog', 'https://huggingface.co/blog/feed.xml', 'official'),
    ('Simon Willison', 'https://simonwillison.net/atom/everything/', 'blog'),
    ('Latent Space', 'https://www.latent.space/feed', 'blog'),
    ('量子位', 'https://www.qbitai.com/feed', 'zh-media'),
]


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read()
    return gzip.decompress(body) if body[:2] == b'\x1f\x8b' else body


def local(tag):
    return tag.rsplit('}', 1)[-1]


def child(node, name):
    return next((c for c in node if local(c.tag) == name), None)


def when(text):
    text = (text or '').strip()
    if not text:
        return None
    try:
        d = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            d = dt.datetime.fromisoformat(text.replace('Z', '+00:00'))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def parse(body, name, feed_url, kind):
    root = ET.fromstring(body)
    posts = []
    for node in root.iter():
        if local(node.tag) not in ('item', 'entry'):
            continue
        title = child(node, 'title')
        link = child(node, 'link')
        href = (link.get('href') or link.text or '').strip() if link is not None else ''
        date = next((when(c.text) for c in node
                     if local(c.tag) in ('pubDate', 'published', 'updated', 'date')), None)
        posts.append({'date': date.date().isoformat() if date else '', '_when': date,
                      'source': name, 'kind': kind, 'feed': feed_url,
                      'title': re.sub(r'\s+', ' ', (title.text or '') if title is not None else '').strip(),
                      'url': href})
    if not posts:
        raise ValueError('没有解析到任何条目')
    return posts


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--days', type=int, default=7, help='只保留最近 N 天（默认 7）')
    ap.add_argument('--match', help='标题正则过滤，不区分大小写')
    ap.add_argument('--only', nargs='+', help='只抓这些来源（按名字）')
    ap.add_argument('--file', help='离线解析一个已保存的 feed（配合 --name）')
    ap.add_argument('--name', default='file')
    ap.add_argument('--now', help='把「现在」设为这个日期（测试用，YYYY-MM-DD）')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    now = (dt.datetime.fromisoformat(a.now).replace(tzinfo=dt.timezone.utc) if a.now
           else dt.datetime.now(dt.timezone.utc))
    cutoff = now - dt.timedelta(days=a.days)
    feeds = [(a.name, a.file, 'file')] if a.file else [
        f for f in FEEDS if not a.only or f[0] in a.only]
    posts, failed = [], []
    for name, url, kind in feeds:
        try:
            body = open(url, 'rb').read() if a.file else fetch(url)
            posts += parse(body, name, url, kind)
        except Exception as e:  # one dead feed must not hide the others
            failed.append({'source': name, 'feed': url, 'error': str(e)[:120]})
    if not posts:
        sys.exit('所有 feed 都抓取失败：' + '; '.join(f"{f['source']}: {f['error']}" for f in failed))

    pat = re.compile(a.match, re.I) if a.match else None
    keep = [p for p in posts if p['_when'] and p['_when'] >= cutoff and (not pat or pat.search(p['title']))]
    keep.sort(key=lambda p: p['_when'], reverse=True)
    for p in keep:
        del p['_when']
    fetched = dt.datetime.now().strftime('%Y-%m-%d %H:%M')
    if a.json:
        print(json.dumps({'fetched_at': fetched, 'days': a.days, 'posts': keep, 'failed': failed},
                         ensure_ascii=False, indent=2))
        return
    print(f'## 官方与博客 feed（最近 {a.days} 天，抓取于 {fetched}）\n')
    print('| 日期 | 来源 | 标题 |\n|---|---|---|')
    for p in keep:
        print(f"| {p['date']} | {p['source']} | [{p['title'].replace('|', '/')}]({p['url']}) |")
    print('\n出处：' + '；'.join(f'{n} {u}' for n, u, _ in feeds))
    if failed:
        print('\n抓取失败：' + '；'.join(f"{f['source']}（{f['error']}）" for f in failed))


if __name__ == '__main__':
    main()

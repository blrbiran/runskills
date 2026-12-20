import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/article-research/scripts'
FIXTURES = ROOT / 'tests/fixtures'


def run(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8')


class GithubTrendingTests(unittest.TestCase):
    def test_parses_saved_page(self):
        p = run('github_trending.py', '--html', FIXTURES / 'github-trending-sample.html', '--json')
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = json.loads(p.stdout)['rows']
        # Total stars and stars gained in the period are the two numbers an article quotes;
        # mixing them up would overstate a project by orders of magnitude.
        self.assertEqual(rows[1], {**rows[1], 'repo': 'Leonxlnx/cinetic', 'stars': 5437,
                                   'forks': 349, 'stars_in_period': 1319, 'language': 'TypeScript'})

    def test_match_filters_by_name_or_description(self):
        p = run('github_trending.py', '--html', FIXTURES / 'github-trending-sample.html', '--json',
                '--match', 'coding agent')
        self.assertEqual([r['repo'] for r in json.loads(p.stdout)['rows']], ['Leonxlnx/cinetic'])

    def test_unparseable_page_fails_instead_of_reporting_nothing_trending(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / 'changed.html'
            page.write_text('<html><body><div class="new-layout">repo</div></body></html>', encoding='utf-8')
            p = run('github_trending.py', '--html', page)
            self.assertEqual(p.returncode, 1)
            self.assertIn('页面结构变了', p.stderr)


class WechatHitsTests(unittest.TestCase):
    def result(self, *extra):
        p = run('wechat_hits.py', FIXTURES / 'wechat-search-sample.json', '--json', *extra)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_same_article_under_two_urls_counts_once(self):
        urls = [a['url'] for a in self.result()['articles']]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(sum('ZxY4wf_pr7ObBrzAa4wWgw' in u for u in urls), 1)

    def test_account_comes_from_header_not_author(self):
        # "原创 零度AI 无糖AI": the author is 零度AI, the account is 无糖AI.
        by_url = {a['url']: a for a in self.result()['articles']}
        self.assertEqual(by_url['https://mp.weixin.qq.com/s/Q16hxNPcPwn6yu2XG83uaw']['account'], '无糖AI')
        self.assertEqual(by_url['https://mp.weixin.qq.com/s/Q16hxNPcPwn6yu2XG83uaw']['date'], '2026-11-17')

    def test_repost_credits_the_source_account(self):
        accounts = {a['account']: a for a in self.result()['accounts']}
        self.assertEqual(accounts['新智元']['reposted_on'], ['www.36kr.com'])

    def test_repost_with_colon_form_credits_the_source_account(self):
        # Huxiu writes "本文来自微信公众号： 全天候科技 ，作者：…" with no quotes.
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / 'hits.jsonl'
            f.write_text(
                '{"url": "https://mp.weixin.qq.com/s/a", "title": "t", "account": "量子位"}\n'
                '{"url": "https://www.huxiu.com/article/1.html", "title": "t2", '
                '"excerpt": "本文来自微信公众号： [全天候科技](https://mp.weixin.qq.com/s?x) ，作者：全天候科技"}\n',
                encoding='utf-8')
            p = run('wechat_hits.py', f, '--json')
            accounts = {a['account']: a for a in json.loads(p.stdout)['accounts']}
            self.assertEqual(accounts['全天候科技']['reposted_on'], ['www.huxiu.com'])

    def test_unknown_account_is_kept_but_ranked_last(self):
        accounts = self.result()['accounts']
        self.assertEqual(accounts[-1]['account'], '（未识别）')

    def test_since_keeps_undated_articles(self):
        articles = self.result('--since', '2026-11-01')['articles']
        self.assertEqual(sorted(a['date'] for a in articles), ['', '2026-11-17'])

    def test_no_wechat_hit_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / 'hits.jsonl'
            f.write_text('{"url": "https://example.com/a", "title": "x"}\n', encoding='utf-8')
            p = run('wechat_hits.py', f)
            self.assertEqual(p.returncode, 1)
            self.assertIn('没有一条公众号文章', p.stderr)


class FeedsTests(unittest.TestCase):
    def posts(self, fixture, *args):
        p = run('feeds.py', '--file', FIXTURES / fixture, '--name', 'X', '--now', '2026-12-20', '--json', *args)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)['posts']

    def test_rss_keeps_window_and_cites_post_and_feed(self):
        posts = self.posts('feed-rss-sample.xml', '--days', '30')
        # The November post is outside the 30-day window; every kept row must carry
        # its own link plus the feed it came from, so a report can cite it.
        self.assertEqual([p['date'] for p in posts], ['2026-12-18', '2026-12-11'])
        self.assertEqual(posts[1]['url'], 'https://openai.com/index/introducing-gpt-6-3-astra/')
        self.assertTrue(all(p['feed'].endswith('feed-rss-sample.xml') for p in posts))

    def test_atom_link_comes_from_href(self):
        posts = self.posts('feed-atom-sample.xml', '--days', '7')
        self.assertEqual(posts[0]['url'], 'https://simonwillison.net/2026/Dec/15/fly-sprites-datasette-agent/')

    def test_unparseable_feed_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / 'bad.xml'
            f.write_text('<html>not a feed</html>', encoding='utf-8')
            p = run('feeds.py', '--file', f)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn('抓取失败', p.stderr)


class HackerNewsTests(unittest.TestCase):
    def test_keeps_ai_stories_with_discussion_link(self):
        p = run('hn_top.py', '--file', FIXTURES / 'hn-sample.json', '--json')
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = json.loads(p.stdout)['rows']
        # The 3000-point SQLite post is not about AI and must not outrank the AI ones.
        self.assertEqual([r['points'] for r in rows], [2372, 1903])
        # Ask-HN style posts have no url: the HN thread itself is the citation.
        self.assertEqual(rows[1]['url'], 'https://news.ycombinator.com/item?id=50927814')


class HuggingFaceTests(unittest.TestCase):
    def test_papers_dedupe_and_link_to_hf_and_arxiv(self):
        p = run('hf_trending.py', 'papers', '--file', FIXTURES / 'hf-papers-sample.json', '--json')
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = json.loads(p.stdout)['rows']
        self.assertEqual([r['upvotes'] for r in rows], [276, 52])
        self.assertEqual(rows[0]['url'], 'https://huggingface.co/papers/2612.22573')
        self.assertEqual(rows[0]['arxiv'], 'https://arxiv.org/abs/2612.22573')

if __name__ == '__main__':
    unittest.main()

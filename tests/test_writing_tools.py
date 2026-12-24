import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILLS = Path(__file__).resolve().parents[1] / 'skills'
SCAN = SKILLS / 'tech-writer-deslop/scripts/scan.py'
VOICE = SKILLS / 'tech-writer-voice/scripts/voice.py'
FIDELITY = SKILLS / 'tech-writer-voice/scripts/fidelity.py'


def run_tool(script, *args):
    proc = subprocess.run([sys.executable, str(script), *map(str, args), '--json'],
                          check=False, capture_output=True, text=True, encoding='utf-8')
    if proc.returncode not in (0, 1) or not proc.stdout:
        raise AssertionError(proc.stderr or f'Unexpected exit {proc.returncode}')
    return proc.returncode, json.loads(proc.stdout)


class DeslopScanTests(unittest.TestCase):
    def test_image_markup_is_not_a_prose_exclamation(self):
        with tempfile.TemporaryDirectory() as tmp:
            article = Path(tmp) / 'article.md'
            article.write_text('这段文字不是感叹句。\n\n![退款流程](assets/退款.png)\n'
                               '![另一个例子][flow]\n\n[flow]: assets/flow.png\n', encoding='utf-8')
            status, result = run_tool(SCAN, article)
            self.assertEqual(status, 0)
            self.assertEqual(result[0]['density']['exclaim']['count'], 0)

    def test_real_exclamations_are_not_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            article = Path(tmp) / 'article.md'
            article.write_text('这个感叹号是真的！\n\n![退款图！](refund.png)\n'
                               '这里的 \\![示例](x.png) 是字面符号。\n', encoding='utf-8')
            status, result = run_tool(SCAN, article)
            self.assertEqual(status, 0)
            self.assertEqual(result[0]['density']['exclaim']['count'], 3)

    def test_nested_brackets_in_image_label_keep_only_prose_punctuation(self):
        with tempfile.TemporaryDirectory() as tmp:
            article = Path(tmp) / 'article.md'
            for text, count in (
                ('![退款流程 [补充 [详情]]](flow.png)', 0),
                ('![退款流程 [补充！]](flow.png)', 1),
                ('![退款流程 [补充]][flow]\n\n[flow]: flow.png', 0),
                ('![退款流程 [补充]]\n\n[退款流程 [补充]]: flow.png', 1),
            ):
                with self.subTest(text=text):
                    article.write_text(text + '\n', encoding='utf-8')
                    _, result = run_tool(SCAN, article)
                    self.assertEqual(result[0]['density']['exclaim']['count'], count)

    def test_counts_only_unresolved_reference_image_sigils(self):
        with tempfile.TemporaryDirectory() as tmp:
            article = Path(tmp) / 'article.md'
            article.write_text('![缩略图]\n![不存在][missing]\n\n[缩略图]: assets/flow.png\n',
                               encoding='utf-8')
            _, result = run_tool(SCAN, article)
            self.assertEqual(result[0]['density']['exclaim']['count'], 1)
            # Check each case separately so two counting errors cannot cancel each other.
            for text, count in (('![缩略图]\n\n[缩略图]: assets/flow.png\n', 0),
                                ('![不存在][missing]\n', 1)):
                with self.subTest(text=text):
                    article.write_text(text, encoding='utf-8')
                    _, result = run_tool(SCAN, article)
                    self.assertEqual(result[0]['density']['exclaim']['count'], count)


class VoiceRegisterTests(unittest.TestCase):
    def test_html_personal_address_is_advisory_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            figure = Path(tmp) / 'card.html'
            figure.write_text('<p>不满足关闭条件的工单留在原列表。</p>\n'
                              '<p>本文记录各个操作入口如何报告错误以及错误发生时需要保留哪些状态以便检查。</p>\n',
                              encoding='utf-8')
            _, reports = run_tool(VOICE, figure)
            density = reports[0]['density']
            address = density['impersonal_para_ratio']
            self.assertEqual(address['value'], 100)
            self.assertTrue(address['advisory'])
            self.assertFalse(address['over'])
            self.assertTrue(density['long_sentence_ratio']['over'])

    def test_formal_register_keeps_the_measurement_but_not_the_personal_address_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            article = Path(tmp) / 'article.md'
            article.write_text('不满足关闭条件的工单留在原列表。\n\n'
                               '本文记录各个操作入口如何报告错误以及错误发生时需要保留哪些状态以便检查。\n',
                               encoding='utf-8')
            _, normal = run_tool(VOICE, article)
            _, formal = run_tool(VOICE, article, '--register', 'formal')
            normal, formal = normal[0], formal[0]
            key = 'impersonal_para_ratio'
            self.assertTrue(normal['density'][key]['over'])
            self.assertFalse(formal['density'][key]['over'])
            self.assertTrue(formal['density'][key]['advisory'])
            self.assertEqual(formal['density'][key]['value'], normal['density'][key]['value'])
            self.assertTrue(formal['density']['long_sentence_ratio']['over'])
            self.assertEqual(formal['hits'], normal['hits'])
            for opts in ([], [str(article), '--diff']):
                with self.subTest(opts=opts):
                    result = subprocess.run([sys.executable, str(VOICE), str(article), *opts,
                                             '--register', 'formal'], capture_output=True, text=True, check=True)
                    row = next(line for line in result.stdout.splitlines() if '无人称段落' in line)
                    self.assertIn('仅参考', row)
                    self.assertNotIn('⚠', row)
                    self.assertNotIn('兹说明', result.stdout)


class VoiceFidelityTests(unittest.TestCase):
    BASE = ('## 2. 行为说明\n\n执行 `--profile core`，处理 8 项，成功率 80%。\n'
            '以 2026-12-15 的 `v7.1.0` 为基准，参照 [官方文档](https://example.com/spec)。\n'
            '![流程图](assets/flow.png)\n\n```sh\nexample --dry-run\n```\n')

    def compare(self, old_text, new_text):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / 'old.md', Path(tmp) / 'new.md'
            old.write_text(old_text, encoding='utf-8')
            new.write_text(new_text, encoding='utf-8')
            return run_tool(FIDELITY, old, new)

    def test_rejects_removed_or_changed_technical_content(self):
        for old, new in (
            (' `--profile core`', ''),
            ('https://example.com/spec', 'https://example.com/other'),
            ('[官方文档](https://example.com/spec)', '官方文档'),
            ('8 项', '9 项'),
            ('80%', '90%'),
            ('2026-12-15', ''),
            (' `v7.1.0`', ''),
            ('assets/flow.png', 'assets/not-there.png'),
            ('![流程图](assets/flow.png)', '流程图'),
            ('example --dry-run', 'example --help'),
        ):
            with self.subTest(old=old, new=new):
                status, result = self.compare(self.BASE, self.BASE.replace(old, new))
                self.assertEqual(status, 1, result)
                self.assertFalse(result['passed'])

    def test_accepts_repeating_a_known_token_but_not_a_new_or_swapped_one(self):
        old = '`/sharpen` 改了 5 处，共 6 版。\n'
        for new, expected in (
            ('`/sharpen` 改了 5 处，共 6 版。第 6 版又用了 `/sharpen`。\n', 0),
            ('`/sharpen` 改了 6 处，共 6 版。\n', 1),
            ('`/sharpen` 改了 5 处，共 6 版，花了 7 天。\n', 1),
            ('`/sharpen` 改了 5 处，共 6 版，再跑 `/reframe`。\n', 1),
        ):
            with self.subTest(new=new):
                status, result = self.compare(old, new)
                self.assertEqual(status, expected, result)

    def test_command_edit_is_detected_when_the_closing_fence_is_longer(self):
        old = '```sh\nexample --dry-run\n````\n\n查看结果。\n'
        status, result = self.compare(old, old.replace('查看结果。', '再看一下结果。'))
        self.assertEqual(status, 0, result)
        status, result = self.compare(old, old.replace('--dry-run', '--apply'))
        self.assertEqual(status, 1, result)

    def test_close_fence_needs_valid_indentation_and_trailing_whitespace(self):
        for fake_close in ('    ````', '```` '):
            with self.subTest(fake_close=fake_close):
                old = f'```sh\n{fake_close}\nexample --dry-run\n```\n'
                status, result = self.compare(old, old.replace('--dry-run', '--apply'))
                self.assertEqual(status, 1, result)

    def test_crlf_reference_next_to_fence_is_checked(self):
        old = '![流程][flow]\r\n[flow]: original.png\r\n```sh\r\necho ok\r\n```'
        status, result = self.compare(old, old.replace('original.png', 'replacement.png'))
        self.assertEqual(status, 1, result)

    def test_unclosed_fence_still_protects_command_content(self):
        old = '~~~~sh\nexample --dry-run\n~~~\n'
        status, result = self.compare(old, old.replace('--dry-run', '--apply'))
        self.assertEqual(status, 1, result)

    def test_accepts_prose_alt_text_and_section_number_changes(self):
        for old, new in (
            ('## 2. 行为说明', '## 9.1 我们怎么验'),
            ('处理 8 项', '会处理 8 项'),
            ('![流程图]', '![退款请求经过哪些步骤]'),
            ('[官方文档]', '[查看官方文档]'),
        ):
            with self.subTest(new=new):
                status, result = self.compare(self.BASE, self.BASE.replace(old, new))
                self.assertEqual(status, 0, result)
                self.assertTrue(result['passed'])

    def test_rejects_a_changed_reference_image_target(self):
        old = '![流程图][flow]\n\n[flow]: <assets/退款 流程.png> "流程图"\n'
        status, result = self.compare(old, old.replace('退款 流程.png', '另一张图.png'))
        self.assertEqual(status, 1, result)

    def test_accepts_prose_around_parenthesized_image_destination(self):
        old = '![流程图](assets/flow(v2).png "旧标题")\n'
        status, result = self.compare(old, '![退款流程](assets/flow(v2).png "新标题")\n')
        self.assertEqual(status, 0, result)
        status, result = self.compare(old, old.replace('flow(v2).png', 'flow(v2).jpg'))
        self.assertEqual(status, 1, result)

    def test_rejects_compact_quantities_and_two_component_versions(self):
        for before, after in (('超时设为 250ms。', '超时设为 500ms。'),
                              ('需要 v1.2。', '需要 v1.3。'),
                              ('原来有 2 个示例，再说一遍是 2 个。', '原来有 2 个示例。')):
            with self.subTest(before=before):
                status, result = self.compare(before, after)
                self.assertEqual(status, 1, result)

    def test_rejects_changed_wrapping_link_and_multiline_image_reference(self):
        for before, after in (
            ('[![流程图](assets/flow.png)](guide.md)', '[![流程图](assets/flow.png)](missing.md)'),
            ('![流程图][flow]\n\n[flow]:\n  assets/flow.png\n',
             '![流程图][flow]\n\n[flow]:\n  assets/missing.png\n'),
        ):
            with self.subTest(before=before):
                status, result = self.compare(before, after)
                self.assertEqual(status, 1, result)

    def test_rejects_image_broken_by_a_new_output_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'assets').mkdir()
            (root / 'assets/flow.svg').write_text('<svg/>', encoding='utf-8')
            (root / 'out').mkdir()
            old, new = root / 'old.md', root / 'out/new.md'
            for file in (old, new):
                file.write_text('![流程图](assets/flow.svg)\n', encoding='utf-8')
            status, result = run_tool(FIDELITY, old, new)
            self.assertEqual(status, 1, result)


if __name__ == '__main__':
    unittest.main()

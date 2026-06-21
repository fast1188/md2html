"""test_md2html.py — md2html v0.1 单元测试 (5 个)
跑法: python -X utf8 -m unittest test_md2html -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import md2html  # noqa: E402


class TestBasics(unittest.TestCase):

    def test_heading_levels(self):
        md = "# H1\n## H2\n### H3"
        out = md2html.md_to_html(md, include_toc=False)
        # 标题含 id (供 TOC 锚点用)
        self.assertIn('<h1 id="h1">H1</h1>', out)
        self.assertIn('<h2 id="h2">H2</h2>', out)
        self.assertIn('<h3 id="h3">H3</h3>', out)

    def test_inline_bold_italic_code_link(self):
        md = "**bold** and *italic* and `code` and [text](https://x.com)"
        out = md2html.md_to_html(md, include_toc=False)
        self.assertIn("<strong>bold</strong>", out)
        self.assertIn("<em>italic</em>", out)
        self.assertIn("<code>code</code>", out)
        self.assertIn('<a href="https://x.com">text</a>', out)
        # URL 也应该被引号转义 (但 href 里是双引号包裹, 实际不需要转义)
        self.assertIn('href="https://x.com"', out)


class TestCodeBlock(unittest.TestCase):

    def test_code_block_python(self):
        md = "```python\ndef hello():\n    print('hi')\n```"
        out = md2html.md_to_html(md, include_toc=False)
        self.assertIn("<pre><code", out)
        self.assertIn('class="lang-python"', out)
        self.assertIn('class="kw">def</span>', out)
        self.assertIn('class="str">&#x27;hi&#x27;</span>', out)

    def test_code_block_no_lang(self):
        md = "```\nplain code\n```"
        out = md2html.md_to_html(md, include_toc=False)
        self.assertIn("<pre><code>", out)
        self.assertIn("plain code", out)
        # 没 lang class
        self.assertNotIn("lang-", out)


class TestToc(unittest.TestCase):

    def test_toc_generation(self):
        md = "# Title\n## Section 1\n### Subsection\n## Section 2"
        out = md2html.md_to_html(md, include_toc=True, title="Test")
        # TOC div + 链接
        self.assertIn('class="toc"', out)
        self.assertIn('href="#title"', out)
        self.assertIn('href="#section-1"', out)
        self.assertIn('href="#section-2"', out)
        # 标题 ID
        self.assertIn('id="title"', out)
        self.assertIn('id="section-1"', out)


class TestMisc(unittest.TestCase):

    def test_ulist_olist(self):
        md = "- item 1\n- item 2\n\n1. first\n2. second"
        out = md2html.md_to_html(md, include_toc=False)
        self.assertIn("<ul>", out)
        self.assertIn("<li>item 1</li>", out)
        self.assertIn("<ol>", out)
        self.assertIn("<li>first</li>", out)

    def test_quote_and_hr(self):
        md = "> quoted\n> line 2\n\n---"
        out = md2html.md_to_html(md, include_toc=False)
        self.assertIn("<blockquote>", out)
        self.assertIn("<hr>", out)

    def test_escape_html(self):
        md = "<script>alert(1)</script>"
        out = md2html.md_to_html(md, include_toc=False)
        self.assertNotIn("<script>alert(1)</script>", out)
        self.assertIn("&lt;script&gt;", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)

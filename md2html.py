"""md2html.py - Markdown → 单 HTML 转换器 v0.1

0 依赖 · ~250 行 ·  支持:
- 标题 (# ## ### ...) + 自动 TOC 目录
- 粗体 / 斜体 / 行内代码 / 删除线
- 链接 [text](url)
- 代码块 ``` lang \n code \n ```  + 简易语法高亮 (关键字 / 字符串 / 数字 / 注释)
- 列表 (- / 1.)
- 引用 (>)
- 水平线 (---)
- 表格 (| col | col |)

用法:
    py md2html.py README.md                          # 输出到 stdout
    py md2html.py README.md -o out.html              # 写文件
    py md2html.py README.md --no-toc --no-theme      # 极简
    py md2html.py README.md --title "My Doc"         # 自定义标题

不解析: 表格 / 图片 / 任务列表 (后续 v0.2)
"""
import argparse
import re
import sys
from pathlib import Path

# GBK 兜底
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# HTML 转义
def esc(s):
    return (s.replace("&", "&amp;")
              .replace("<", "&lt;")
              .replace(">", "&gt;")
              .replace('"', "&quot;")
              .replace("'", "&#x27;"))


# ====== 内联转换 (粗体 / 斜体 / 代码 / 链接) ======
INLINE_RE = re.compile(
    r"(\*\*([^*]+)\*\*)"           # **bold**
    r"|(\*([^*]+)\*)"              # *italic*
    r"|(`([^`]+)`)"                # `code`
    r"|(~~([^~]+)~~)"              # ~~strike~~
    r"|(\[([^\]]+)\]\(([^)]+)\))"  # [text](url)
)

# 保存原始 markdown text 的占位符, 防止高亮 regex 匹配到我们生成的 HTML 标签
_TOKEN_PREFIX = "\x00TKN"
_TOKEN_SUFFIX = "\x00"


def inline(text):
    """替换内联标记 → HTML, 先 escape 全文再处理标记 (安全)"""
    # 1. 全文 escape (防 XSS)
    escaped = esc(text)
    # 2. 替换 markdown 标记 (matched groups 是 esc 后的, 但不重复 escape)
    def repl(m):
        if m.group(1):  # bold
            return f"<strong>{m.group(2)}</strong>"
        if m.group(3):  # italic
            return f"<em>{m.group(4)}</em>"
        if m.group(5):  # code
            return f"<code>{m.group(6)}</code>"
        if m.group(7):  # strike
            return f"<del>{m.group(8)}</del>"
        if m.group(9):  # link
            # url 不 escape (用户写的 URL 不会含 HTML)
            return f'<a href="{m.group(11)}">{m.group(10)}</a>'
        return m.group(0)
    return INLINE_RE.sub(repl, escaped)


# ====== 代码块语法高亮 (简易 4 色) ======
KEYWORDS = {
    "python": ["def", "class", "import", "from", "return", "if", "elif", "else", "for", "while",
               "try", "except", "finally", "with", "as", "lambda", "pass", "break", "continue",
               "yield", "return", "True", "False", "None", "and", "or", "not", "in", "is",
               "global", "nonlocal", "raise", "assert", "async", "await", "def"],
    "javascript": ["function", "var", "let", "const", "if", "else", "for", "while", "do",
                   "return", "class", "extends", "new", "this", "true", "false", "null",
                   "undefined", "import", "export", "from", "default", "async", "await",
                   "try", "catch", "finally", "throw", "typeof", "instanceof"],
    "bash": ["if", "then", "else", "elif", "fi", "for", "while", "do", "done", "case",
             "esac", "function", "return", "exit", "echo", "export", "local", "set"],
}


def highlight_code(code, lang):
    """简易语法高亮, 返回 HTML
    关键: 用占位符保护已生成的 span, 防止后续 regex 重复匹配
    """
    out = esc(code)
    if not lang or lang not in KEYWORDS:
        return out

    def wrap(match, cls):
        """把匹配项包成 span, 用占位符防重匹配"""
        token = f"{_TOKEN_PREFIX}{cls}_{abs(hash(match.group(0)))}{_TOKEN_SUFFIX}"
        wrapped_spans.append((token, f'<span class="{cls}">{match.group(0)}</span>'))
        return token

    wrapped_spans = []
    # 1. 字符串 - esc 后的实体: &quot;...&quot; / &#x27;...&#x27; / `...`
    str_re = re.compile(r"(&quot;[^&\n]*&quot;|&#x27;[^&\n]*&#x27;|`[^`\n]*`)")
    out = str_re.sub(lambda m: wrap(m, "str"), out)
    # 2. 注释 - 在行尾 (python: #, bash: #, js: //)
    # 关键: # 后不能跟 0-9a-f {2-4}; (避免匹配 HTML 实体如 &#x27;)
    if lang in ("python", "bash"):
        com_re = re.compile(r"(?:^|\s)#(?![0-9a-f]{2,4};)[^\n]*$", re.MULTILINE)
    else:
        com_re = re.compile(r"(?:^|\s)//[^\n]*$", re.MULTILINE)
    out = com_re.sub(lambda m: wrap(m, "com"), out)
    # 3. 数字
    num_re = re.compile(r"\b\d+\b")
    out = num_re.sub(lambda m: wrap(m, "num"), out)
    # 4. 关键字 (按长度倒序, 防短词破坏长词)
    kws = sorted(KEYWORDS[lang], key=len, reverse=True)
    kw_re = re.compile(r"\b(" + "|".join(kws) + r")\b")
    out = kw_re.sub(lambda m: wrap(m, "kw"), out)
    # 5. 还原占位符 → 真实 span
    for token, span in wrapped_spans:
        out = out.replace(token, span)
    return out


# ====== 块级解析 ======
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
CODEBLOCK_RE = re.compile(r"^```(\w*)\s*$")
ULIST_RE = re.compile(r"^[\s]*[-*+]\s+(.+)$")
OLIST_RE = re.compile(r"^[\s]*\d+\.\s+(.+)$")
QUOTE_RE = re.compile(r"^>\s*(.*)$")
HR_RE = re.compile(r"^[-*_]{3,}\s*$")


def slugify(s):
    """简单 slug: 小写 + 非字母数字替换 -"""
    s = re.sub(r"[^\w\s\u4e00-\u9fff-]", "", s.lower())
    s = re.sub(r"\s+", "-", s.strip())
    return s or "section"


def parse_blocks(md):
    """解析 markdown 为 HTML 块 + 收集 TOC"""
    lines = md.split("\n")
    blocks = []
    toc = []
    i = 0
    in_code = False
    code_lang = ""
    code_buf = []
    list_stack = []  # [(type, depth)] 当前嵌套列表
    in_quote = False
    quote_buf = []

    def flush_list():
        nonlocal list_stack
        while list_stack:
            t, _ = list_stack.pop()
            blocks.append(f"</{'ol' if t == 'o' else 'ul'}>")
        list_stack = []

    def flush_quote():
        nonlocal in_quote, quote_buf
        if in_quote and quote_buf:
            blocks.append("<blockquote>" + "<br>".join(inline(q) for q in quote_buf) + "</blockquote>")
            quote_buf = []
        in_quote = False

    while i < len(lines):
        line = lines[i]

        # 代码块
        if CODEBLOCK_RE.match(line):
            if not in_code:
                in_code = True
                code_lang = CODEBLOCK_RE.match(line).group(1) or ""
                code_buf = []
            else:
                # 结束代码块
                code = "\n".join(code_buf)
                highlighted = highlight_code(code, code_lang)
                lang_cls = f' class="lang-{code_lang}"' if code_lang else ''
                blocks.append(f'<pre><code{lang_cls}>{highlighted}</code></pre>')
                in_code = False
                code_lang = ""
                code_buf = []
            i += 1
            continue
        if in_code:
            code_buf.append(line)
            i += 1
            continue

        # 水平线
        if HR_RE.match(line):
            flush_list()
            flush_quote()
            blocks.append("<hr>")
            i += 1
            continue

        # 标题
        m = HEADING_RE.match(line)
        if m:
            flush_list()
            flush_quote()
            level = len(m.group(1))
            text = m.group(2)
            anchor = slugify(text)
            toc.append((level, text, anchor))
            blocks.append(f'<h{level} id="{anchor}">{inline(text)}</h{level}>')
            i += 1
            continue

        # 引用
        m = QUOTE_RE.match(line)
        if m:
            if not in_quote:
                in_quote = True
                quote_buf = []
            quote_buf.append(m.group(1))
            i += 1
            continue
        else:
            flush_quote()

        # 列表
        m = ULIST_RE.match(line)
        if m:
            flush_quote()
            if not list_stack or list_stack[-1][0] != "u":
                flush_list()
                blocks.append("<ul>")
                list_stack.append(("u", 0))
            blocks.append(f"<li>{inline(m.group(1))}</li>")
            i += 1
            continue
        m = OLIST_RE.match(line)
        if m:
            flush_quote()
            if not list_stack or list_stack[-1][0] != "o":
                flush_list()
                blocks.append("<ol>")
                list_stack.append(("o", 0))
            blocks.append(f"<li>{inline(m.group(1))}</li>")
            i += 1
            continue

        # 空行 → flush lists
        if not line.strip():
            flush_list()
            i += 1
            continue

        # 普通段落
        flush_list()
        para = [line]
        i += 1
        while i < len(lines) and lines[i].strip() and not HEADING_RE.match(lines[i]) \
                and not CODEBLOCK_RE.match(lines[i]) and not ULIST_RE.match(lines[i]) \
                and not OLIST_RE.match(lines[i]) and not QUOTE_RE.match(lines[i]) \
                and not HR_RE.match(lines[i]):
            para.append(lines[i])
            i += 1
        blocks.append(f"<p>{inline(' '.join(para))}</p>")

    # 收尾
    if in_code and code_buf:
        code = "\n".join(code_buf)
        blocks.append(f"<pre><code>{highlight_code(code, code_lang)}</code></pre>")
    flush_quote()
    flush_list()
    return blocks, toc


# ====== HTML 模板 ======
THEME_CSS = """
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; max-width: 900px; margin: 40px auto; padding: 0 20px; line-height: 1.6; color: #333; }
h1, h2, h3, h4, h5, h6 { color: #2c3e50; margin-top: 24px; }
h1 { border-bottom: 2px solid #eee; padding-bottom: 8px; }
h2 { border-bottom: 1px solid #eee; padding-bottom: 4px; }
code { background: #f4f4f4; padding: 2px 6px; border-radius: 3px; font-family: 'Consolas', monospace; font-size: 0.9em; }
pre { background: #1e1e1e; color: #d4d4d4; padding: 16px; border-radius: 6px; overflow-x: auto; }
pre code { background: transparent; color: inherit; padding: 0; }
.kw { color: #569cd6; font-weight: bold; }
.str { color: #ce9178; }
.num { color: #b5cea8; }
.com { color: #6a9955; font-style: italic; }
blockquote { border-left: 4px solid #ddd; margin: 16px 0; padding: 0 16px; color: #666; }
table { border-collapse: collapse; width: 100%; margin: 16px 0; }
th, td { border: 1px solid #ddd; padding: 8px 12px; text-align: left; }
th { background: #f4f4f4; }
hr { border: 0; border-top: 1px solid #eee; margin: 24px 0; }
a { color: #3498db; text-decoration: none; }
a:hover { text-decoration: underline; }
.toc { background: #f9f9f9; border: 1px solid #eee; border-radius: 6px; padding: 12px 20px; margin: 16px 0; }
.toc ul { list-style: none; padding-left: 0; }
.toc ul ul { padding-left: 20px; }
"""


def render_toc(toc):
    if not toc:
        return ""
    html = ['<div class="toc"><strong>目录</strong><ul>']
    for level, text, anchor in toc:
        if level <= 2:
            indent = level - 1
            html.append(f'<li style="margin-left:{indent*20}px"><a href="#{anchor}">{esc(text)}</a></li>')
    html.append("</ul></div>")
    return "\n".join(html)


def md_to_html(md, title="Document", include_toc=True, include_theme=True):
    blocks, toc = parse_blocks(md)
    body = "\n".join(blocks)
    toc_html = render_toc(toc) if include_toc else ""
    theme = THEME_CSS if include_theme else "body{font-family:sans-serif;max-width:900px;margin:40px auto;padding:0 20px;line-height:1.6;}"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{esc(title)}</title>
<style>{theme}</style>
</head>
<body>
<h1>{esc(title)}</h1>
{toc_html}
{body}
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description="Markdown → HTML 转换器 v0.1")
    ap.add_argument("input", help="输入 .md 文件路径")
    ap.add_argument("-o", "--output", help="输出 .html 路径 (默认 stdout)")
    ap.add_argument("--title", default="Document", help="HTML 标题")
    ap.add_argument("--no-toc", action="store_true", help="不生成目录")
    ap.add_argument("--no-theme", action="store_true", help="用极简 CSS (不引主题)")
    args = ap.parse_args()

    in_path = Path(args.input)
    if not in_path.exists():
        print(f"✗ 文件不存在: {in_path}", file=sys.stderr)
        sys.exit(1)
    md = in_path.read_text(encoding="utf-8", errors="replace")
    html = md_to_html(md, title=args.title, include_toc=not args.no_toc, include_theme=not args.no_theme)

    if args.output:
        Path(args.output).write_text(html, encoding="utf-8")
        print(f"✓ wrote {args.output}  ({len(html)} bytes)")
    else:
        print(html)
    sys.exit(0)


if __name__ == "__main__":
    main()

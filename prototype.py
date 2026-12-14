"""Keep review-only HTML outside the product checkout."""

import hashlib
import html
import re

FILE = "prototype.html"
CSP = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; object-src 'none'"
MARK = '<iframe title="交互原型" sandbox="allow-scripts" referrerpolicy="no-referrer" srcdoc="'


def digest(source):
    return hashlib.sha256(source.encode()).hexdigest()


def wrap(source):
    version = digest(source)[:10]
    document = (
        f'<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{CSP}">'
        + source
    )
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>界面评审 · {version}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;font:13px/1.5 system-ui;color:#284944;height:100vh;height:100dvh;display:flex;flex-direction:column}}
header{{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:9px 16px;background:#eff8f5;border-bottom:1px solid #cfe1db}}
code{{font-size:11px;white-space:nowrap}}iframe{{border:none;flex:1;width:100%}}@media(max-width:480px){{header{{font-size:11px;padding:7px 9px}}}}
</style>
<header><span><b>交互原型</b>　演示数据 · 操作不保存</span><code>{version}</code></header>
{MARK}{html.escape(document, quote=True)}"></iframe></html>"""


def save(d, source):
    source = source.strip()
    if (
        len(source.encode()) > 120000
        or not re.search(r"<html\b", source, re.I)
        or not source.lower().endswith("</html>")
        or not re.search(r"<body\b", source, re.I)
    ):
        raise ValueError("原型 HTML 不完整或过大，请重试生成")
    if re.search(
        r'<(?:iframe|object|embed|base)\b|<meta[^>]*http-equiv\s*=\s*["\']?refresh|<script[^>]*\bsrc\s*=',
        source,
        re.I,
    ):
        raise ValueError("原型包含外部脚本或嵌套页面，请重试")
    path = d / FILE
    tmp = d / "prototype.tmp"
    tmp.write_text(wrap(source))
    tmp.replace(path)
    return digest(source)


def read(d, expected=None):
    path = d / FILE
    if path.is_symlink() or not path.is_file():
        raise ValueError("原型缺失，请重新生成")
    page = path.read_text()
    encoded = page.partition(MARK)[2].partition('"></iframe>')[0]
    source = html.unescape(encoded).removeprefix(
        f'<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{CSP}">'
    )
    if not source or (expected and digest(source) != expected) or page != wrap(source):
        raise ValueError("原型已变化，请重新生成并确认")
    return source

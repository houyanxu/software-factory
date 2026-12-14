"""Deterministic replay of a synthetic feed. Never grant candidate apps external network access."""

import json
import re
from pathlib import Path

from playwright.sync_api import expect

from continuity import NEWS


def check(browser, base, width, folder, n, translated):
    ctx = browser.new_context(
        viewport={"width": width, "height": 850}, service_workers="block"
    )
    rows = json.loads((Path(__file__).parent / "fixtures/dev-feed.json").read_text())[:4]
    seen = []

    def route(r):
        if r.request.url == NEWS:
            seen.append(1)
            if len(seen) > 3:
                return r.abort()
            count = len(seen) + 1
            return r.fulfill(
                json=rows[:count], headers={"Access-Control-Allow-Origin": "*"}
            )
        if r.request.url.startswith(base + "/"):
            return r.continue_()
        r.abort()

    ctx.route("**/*", route)
    p = ctx.new_page()
    p.clock.install()
    p.set_default_timeout(8000)
    shot = f"{width}-{n}.png"
    errors = []
    p.on("pageerror", lambda err: errors.append(str(err)[:350]))
    try:
        p.goto(base)

        def verify(count):
            expect(p.locator("article")).to_have_count(count, timeout=8000)
            for row in rows[:count]:
                a = p.get_by_text(row["title"], exact=True).first
                expect(a).to_be_visible()
                expect(
                    p.locator("article a").filter(has_text=row["title"]).first
                ).to_have_attribute("href", row["url"].split("#")[0])
            if translated:
                for article in p.locator("article").all():
                    for css in [".zh-title", ".zh-summary", ".category-tag"]:
                        expect(article.locator(css)).to_be_visible()
                        expect(article.locator(css)).to_have_text(
                            re.compile("[一-鿿]"), timeout=15000
                        )
                    expect(article.locator(".zh-title")).not_to_have_text(
                        re.compile("翻译中|正在翻译|暂无译文|翻译失败")
                    )

        verify(2)
        p.locator("#refresh").click()
        verify(3)
        p.clock.fast_forward(3600000)
        verify(4)
        if len(seen) != 3:
            raise ValueError("首屏、手动、每小时应各请求一次数据源")
        if p.evaluate("document.documentElement.scrollWidth>innerWidth+2"):
            raise ValueError("真实数据横向溢出")
        p.screenshot(path=folder / shot, full_page=True)
        p.reload()
        expect(p.get_by_text("获取失败，请稍后重试", exact=True)).to_be_visible()
        verify(4)
    except Exception as exc:
        errors.append(str(exc)[:600])
        p.screenshot(path=folder / shot, full_page=True)
    finally:
        ctx.close()
    return dict(
        width=width,
        name="回归 · DEV 数据回放、手动与定时刷新、缓存"
        + ("、双语与摘要" if translated else ""),
        shot=shot,
        errors=errors,
        requests=len(seen),
    )

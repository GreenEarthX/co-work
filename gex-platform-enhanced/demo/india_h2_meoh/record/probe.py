"""probe.py — read a screen as a demo party sees it (development aid for scripting the scenes; writes nothing).

    ./venv/bin/python ../demo/india_h2_meoh/record/probe.py producer_ceo /projects/new [/other/path ...]

Prints each page's visible text (trimmed) and its controls (buttons, links, inputs with their labels).
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2] / "backend")]
from record_scenes import BASE, password  # noqa: E402
import demo_world as W  # noqa: E402

CONTROLS = """() => [...document.querySelectorAll('button, a[href], input, select, textarea, [role=tab]')]
  .filter(e => e.offsetParent !== null)
  .map(e => {
    const lab = e.labels && e.labels[0] ? e.labels[0].innerText : (e.getAttribute('aria-label') || '');
    return `${e.tagName.toLowerCase()}${e.type ? '[' + e.type + ']' : ''} ${(e.innerText || e.value || '').trim().slice(0, 50)}`
      + ` | ${lab.trim().slice(0, 40)} | ${e.getAttribute('placeholder') || ''} ${e.getAttribute('href') || ''}`
      + ` ${e.getAttribute('data-testid') ? '#' + e.getAttribute('data-testid') : ''}`;
  })"""


def main() -> None:
    from playwright.sync_api import sync_playwright
    key, paths = sys.argv[1], sys.argv[2:]
    chars = 2500
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_context(viewport={"width": 1536, "height": 864}).new_page()
        page.goto(f"{BASE}/login")
        page.fill('input[type="email"]', W.email(key))
        page.fill('input[type="password"]', password(key))
        page.click('button[type="submit"]')
        page.wait_for_load_state("networkidle")
        for path in paths:
            page.goto(f"{BASE}{path}")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1500)
            print(f"\n===== {key} {path} -> {page.url}")
            print(page.inner_text("main") if page.locator("main").count() else page.inner_text("body")[:chars][:chars])
            print("--- controls")
            for c in page.evaluate(CONTROLS)[:80]:
                print("  ", c)
        b.close()


if __name__ == "__main__":
    main()

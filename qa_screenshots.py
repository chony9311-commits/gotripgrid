#!/usr/bin/env python3
"""Take QA screenshots of the built site with Playwright (local HTTP server).

Outputs to previews/:
  home_desktop.png      1440x900  /
  seoul_en_desktop.png  1440x900  /en/seoul/
  tokyo_ko_desktop.png  1440x900  /ko/tokyo/
  tokyo_ko_mobile.png   390x844   /ko/tokyo/  (mobile, DPR 2)
  *_full.png            full-page reference captures for visual review
  screenshot_report.json

Uses the bundled Chromium deps under /workspace/.browserdeps when present.
"""
from __future__ import annotations

import glob
import json
import os
import threading
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
OUT = ROOT / "previews"

os.environ.setdefault(
    "LD_LIBRARY_PATH",
    "/workspace/.browserdeps/lib/x86_64-linux-gnu:/workspace/.browserdeps/usr/lib/x86_64-linux-gnu",
)
os.environ.setdefault("FONTCONFIG_PATH", "/workspace/.browserdeps/etc/fonts")
os.environ.setdefault("HOME", "/workspace")


def find_chrome() -> str | None:
    pats = [
        "/workspace/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
        "/workspace/.cache/ms-playwright/chromium-*/chrome-linux64/chrome",
    ]
    for pat in pats:
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[-1]
    return None


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401
        pass


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(QuietHandler, directory=str(DIST))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    chrome = find_chrome()
    shots = [
        # brief-required v2 shots
        ("v2_home_desktop.png", "/", 1440, 900, False, "en-US"),
        ("v2_home_mobile.png", "/", 390, 844, True, "ko-KR"),
        ("v2_calendar.png", "/calendar/", 1440, 900, False, "ko-KR"),
        ("v2_radar.png", "/price-radar/", 1440, 900, False, "ko-KR"),
        # extra v2 QA shots
        ("v2_korea_hub_desktop.png", "/ko/korea/", 1440, 900, False, "ko-KR"),
        ("v2_korea_hub_mobile.png", "/ko/korea/", 390, 844, True, "ko-KR"),
        ("v2_stay_desktop.png", "/stays/deokgu-onsen/", 1440, 900, False, "ko-KR"),
        ("v2_stays_mobile.png", "/stays/", 390, 844, True, "ko-KR"),
        ("v2_weekend.png", "/weekend/", 1440, 900, False, "ko-KR"),
        ("v2_ko_home.png", "/ko/", 1440, 900, False, "ko-KR"),
        ("v2_en_home.png", "/en/", 1440, 900, False, "en-US"),
        ("v2_seoul_desktop.png", "/en/seoul/", 1440, 900, False, "en-US"),
        ("v2_tokyo_desktop.png", "/ko/tokyo/", 1440, 900, False, "ko-KR"),
        ("v2_disclosure.png", "/disclosure/", 1440, 900, False, "en-US"),
    ]
    report = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome, args=[
            "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--font-render-hinting=none",
        ])
        for name, path, w, h, mobile, locale in shots:
            ctx = browser.new_context(
                viewport={"width": w, "height": h},
                device_scale_factor=2 if mobile else 1,
                is_mobile=mobile,
                has_touch=mobile,
                locale=locale,
                user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
                            "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1") if mobile else None,
            )
            pg = ctx.new_page()
            console_errors, failed_requests = [], []
            pg.on("console", lambda m: console_errors.append(m.text[:200]) if m.type == "error" else None)
            pg.on("pageerror", lambda e: console_errors.append("pageerror: " + str(e)[:200]))
            pg.on("requestfailed", lambda r: failed_requests.append(r.url[:200]))
            pg.goto(base + path, wait_until="networkidle", timeout=45000)
            pg.wait_for_timeout(600)
            pg.screenshot(path=str(OUT / name))
            pg.screenshot(path=str(OUT / name.replace(".png", "_full.png")), full_page=True)
            diag = pg.evaluate(
                """() => {
                  const de = document.documentElement;
                  const h1 = document.querySelector('h1');
                  const bodyCS = getComputedStyle(document.body);
                  const h1CS = h1 ? getComputedStyle(h1) : null;
                  const overflow = [...document.querySelectorAll('body *')].filter(el => {
                    const r = el.getBoundingClientRect();
                    return r.right > de.clientWidth + 2 && r.width > 0 && getComputedStyle(el).position !== 'fixed';
                  }).slice(0, 8).map(el => el.tagName + '.' + (el.className || '').toString().split(' ')[0]);
                  return {
                    title: document.title,
                    lang: de.lang,
                    h1: h1 ? h1.innerText.slice(0, 120) : null,
                    h1Font: h1CS ? h1CS.fontFamily.slice(0, 120) : null,
                    h1Size: h1CS ? h1CS.fontSize : null,
                    bodyFont: bodyCS.fontFamily.slice(0, 120),
                    scrollWidth: de.scrollWidth, clientWidth: de.clientWidth,
                    scrollHeight: de.scrollHeight,
                    pageOverflowX: de.scrollWidth > de.clientWidth + 1,
                    overflowEls: overflow,
                    links: document.querySelectorAll('a').length,
                    tables: document.querySelectorAll('table').length,
                    details: document.querySelectorAll('details').length,
                    canonical: document.querySelector('link[rel=canonical]')?.href || null,
                    jsonld: document.querySelectorAll('script[type="application/ld+json"]').length,
                    adTags: document.querySelectorAll('.ad-tag').length,
                    sponsored: document.querySelectorAll('a[rel*="sponsored"]').length,
                  };
                }"""
            )
            diag.update({"file": name, "path": path, "viewport": f"{w}x{h}", "console_errors": console_errors,
                         "failed_requests": failed_requests})
            report.append(diag)
            print(json.dumps(diag, ensure_ascii=False))
            ctx.close()
        browser.close()
    server.shutdown()

    (OUT / "screenshot_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

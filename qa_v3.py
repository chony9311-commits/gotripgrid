#!/usr/bin/env python3
"""TripGrid v3 QA — Playwright screenshots + interaction checks + image/console audit.

Outputs (work/tripgrid_v3_previews/):
  home_desktop.png  home_mobile.png  korea_mobile.png  atlas_desktop.png
  calculators_desktop.png  calculators_mobile.png  packing_mobile.png  weekend_mobile.png
  + extra *_desktop / *_full review captures
  + qa_report.json  (per-page: console errors, failed requests, broken images,
    page overflow, and interaction test results for filters/calculators/checklist)
"""
from __future__ import annotations

import functools
import glob
import json
import os
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
OUT = ROOT.parent / "tripgrid_v3_previews"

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


SCROLL_JS = """() => new Promise(resolve => {
  const de = document.documentElement;
  const step = Math.max(400, Math.round(window.innerHeight * 0.7));
  let y = 0;
  function tick() {
    window.scrollTo(0, y);
    y += step;
    if (y < de.scrollHeight + window.innerHeight) {
      setTimeout(tick, 110);
    } else {
      let tries = 0;
      function waitImgs() {
        const pending = [...document.images].filter(i => !i.complete);
        if (pending.length === 0 || tries > 80) {
          window.scrollTo(0, 0);
          setTimeout(resolve, 300);
        } else {
          tries += 1;
          setTimeout(waitImgs, 100);
        }
      }
      waitImgs();
    }
  }
  tick();
})"""

IMG_CHECK_JS = """() => {
  const imgs = [...document.images];
  const broken = imgs.filter(i => !i.complete || i.naturalWidth === 0)
    .map(i => i.currentSrc || i.src);
  return {
    imgCount: imgs.length,
    broken,
    eager: imgs.filter(i => i.loading === 'eager').length,
    lazy: imgs.filter(i => i.loading === 'lazy').length,
    heroLoaded: (() => { const h = document.querySelector('.home-hero-bg, .hero-photo img'); return h ? (h.complete && h.naturalWidth > 0) : null; })()
  };
}"""

OVERFLOW_JS = """() => {
  const de = document.documentElement;
  const bad = [...document.querySelectorAll('body *')].filter(el => {
    const cs = getComputedStyle(el);
    if (cs.position === 'fixed' || cs.position === 'absolute') return false;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return false;
    if (r.right > de.clientWidth + 2) {
      // inside a horizontal scroll container is OK
      let p = el.parentElement, clipped = false;
      while (p && p !== document.body) {
        const ps = getComputedStyle(p);
        if (ps.overflowX === 'auto' || ps.overflowX === 'scroll' || ps.overflowX === 'hidden') { clipped = true; break; }
        p = p.parentElement;
      }
      return !clipped;
    }
    return false;
  }).slice(0, 10).map(el => el.tagName.toLowerCase() + '.' + String(el.className || '').split(' ').join('.'));
  return { scrollWidth: de.scrollWidth, clientWidth: de.clientWidth, pageOverflowX: de.scrollWidth > de.clientWidth + 1, overflowEls: bad };
}"""


def new_ctx(browser, w, h, mobile, locale="ko-KR"):
    return browser.new_context(
        viewport={"width": w, "height": h},
        device_scale_factor=2 if mobile else 1,
        is_mobile=mobile,
        has_touch=mobile,
        locale=locale,
        permissions=["clipboard-read", "clipboard-write"],
        user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
                    "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1") if mobile else None,
    )


def audit_page(browser, base, path, w, h, mobile, locale="ko-KR"):
    ctx = new_ctx(browser, w, h, mobile, locale)
    pg = ctx.new_page()
    console_errors, failed_requests = [], []
    pg.on("console", lambda m: console_errors.append(m.text[:200]) if m.type == "error" else None)
    pg.on("pageerror", lambda e: console_errors.append("pageerror: " + str(e)[:200]))
    pg.on("requestfailed", lambda r: failed_requests.append(r.url[:200]))
    pg.goto(base + path, wait_until="networkidle", timeout=60000)
    pg.wait_for_timeout(400)
    pg.evaluate(SCROLL_JS)
    imgs = pg.evaluate(IMG_CHECK_JS)
    ov = pg.evaluate(OVERFLOW_JS)
    res = {
        "path": path, "viewport": f"{w}x{h}", "mobile": mobile,
        "console_errors": console_errors, "failed_requests": failed_requests,
        "images": imgs, "overflow": ov,
    }
    return ctx, pg, res


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(QuietHandler, directory=str(DIST))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    chrome = find_chrome()
    # (file, path, width, height, mobile, locale, full_page?)
    shots = [
        ("home_desktop.png", "/", 1440, 900, False, "en-US", False),
        ("home_desktop_full.png", "/", 1440, 900, False, "en-US", True),
        ("home_mobile.png", "/", 390, 844, True, "ko-KR", False),
        ("home_mobile_full.png", "/", 390, 844, True, "ko-KR", True),
        ("korea_mobile.png", "/ko/korea/", 390, 844, True, "ko-KR", False),
        ("korea_desktop.png", "/ko/korea/", 1440, 900, False, "ko-KR", False),
        ("seoul_desktop.png", "/en/seoul/", 1440, 900, False, "en-US", False),
        ("tokyo_desktop.png", "/ko/tokyo/", 1440, 900, False, "ko-KR", False),
        ("atlas_desktop.png", "/ko/tools/atlas/", 1440, 900, False, "ko-KR", False),
        ("atlas_mobile.png", "/ko/tools/atlas/", 390, 844, True, "ko-KR", False),
        ("atlas_desktop_full.png", "/ko/tools/atlas/", 1440, 900, False, "ko-KR", True),
        ("calculators_desktop.png", "/ko/tools/calculators/", 1440, 900, False, "ko-KR", False),
        ("calculators_desktop_full.png", "/ko/tools/calculators/", 1440, 900, False, "ko-KR", True),
        ("calculators_mobile.png", "/ko/tools/calculators/", 390, 844, True, "ko-KR", False),
        ("packing_mobile.png", "/ko/tools/packing/", 390, 844, True, "ko-KR", False),
        ("packing_desktop.png", "/ko/tools/packing/", 1440, 900, False, "ko-KR", False),
        ("weekend_mobile.png", "/weekend/", 390, 844, True, "ko-KR", False),
        ("weekend_mobile_full.png", "/weekend/", 390, 844, True, "ko-KR", True),
        ("weekend_desktop.png", "/weekend/", 1440, 900, False, "ko-KR", False),
        ("tools_desktop.png", "/ko/tools/", 1440, 900, False, "ko-KR", False),
        ("stays_desktop.png", "/stays/", 1440, 900, False, "ko-KR", False),
        ("stay_desktop.png", "/stays/punggi-onsen/", 1440, 900, False, "ko-KR", False),
    ]
    report = {"shots": [], "interactions": {}, "failures": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome, args=[
            "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--font-render-hinting=none",
        ])

        for name, path, w, h, mobile, locale, full in shots:
            ctx, pg, res = audit_page(browser, base, path, w, h, mobile, locale)
            pg.evaluate("window.scrollTo(0,0)")
            pg.wait_for_timeout(250)
            pg.screenshot(path=str(OUT / name), full_page=full)
            res["file"] = name
            report["shots"].append(res)
            print(f"[shot] {name:28s} imgs={res['images']['imgCount']:3d} broken={len(res['images']['broken'])} "
                  f"overflowX={res['overflow']['pageOverflowX']} console={len(res['console_errors'])}")
            ctx.close()

        # ---------------- interaction tests ----------------
        # 1) home destination filter (desktop)
        ctx, pg, res = audit_page(browser, base, "/", 1440, 900, False, "en-US")
        home_filter = {}
        home_filter["initial_count"] = pg.inner_text("[data-filter-scope='dest'] [data-filter-count]")
        pg.click("[data-filter-scope='dest'] .chip[data-filter-key='region'][data-filter-val='유럽']")
        pg.wait_for_timeout(150)
        home_filter["after_region_europe"] = pg.inner_text("[data-filter-scope='dest'] [data-filter-count]")
        home_filter["visible_cards_europe"] = pg.evaluate("document.querySelectorAll('[data-dest-card]:not([hidden])').length")
        home_filter["visible_names_europe"] = pg.evaluate("[...document.querySelectorAll('[data-dest-card]:not([hidden]) .dest-name')].map(e=>e.innerText.split('\\n')[0].trim())")
        pg.click("[data-filter-scope='dest'] .chip[data-filter-key='flight'][data-filter-val='4h']")
        pg.wait_for_timeout(150)
        home_filter["europe_within_4h"] = pg.evaluate("document.querySelectorAll('[data-dest-card]:not([hidden])').length")
        pg.click("[data-filter-scope='dest'] [data-filter-reset]")
        pg.wait_for_timeout(150)
        home_filter["after_reset"] = pg.inner_text("[data-filter-scope='dest'] [data-filter-count]")
        report["interactions"]["home_destfilter"] = home_filter
        report["shots"].append({**res, "file": None, "interaction": "home_destfilter"})
        ctx.close()

        # 2) atlas filters + search (desktop)
        ctx, pg, res = audit_page(browser, base, "/ko/tools/atlas/", 1440, 900, False, "ko-KR")
        atlas = {}
        scope = "[data-filter-scope='atlas']"
        atlas["initial_count"] = pg.inner_text(f"{scope} [data-filter-count]")
        pg.fill("[data-atlas-search]", "일본")
        pg.wait_for_timeout(150)
        atlas["search_japan_count"] = pg.inner_text(f"{scope} [data-filter-count]")
        atlas["search_japan_visible_cards"] = pg.evaluate("document.querySelectorAll('[data-atlas-card]:not([hidden])').length")
        atlas["table_visible_rows"] = pg.evaluate("document.querySelectorAll('.atlas-table tbody tr:not([hidden])').length")
        pg.fill("[data-atlas-search]", "")
        pg.click(f"{scope} .chip[data-filter-key='water'][data-filter-val='yes']")
        pg.wait_for_timeout(150)
        atlas["water_ok_count"] = pg.inner_text(f"{scope} [data-filter-count]")
        pg.click(f"{scope} .chip[data-filter-key='preauth'][data-filter-val='yes']")
        pg.wait_for_timeout(150)
        atlas["water_ok_and_preauth_count"] = pg.inner_text(f"{scope} [data-filter-count]")
        atlas["water_ok_and_preauth_names"] = pg.evaluate("[...document.querySelectorAll('[data-atlas-card]:not([hidden]) h3')].map(e=>e.childNodes[0].textContent.trim())")
        pg.click(f"{scope} [data-filter-reset]")
        pg.wait_for_timeout(150)
        pg.click(f"{scope} .chip[data-filter-key='krfit'][data-filter-val='yes']")
        pg.wait_for_timeout(150)
        atlas["krfit_yes_count"] = pg.inner_text(f"{scope} [data-filter-count]")
        atlas["krfit_yes_names"] = pg.evaluate("[...document.querySelectorAll('[data-atlas-card]:not([hidden]) h3')].map(e=>e.childNodes[0].textContent.trim())")
        pg.click(f"{scope} [data-filter-reset]")
        pg.wait_for_timeout(150)
        atlas["after_reset_count"] = pg.inner_text(f"{scope} [data-filter-count]")
        # impossible combination → empty message
        pg.click(f"{scope} .chip[data-filter-key='region'][data-filter-val='중동']")
        pg.click(f"{scope} .chip[data-filter-key='krfit'][data-filter-val='yes']")
        pg.wait_for_timeout(150)
        atlas["empty_state_shown"] = pg.evaluate("!document.querySelector('[data-filter-scope=atlas] [data-filter-empty]').hidden")
        atlas["empty_state_count"] = pg.inner_text(f"{scope} [data-filter-count]")
        pg.click(f"{scope} [data-filter-reset]")
        report["interactions"]["atlas_filter"] = atlas
        report["shots"].append({**res, "file": None, "interaction": "atlas_filter"})
        ctx.close()

        # 3) calculators (desktop)
        ctx, pg, res = audit_page(browser, base, "/ko/tools/calculators/", 1440, 900, False, "ko-KR")
        calc = {}
        def verdict(cid):
            return pg.inner_text(f"#{cid} .calc-verdict")
        def detail(cid):
            return pg.inner_text(f"#{cid} .calc-detail")
        def action(cid):
            return pg.inner_text(f"#{cid} .calc-action")
        # power
        pg.fill("#pb-mah", "20000")
        pg.wait_for_timeout(120)
        calc["power_20000_3.7"] = {"verdict": verdict("calc-power"), "detail": detail("calc-power"), "action": action("calc-power")}
        pg.fill("#pb-mah", "30000")
        pg.wait_for_timeout(120)
        calc["power_30000_3.7"] = {"verdict": verdict("calc-power"), "detail": detail("calc-power")}
        pg.fill("#pb-mah", "50000")
        pg.wait_for_timeout(120)
        calc["power_50000_3.7"] = {"verdict": verdict("calc-power"), "detail": detail("calc-power")}
        pg.select_option("#pb-volt", "custom")
        pg.wait_for_timeout(100)
        calc["custom_volt_visible"] = pg.evaluate("!document.querySelector('#calc-power [data-custom=volt]').hidden")
        pg.fill("#pb-volt-custom", "3.7")
        pg.fill("#pb-mah", "27000")
        pg.wait_for_timeout(120)
        calc["power_27000_custom"] = {"verdict": verdict("calc-power"), "detail": detail("calc-power")}
        # copy
        pg.click("#calc-power .calc-copy")
        pg.wait_for_timeout(250)
        calc["copy_state_text"] = pg.inner_text("#calc-power [data-copy-state]")
        calc["copy_button_text"] = pg.inner_text("#calc-power .calc-copy")
        try:
            calc["clipboard"] = pg.evaluate("navigator.clipboard.readText()")
        except Exception as e:  # noqa: BLE001
            calc["clipboard"] = f"(unreadable: {e})"
        # liquid
        pg.fill("#lq-ml", "120")
        pg.wait_for_timeout(120)
        calc["liquid_120"] = {"verdict": verdict("calc-liquid"), "detail": detail("calc-liquid")}
        pg.fill("#lq-ml", "80")
        pg.fill("#lq-count", "1")
        pg.wait_for_timeout(120)
        calc["liquid_80x1"] = {"verdict": verdict("calc-liquid"), "detail": detail("calc-liquid")}
        pg.fill("#lq-count", "20")
        pg.wait_for_timeout(120)
        calc["liquid_80x20"] = {"verdict": verdict("calc-liquid"), "detail": detail("calc-liquid")}
        # passport
        pg.fill("#pp-depart", "2027-03-01")
        pg.fill("#pp-expiry", "2027-06-01")
        pg.wait_for_timeout(120)
        calc["passport_92days"] = {"verdict": verdict("calc-passport"), "detail": detail("calc-passport")}
        pg.fill("#pp-expiry", "2028-01-01")
        pg.wait_for_timeout(120)
        calc["passport_ok"] = {"verdict": verdict("calc-passport"), "detail": detail("calc-passport")}
        pg.fill("#pp-expiry", "2027-04-01")
        pg.wait_for_timeout(120)
        calc["passport_short"] = {"verdict": verdict("calc-passport"), "detail": detail("calc-passport")}
        # budget
        pg.fill("#bg-rate", "950")
        pg.fill("#bg-amount", "800")
        pg.fill("#bg-days", "4")
        pg.fill("#bg-people", "2")
        pg.wait_for_timeout(150)
        calc["budget_950_800_4d_2p"] = {"verdict": verdict("calc-budget"), "detail": detail("calc-budget"), "action": action("calc-budget")}
        calc["budget_default_state_before_input"] = pg.evaluate("document.querySelector('#calc-budget [data-out]').dataset.state")
        report["interactions"]["calculators"] = calc
        report["shots"].append({**res, "file": None, "interaction": "calculators"})
        ctx.close()

        # 4) packing checklist: check → reload persists → hide done → reset
        ctx, pg, res = audit_page(browser, base, "/ko/tools/packing/", 390, 844, True, "ko-KR")
        pack = {}
        sec = "[data-packing-theme='japan']"
        pack["initial_count"] = pg.inner_text(f"{sec} [data-pack-count]")
        cbs = pg.query_selector_all(f"{sec} [data-pack-id]")
        for cb in cbs[:3]:
            cb.check()
        pg.wait_for_timeout(150)
        pack["after_3_checks"] = pg.inner_text(f"{sec} [data-pack-count]")
        pack["bar_width"] = pg.evaluate(f"document.querySelector(\"{sec} [data-pack-fill]\").style.width")
        pg.reload(wait_until="networkidle")
        pg.wait_for_timeout(300)
        pack["after_reload_count"] = pg.inner_text(f"{sec} [data-pack-count]")
        pack["after_reload_checked"] = pg.evaluate(f"document.querySelectorAll(\"{sec} [data-pack-id]:checked\").length")
        pack["after_reload_bar"] = pg.evaluate(f"document.querySelector(\"{sec} [data-pack-fill]\").style.width")
        pg.check(f"{sec} [data-pack-hide-done]")
        pg.wait_for_timeout(150)
        pack["visible_items_hide_done"] = pg.evaluate(f"document.querySelectorAll(\"{sec} [data-pack-item]:not([hidden])\").length")
        pack["total_items_japan"] = pg.evaluate(f"document.querySelectorAll(\"{sec} [data-pack-item]\").length")
        pg.uncheck(f"{sec} [data-pack-hide-done]")
        pg.wait_for_timeout(100)
        pack["visible_items_show_all"] = pg.evaluate(f"document.querySelectorAll(\"{sec} [data-pack-item]:not([hidden])\").length")
        pg.click(f"{sec} [data-pack-reset]")
        pg.wait_for_timeout(150)
        pack["after_reset_count"] = pg.inner_text(f"{sec} [data-pack-count]")
        pack["after_reset_checked"] = pg.evaluate(f"document.querySelectorAll(\"{sec} [data-pack-id]:checked\").length")
        pack["themes"] = pg.evaluate("document.querySelectorAll('[data-packing-theme]').length")
        report["interactions"]["packing"] = pack
        report["shots"].append({**res, "file": None, "interaction": "packing"})
        ctx.close()

        # 5) weekend hub checks (mobile): quick buttons, coupang button, photo cards
        ctx, pg, res = audit_page(browser, base, "/weekend/", 390, 844, True, "ko-KR")
        wk = {}
        wk["offday_quick_buttons"] = pg.evaluate("document.querySelectorAll('.offday-btn').length")
        wk["quick_hrefs"] = pg.evaluate("[...document.querySelectorAll('.offday-btn')].map(a=>a.getAttribute('href'))")
        wk["quick_labels"] = pg.evaluate("[...document.querySelectorAll('.offday-btn b')].map(e=>e.innerText)")
        wk["bang"] = pg.evaluate("document.querySelector('.offday-badge') ? document.querySelector('.offday-badge').innerText : null")
        wk["badge_bg"] = pg.evaluate("getComputedStyle(document.querySelector('.offday-badge')).backgroundColor")
        wk["badge_color"] = pg.evaluate("getComputedStyle(document.querySelector('.offday-badge')).color")
        wk["weekend_cards"] = pg.evaluate("document.querySelectorAll('.weekend-card').length")
        wk["course_cards"] = pg.evaluate("document.querySelectorAll('.offday-course').length")
        wk["sponsored_links"] = pg.evaluate("[...document.querySelectorAll('a[rel*=sponsored]')].map(a=>a.href)")
        wk["coupang_link"] = pg.evaluate("(document.querySelector('a[href^=\"https://link.coupang.com/a/\"]')||{}).href || null")
        wk["coupang_notice"] = pg.evaluate("(document.querySelector('.coupang-notice')||{}).innerText || null")
        wk["ad_tags"] = pg.evaluate("document.querySelectorAll('.ad-tag').length")
        # click first quick button → anchor scroll/navigation works
        pg.click(".offday-btn")
        pg.wait_for_timeout(400)
        wk["after_click_quick_url"] = pg.url
        report["interactions"]["weekend"] = wk
        report["shots"].append({**res, "file": None, "interaction": "weekend"})
        ctx.close()

        # 6) home: mobile hamburger-free nav overflow + offday band link + tools cards
        ctx, pg, res = audit_page(browser, base, "/", 390, 844, True, "ko-KR")
        hm = {}
        hm["offday_band_links"] = pg.evaluate("[...document.querySelectorAll('.offday-band a')].map(a=>a.getAttribute('href'))")
        hm["photo_cards"] = pg.evaluate("document.querySelectorAll('.photo-card').length")
        hm["tool_cards"] = pg.evaluate("document.querySelectorAll('.tool-card').length")
        hm["footer_weekend_link"] = pg.evaluate("!!document.querySelector('.site-footer a[href=\"/weekend/\"]')")
        hm["header_tools_link"] = pg.evaluate("!!document.querySelector('.main-nav a[href=\"/ko/tools/\"]')")
        report["interactions"]["home_mobile"] = hm
        report["shots"].append({**res, "file": None, "interaction": "home_mobile"})
        ctx.close()

        # 7) desktop widths for header/nav overflow checks (1024, 1180, 1280)
        widths = {}
        for w in (1024, 1180, 1280):
            ctx = new_ctx(browser, w, 800, False, "ko-KR")
            pg = ctx.new_page()
            pg.goto(base + "/", wait_until="networkidle", timeout=60000)
            pg.wait_for_timeout(200)
            ov = pg.evaluate(OVERFLOW_JS)
            widths[str(w)] = {"pageOverflowX": ov["pageOverflowX"], "scrollWidth": ov["scrollWidth"], "clientWidth": ov["clientWidth"], "overflowEls": ov["overflowEls"]}
            ctx.close()
        report["interactions"]["desktop_widths"] = widths
        browser.close()
    server.shutdown()

    # ---------------- aggregate failures ----------------
    for s in report["shots"]:
        label = s.get("file") or ("interaction:" + s.get("interaction", ""))
        if s["console_errors"]:
            report["failures"].append(f"{label}: console errors {s['console_errors'][:2]}")
        if s["failed_requests"]:
            report["failures"].append(f"{label}: failed requests {s['failed_requests'][:2]}")
        if s["images"]["broken"]:
            report["failures"].append(f"{label}: broken images {s['images']['broken'][:5]}")
        if s["overflow"]["pageOverflowX"]:
            report["failures"].append(f"{label}: page overflow x {s['overflow']}")

    (OUT / "qa_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== INTERACTIONS ===")
    print(json.dumps(report["interactions"], ensure_ascii=False, indent=1)[:6000])
    print("\n=== FAILURES ===")
    for f in report["failures"]:
        print(" -", f)
    print(f"failures={len(report['failures'])}  saved={OUT/'qa_report.json'}")
    return 0 if not report["failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

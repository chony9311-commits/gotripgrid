#!/usr/bin/env python3
"""TripGrid QA verifier.

Checks the generated `dist/` folder like a release gate:

  1. HTML page count (total / sitemap pages)
  2. Broken internal links (paths + #anchors) -> must be 0
  3. JSON-LD parse errors -> must be 0; required schema types per page kind
  4. Missing <title> / <meta description> / canonical -> must be 0
  5. sitemap.xml URL count == HTML pages excluding 404.html
  6. robots.txt / llms.txt / 404.html / _headers / _redirects / assets present
  7. Every affiliate button: rel="sponsored nofollow noopener", target=_blank,
     https://click.linkprice.com/click.php with account A100709656 and an approved
     merchant code, plus a visible '광고/제휴 링크' label nearby
  8. No aggregateRating / Review structured data, no blocking JavaScript, no inline
     handlers — the only script allowed is the optional deferred progressive-enhancement
     file /assets/motion.js (pages stay fully readable with JS off)

Exit code 0 when every check passes, 1 otherwise. Writes verify_report.txt.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
SITE = json.loads((ROOT / "config" / "site.json").read_text("utf-8"))
AFF = json.loads((ROOT / "config" / "affiliates.json").read_text("utf-8"))
SITE_URL = SITE["site_url"].rstrip("/")
ACCOUNT_ID = AFF["network"]["account_id"]
ENABLED = {k: v for k, v in AFF["partners"].items() if v.get("enabled")}
AD_NOTICE = "광고/제휴 링크"
REQUIRED_BOTS = ["OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "ClaudeBot", "Googlebot", "Bingbot"]
ALLOWED_SCRIPTS = ("/assets/motion.js", "/assets/tools.js")
MOTION_SCRIPT = "/assets/motion.js"
TOOLS_SCRIPT = "/assets/tools.js"
COUPANG = AFF["partners"].get("coupang_travel", {})
COUPANG_PHRASE = COUPANG.get("disclosure_ko") or AFF.get("disclosure_phrase_ko", "")
COUPANG_SHORT_URLS = set((COUPANG.get("short_urls") or {}).values())
COUPANG_REQUIRED_PAGES = ["/ko/korea/", "/stays/", "/price-radar/", "/calendar/", "/weekend/",
                          "/ko/tools/", "/ko/tools/atlas/", "/ko/tools/calculators/", "/ko/tools/packing/"]


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.meta: dict[str, str] = {}
        self.canonical: str | None = None
        self.html_lang: str | None = None
        self.links: list[tuple[str, str, str]] = []  # href, rel, target
        self.ids: set[str] = set()
        self.h1 = 0
        self.details = 0
        self.ld_blocks: list[str] = []
        self.script_src = 0
        self.motion_script = 0
        self.tools_script = 0
        self.inline_handlers = 0
        self.anchors_with_position: list[tuple[int, str, str, str]] = []
        self._in_title = False
        self._in_ld = False
        self._buf: list[str] = []
        self._pos = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "html":
            self.html_lang = a.get("lang")
        if tag == "title":
            self._in_title = True
        if tag == "meta":
            name = a.get("name") or a.get("property")
            if name:
                self.meta[name] = a.get("content", "")
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")
        if tag == "a":
            href = a.get("href", "")
            rel = a.get("rel", "")
            target = a.get("target", "")
            self.links.append((href, rel, target))
            self.anchors_with_position.append((self.getpos()[0], href, rel, target))
        if tag == "h1":
            self.h1 += 1
        if tag == "details":
            self.details += 1
        if tag == "script":
            if a.get("type") == "application/ld+json":
                self._in_ld = True
                self._buf = []
            src = a.get("src") or ""
            if src in ALLOWED_SCRIPTS and "defer" in a:
                if src == MOTION_SCRIPT:
                    self.motion_script += 1
                else:
                    self.tools_script += 1
            elif src:
                self.script_src += 1
        for k in a:
            if k.startswith("on"):
                self.inline_handlers += 1

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "script" and self._in_ld:
            self.ld_blocks.append("".join(self._buf))
            self._in_ld = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_ld:
            self._buf.append(data)


def url_to_file(url_path: str) -> Path:
    rel = url_path.strip("/")
    if not rel:
        return DIST / "index.html"
    return DIST / rel / "index.html"


def file_to_url(path: Path) -> str:
    rel = path.relative_to(DIST).as_posix()
    if rel == "index.html":
        return "/"
    if rel.endswith("/index.html"):
        return "/" + rel[: -len("index.html")]
    return "/" + rel


def resolve_internal(href: str) -> tuple[Path | None, str | None]:
    """Return (file, fragment) or (None, None) for external/mailto links."""
    if href.startswith(("http://", "https://", "mailto:", "tel:", "javascript:")):
        return None, None
    if href.startswith("#"):
        return None, href[1:]
    if not href.startswith("/"):
        return None, None
    parsed = urlparse(href)
    path = parsed.path
    if path.endswith("/"):
        f = DIST / path.strip("/") / "index.html"
    else:
        cand = DIST / path.lstrip("/")
        if cand.is_dir():
            f = cand / "index.html"
        elif cand.exists() and cand.is_file():
            f = cand
        else:
            f = DIST / path.strip("/") / "index.html"
    return f, parsed.fragment


def main() -> int:
    failures: list[str] = []
    warnings: list[str] = []
    lines: list[str] = []

    def out(s=""):
        lines.append(s)

    html_files = sorted(DIST.rglob("*.html"))
    page_files = [p for p in html_files if p.name != "404.html" or p.parent != DIST]
    # 404 is dist/404.html only
    page_files = [p for p in html_files if p != DIST / "404.html"]
    not_found = [p for p in html_files if p == DIST / "404.html"]

    out("=" * 78)
    out("TripGrid verify.py — QA report")
    out(f"site_url = {SITE_URL}  ·  dist = {DIST}")
    out("=" * 78)

    # ------------------------------------------------------------------ parse
    parsed: dict[Path, PageParser] = {}
    for f in html_files:
        pp = PageParser()
        pp.feed(f.read_text("utf-8"))
        parsed[f] = pp

    out(f"[1] HTML files: total {len(html_files)} · sitemap pages {len(page_files)} · 404.html {len(not_found)}")
    if len(not_found) != 1:
        failures.append("404.html missing at dist root")
    if not (60 <= len(page_files) <= 95):
        failures.append(f"page count {len(page_files)} outside the v2 brief's 60–95 range")

    # by city / area
    by_city = Counter()
    by_area: dict[tuple[str, int], int] = defaultdict(int)
    for f in page_files:
        u = file_to_url(f)
        m = re.match(r"^/(en|ko)/(seoul|tokyo)/", u)
        if m:
            by_city[m.group(2)] += 1
            pp = parsed[f]
            # area number from area nav current chip is awkward — use URL map instead (see below)
    # derive area from file_to_url via building page titles is not needed; count via <body class="... area-xxx">
    body_area_re = re.compile(r'<body class="[^"]*area-([a-z]+)')
    area_key_to_label = {"overview": "01 Overview", "stay": "02 Stay", "hotels": "03 Hotels", "transit": "04 Transit",
                         "tours": "05 Tours", "esim": "06 eSIM/Money", "itinerary": "07 Itineraries", "pretrip": "08 Pre-trip"}
    for f in page_files:
        txt = f.read_text("utf-8")
        m = body_area_re.search(txt)
        u = file_to_url(f)
        if m and ("/en/seoul/" in u or "/ko/tokyo/" in u):
            city = "seoul" if "/en/seoul/" in u else "tokyo"
            by_area[(city, area_key_to_label[m.group(1)])] += 1
    out("    Seoul (EN): %d pages · Tokyo (KO): %d pages · root + policies: %d" % (
        by_city["seoul"], by_city["tokyo"], len(page_files) - by_city["seoul"] - by_city["tokyo"]))
    for city in ("seoul", "tokyo"):
        parts = [f"{k} {by_area[(city, k)]}" for k in area_key_to_label.values() if by_area[(city, k)]]
        out(f"      {city:5s}: " + " | ".join(parts))

    # ------------------------------------------------------- per page checks
    missing_title, missing_desc, missing_canon, bad_canon = [], [], [], []
    ld_errors: list[tuple[str, str]] = []
    ld_type_missing: list[str] = []
    lang_issues: list[str] = []
    h1_issues: list[str] = []
    js_issues: list[str] = []
    motion_missing: list[str] = []
    forbidden_schema: list[str] = []
    external_insecure: list[str] = []

    # build expected url -> canonical
    urls = {f: file_to_url(f) for f in html_files}

    for f in html_files:
        pp = parsed[f]
        u = urls[f]
        label = u
        if not pp.title.strip():
            missing_title.append(label)
        if not pp.meta.get("description", "").strip():
            missing_desc.append(label)
        if not pp.canonical:
            missing_canon.append(label)
        else:
            want = SITE_URL + u if u != "/404.html" else SITE_URL + "/404.html"
            if pp.canonical != want:
                bad_canon.append(f"{label} -> {pp.canonical} (want {want})")
        # language — /ko/* plus Korean root-level v2 pages are Korean; everything else is English
        KO_PREFIXES = ("/ko/", "/price-radar/", "/calendar/", "/weekend/", "/stays/")
        want_lang = "ko" if (u == "/" or u.startswith(KO_PREFIXES)) else "en"
        if pp.html_lang != want_lang:
            lang_issues.append(f"{label}: lang={pp.html_lang} want {want_lang}")
        if pp.h1 != 1 and u != "/404.html":
            h1_issues.append(f"{label}: h1 count {pp.h1}")
        if pp.script_src or pp.inline_handlers:
            js_issues.append(f"{label}: script_src={pp.script_src} inline_handlers={pp.inline_handlers}")
        if pp.motion_script != 1:
            motion_missing.append(f"{label}: motion.js tags={pp.motion_script}")
        if pp.tools_script > 1:
            motion_missing.append(f"{label}: tools.js tags={pp.tools_script} (max 1)")
        # JSON-LD
        types: set[str] = set()
        for block in pp.ld_blocks:
            try:
                data = json.loads(block.replace("<\\/", "</"))
            except Exception as e:  # noqa: BLE001
                ld_errors.append((label, str(e)[:120]))
                continue
            for node in data.get("@graph", [data]):
                t = node.get("@type")
                if isinstance(t, list):
                    types.update(t)
                elif t:
                    types.add(t)
            low = block.lower()
            if "aggregaterating" in low or '"review"' in low:
                forbidden_schema.append(label)
        if u != "/404.html":
            if not pp.ld_blocks:
                ld_type_missing.append(f"{label}: no JSON-LD")
            if u != "/" and "BreadcrumbList" not in types:
                ld_type_missing.append(f"{label}: BreadcrumbList missing")
            raw_txt_for_kind = f.read_text("utf-8")
            mk = re.search(r'<body class="[^"]*kind-([a-z_]+)', raw_txt_for_kind)
            body_kind = mk.group(1) if mk else ""
            V2_KINDS = ("korea_hub", "korea_guide", "stay_index", "stay", "tool", "lang_hub", "tool_hub")
            if (("/en/seoul/" in u or "/ko/tokyo/" in u) or body_kind in V2_KINDS) and "Article" not in types:
                ld_type_missing.append(f"{label}: Article missing")
            if 'application/rss+xml' not in raw_txt_for_kind:
                ld_type_missing.append(f"{label}: rss alternate link missing in <head>")
            if pp.details and "FAQPage" not in types:
                ld_type_missing.append(f"{label}: FAQPage missing (details present)")
            if "FAQPage" in types and not pp.details:
                ld_type_missing.append(f"{label}: FAQPage present but no <details>")
            if u == "/" and "WebSite" not in types:
                ld_type_missing.append(f"{label}: WebSite missing")
        # external link scheme
        for href, rel, _ in pp.links:
            if href.startswith("http://"):
                external_insecure.append(f"{label}: {href}")

    out(f"[2] <title> missing {len(missing_title)} · description missing {len(missing_desc)} · canonical missing {len(missing_canon)} · canonical mismatch {len(bad_canon)}")
    out(f"[3] JSON-LD parse errors {len(ld_errors)} · schema type gaps {len(ld_type_missing)} · aggregateRating/Review {len(forbidden_schema)}")
    out(f"[4] lang issues {len(lang_issues)} · h1 issues {len(h1_issues)} · JS usage {len(js_issues)} · http outbound {len(external_insecure)}")
    out(f"    motion.js (defer, optional) present on {len(html_files) - len(motion_missing)}/{len(html_files)} pages · missing {len(motion_missing)}")
    for name, arr in (("title", missing_title), ("description", missing_desc), ("canonical", missing_canon),
                      ("canonical mismatch", bad_canon), ("ld error", ld_errors), ("schema gap", ld_type_missing),
                      ("forbidden schema", forbidden_schema), ("lang", lang_issues), ("h1", h1_issues),
                      ("js", js_issues), ("motion", motion_missing), ("insecure outbound", external_insecure)):
        for x in arr[:12]:
            out(f"      - {name}: {x}")
        if len(arr) > 12:
            out(f"      - ... +{len(arr) - 12} more")
    failures += [f"{x} (title)" for x in missing_title] + [f"{x} (description)" for x in missing_desc]
    failures += [f"{x} (canonical)" for x in missing_canon + bad_canon] + [f"{x} (jsonld)" for x in ld_errors]
    failures += [f"{x} (schema)" for x in ld_type_missing] + [f"{x} (forbidden schema)" for x in forbidden_schema]
    failures += [f"{x} (lang)" for x in lang_issues] + [f"{x} (h1)" for x in h1_issues] + [f"{x} (js)" for x in js_issues]
    failures += [f"{x} (motion.js)" for x in motion_missing]

    # --------------------------------------------------------- internal links
    broken_links: list[str] = []
    internal_count = 0
    anchor_checks = 0
    href_re = re.compile(r'href="([^"]+)"')
    id_sets = {f: parsed[f].ids for f in html_files}
    for f in html_files:
        pp = parsed[f]
        for href, rel, target in pp.links:
            if href.startswith(("#", "http://", "https://", "mailto:", "tel:", "javascript:")) or not href:
                if href.startswith("#"):
                    frag = href[1:]
                    anchor_checks += 1
                    if frag and frag not in pp.ids:
                        broken_links.append(f"{urls[f]} -> #{frag} (same-page anchor missing)")
                continue
            internal_count += 1
            target_file, frag = resolve_internal(href)
            if target_file is None or not target_file.exists():
                broken_links.append(f"{urls[f]} -> {href} (file missing)")
                continue
            if frag:
                anchor_checks += 1
                if target_file in id_sets and frag not in id_sets[target_file]:
                    broken_links.append(f"{urls[f]} -> {href} (anchor #{frag} missing)")
    out(f"[5] Internal links checked {internal_count} · anchors checked {anchor_checks} · broken {len(broken_links)}")
    for b in broken_links[:15]:
        out(f"      - {b}")
    failures += [f"broken link: {b}" for b in broken_links]

    # ----------------------------------------------------------------- sitemap
    sm_path = DIST / "sitemap.xml"
    sm_text = sm_path.read_text("utf-8") if sm_path.exists() else ""
    locs = re.findall(r"<loc>(.*?)</loc>", sm_text)
    lastmods = re.findall(r"<lastmod>(.*?)</lastmod>", sm_text)
    out(f"[6] sitemap.xml: {len(locs)} URLs · <lastmod> {len(lastmods)} · pages(excl 404) {len(page_files)}")
    if len(locs) != len(page_files):
        failures.append(f"sitemap count {len(locs)} != html pages {len(page_files)}")
    if len(lastmods) != len(locs):
        failures.append("sitemap lastmod count mismatch")
    loc_set = set(locs)
    for f in page_files:
        want = SITE_URL + urls[f]
        if want not in loc_set:
            failures.append(f"sitemap missing {want}")
    for loc in locs:
        if not loc.startswith(SITE_URL + "/"):
            failures.append(f"sitemap loc on wrong host: {loc}")

    # ----------------------------------------------------------- infra files
    required = ["robots.txt", "llms.txt", "sitemap.xml", "404.html", "_headers", "_redirects",
                "assets/styles.css", "assets/motion.css", "assets/motion.js",
                "assets/favicon.svg", "assets/og-cover.png"]
    missing_files = [r for r in required if not (DIST / r).exists()]
    out(f"[7] Required infra files missing: {len(missing_files)} {missing_files if missing_files else ''}")
    failures += [f"missing file: {m}" for m in missing_files]

    robots = (DIST / "robots.txt").read_text("utf-8") if (DIST / "robots.txt").exists() else ""
    bots_missing = [b for b in REQUIRED_BOTS if f"User-agent: {b}" not in robots]
    if bots_missing:
        failures.append(f"robots.txt missing bots: {bots_missing}")
    if f"Sitemap: {SITE_URL}/sitemap.xml" not in robots:
        failures.append("robots.txt missing Sitemap line")
    llms = (DIST / "llms.txt").read_text("utf-8") if (DIST / "llms.txt").exists() else ""
    for must in ["/en/seoul/", "/ko/tokyo/", "/ko/korea/", "/price-radar/", "/calendar/", "/weekend/", "/stays/", "/rss.xml", "llms.txt", "sitemap.xml", "FAQPage"]:
        if must not in llms:
            failures.append(f"llms.txt missing '{must}'")
    out(f"    robots.txt: bots missing {bots_missing or 'none'} · sitemap line {'ok' if 'Sitemap:' in robots else 'MISSING'}")
    out(f"    llms.txt: {len(llms.splitlines())} lines · hubs referenced {'ok' if ('/en/seoul/' in llms and '/ko/tokyo/' in llms) else 'MISSING'}")
    headers = (DIST / "_headers").read_text("utf-8") if (DIST / "_headers").exists() else ""
    for must in ["X-Content-Type-Options: nosniff", "X-Frame-Options: DENY", "Content-Security-Policy", "Cache-Control", "/rss.xml"]:
        if must not in headers:
            failures.append(f"_headers missing '{must}'")
    redirects = (DIST / "_redirects").read_text("utf-8") if (DIST / "_redirects").exists() else ""
    out(f"    _headers: {len(headers.splitlines())} lines · _redirects: {len(redirects.splitlines())} lines")
    root_pp = parsed[DIST / "index.html"]
    for key in ("google-site-verification", "naver-site-verification", "msvalidate.01"):
        if not root_pp.meta.get(key):
            failures.append(f"root missing verification meta: {key}")

    # ------------------------------------------------------------ affiliates
    sponsored_total = 0
    merchant_counts: Counter = Counter()
    bad_rel, bad_target, bad_domain, bad_account, unknown_merchant, missing_notice = [], [], [], [], [], []
    bad_coupang_link, missing_coupang_notice = [], []
    partner_hosts = {v["host"] for v in AFF["partners"].values()}
    synthetic = 0
    for f in html_files:
        raw = f.read_text("utf-8")
        pp = parsed[f]
        # line offsets → build line index for position → nearby text
        line_starts = [0]
        for i, ch in enumerate(raw):
            if ch == "\n":
                line_starts.append(i + 1)
        for lineno, href, rel, target in pp.anchors_with_position:
            if "sponsored" not in rel:
                # any direct link to a partner host that is NOT marked sponsored is suspicious
                host = urlparse(href).netloc
                if host in partner_hosts and "click.linkprice" not in href:
                    synthetic += 1
                continue
            sponsored_total += 1
            if rel.strip() != "sponsored nofollow noopener":
                bad_rel.append(f"{urls[f]}: {rel!r}")
            if target != "_blank":
                bad_target.append(f"{urls[f]}: target={target!r}")
            pu = urlparse(href)
            start = line_starts[max(0, lineno - 12)]
            end_line = min(len(line_starts) - 1, lineno + 12)
            end = line_starts[end_line] if lineno + 12 <= len(line_starts) - 1 else len(raw)
            window = raw[max(0, start - 1500):end + 1500]
            # --- Coupang Travel (Coupang Partners short links, lptag AF9948729) ---
            if pu.netloc == "link.coupang.com":
                if pu.scheme != "https" or not pu.path.startswith("/a/") or href not in COUPANG_SHORT_URLS:
                    bad_coupang_link.append(f"{urls[f]}: {href[:90]}")
                merchant_counts["coupang_travel"] += 1
                if COUPANG_PHRASE not in window:
                    missing_coupang_notice.append(f"{urls[f]} line {lineno}: {href[:80]}")
                if AD_NOTICE not in window:
                    missing_notice.append(f"{urls[f]} line {lineno}: {href[:80]}")
                continue
            if pu.scheme != "https" or pu.netloc != "click.linkprice.com" or pu.path != "/click.php":
                bad_domain.append(f"{urls[f]}: {href[:90]}")
                continue
            qs = parse_qs(pu.query)
            if qs.get("a", [""])[0] != ACCOUNT_ID:
                bad_account.append(f"{urls[f]}: a={qs.get('a')}")
            m = qs.get("m", [""])[0]
            if m not in ENABLED:
                unknown_merchant.append(f"{urls[f]}: m={m!r}")
            else:
                merchant_counts[m] += 1
            if not qs.get("tu", [""])[0].startswith("https://"):
                bad_domain.append(f"{urls[f]}: bad tu")
            # visible notice near the anchor: look at ±1500 chars around the anchor's line offset
            if AD_NOTICE not in window:
                missing_notice.append(f"{urls[f]} line {lineno}: {href[:80]}")

    out(f"[8] Affiliate anchors (rel=sponsored): {sponsored_total} · merchants used: {dict(merchant_counts)}")
    out(f"    rel bad {len(bad_rel)} · target bad {len(bad_target)} · domain/tu bad {len(bad_domain)} · account bad {len(bad_account)} · unknown merchant {len(unknown_merchant)} · missing '광고/제휴 링크' notice {len(missing_notice)}")
    out(f"    Coupang Travel: short-link bad {len(bad_coupang_link)} · missing Coupang notice {len(missing_coupang_notice)} · links {merchant_counts.get('coupang_travel', 0)}")
    for name, arr in (("rel", bad_rel), ("target", bad_target), ("domain", bad_domain), ("account", bad_account),
                      ("merchant", unknown_merchant), ("notice", missing_notice),
                      ("coupang link", bad_coupang_link), ("coupang notice", missing_coupang_notice)):
        for x in arr[:10]:
            out(f"      - {name}: {x}")
    failures += [f"affiliate rel: {x}" for x in bad_rel] + [f"affiliate target: {x}" for x in bad_target]
    failures += [f"affiliate domain: {x}" for x in bad_domain] + [f"affiliate account: {x}" for x in bad_account]
    failures += [f"affiliate merchant: {x}" for x in unknown_merchant] + [f"affiliate notice: {x}" for x in missing_notice]
    failures += [f"coupang link: {x}" for x in bad_coupang_link] + [f"coupang notice: {x}" for x in missing_coupang_notice]
    for m in ENABLED:
        if merchant_counts.get(m, 0) == 0:
            failures.append(f"approved merchant never used: {m}")
    if sponsored_total == 0:
        failures.append("no affiliate anchors found")
    if synthetic:
        warnings.append(f"{synthetic} non-sponsored links directly to partner hosts (check rel)")

    # ------------------------------------------------- site-wide chrome / hygiene
    no_xbox, no_crumb, no_disclosure, inline_styles = [], [], [], []
    for f in html_files:
        if f == DIST / "404.html":
            continue
        raw = f.read_text("utf-8")
        u = urls[f]
        if 'class="xbox"' not in raw and 'class="hub-areas"' not in raw:
            no_xbox.append(u)
        if u != "/" and 'class="crumbs"' not in raw:
            no_crumb.append(u)
        if 'class="disclosure-strip' not in raw:
            no_disclosure.append(u)
        if re.search(r'\sstyle="', raw):
            inline_styles.append(u)
    out(f"[9] Chrome coverage: cross-box missing {len(no_xbox)} · breadcrumb missing (non-root) {len(no_crumb)} · disclosure strip missing {len(no_disclosure)} · inline style attrs {len(inline_styles)}")
    for name, arr in (("xbox", no_xbox), ("crumb", no_crumb), ("disclosure", no_disclosure), ("inline style", inline_styles)):
        for x in arr[:10]:
            out(f"      - {name}: {x}")
    failures += [f"xbox missing: {x}" for x in no_xbox] + [f"breadcrumb missing: {x}" for x in no_crumb]
    failures += [f"disclosure strip missing: {x}" for x in no_disclosure] + [f"inline style attr: {x}" for x in inline_styles]

    # ------------------------------------------------------------ v2: rss feed
    rss_path = DIST / "rss.xml"
    rss_items = 0
    rss_problems: list[str] = []
    if not rss_path.exists():
        rss_problems.append("rss.xml missing")
    else:
        import xml.etree.ElementTree as ET
        try:
            root_el = ET.fromstring(rss_path.read_text("utf-8"))
            ch = root_el.find("channel")
            if root_el.tag != "rss" or ch is None:
                rss_problems.append("not an RSS 2.0 document")
            else:
                for tag in ("title", "link", "description", "language", "lastBuildDate"):
                    if ch.find(tag) is None or not (ch.findtext(tag) or "").strip():
                        rss_problems.append(f"channel <{tag}> missing")
                items = ch.findall("item")
                rss_items = len(items)
                want_links = {SITE_URL + urls[f] for f in page_files}
                got_links = set()
                for idx, it in enumerate(items):
                    link = (it.findtext("link") or "").strip()
                    got_links.add(link)
                    if not (it.findtext("title") or "").strip():
                        rss_problems.append(f"item {idx}: title missing")
                    if not (it.findtext("pubDate") or "").strip():
                        rss_problems.append(f"item {idx}: pubDate missing")
                    if not link.startswith(SITE_URL + "/"):
                        rss_problems.append(f"item {idx}: link on wrong host {link[:80]}")
                missing_in_rss = want_links - got_links
                if missing_in_rss:
                    rss_problems.append(f"pages missing from RSS: {len(missing_in_rss)} e.g. {sorted(missing_in_rss)[0]}")
                if rss_items != len(page_files):
                    rss_problems.append(f"RSS items {rss_items} != pages {len(page_files)}")
        except Exception as e:  # noqa: BLE001
            rss_problems.append(f"XML parse error: {e}")
    out(f"[10] rss.xml: items {rss_items} · problems {len(rss_problems)}")
    for x in rss_problems[:10]:
        out(f"      - rss: {x}")
    failures += [f"rss: {x}" for x in rss_problems]

    # ---------------------------------------------------- v2: new pages & content
    v2_must = [
        "/ko/", "/en/", "/ko/korea/", "/ko/korea/onsen/", "/ko/korea/winter-ski/", "/ko/korea/hotelcation/",
        "/ko/korea/family/", "/ko/korea/sunrise/", "/stays/", "/price-radar/", "/calendar/", "/weekend/",
        "/disclosure/", "/terms/",
        "/stays/punggi-onsen/", "/stays/yongam-onsen/", "/stays/deokgu-onsen/", "/stays/bugok-royal/",
        "/stays/suanbo-park/", "/stays/kensington-gyeongju/", "/stays/phoenix-pyeongchang/", "/stays/l7-haeundae/",
    ]
    v2_missing = [u for u in v2_must if not url_to_file(u).exists()]
    content_problems: list[str] = []
    for u in v2_missing:
        content_problems.append(f"required v2 page missing: {u}")
    if (DIST / "affiliate-disclosure" / "index.html").exists():
        content_problems.append("/affiliate-disclosure/index.html still exists (should 301 to /disclosure/)")
    _redir = (DIST / "_redirects").read_text("utf-8") if (DIST / "_redirects").exists() else ""
    if "/affiliate-disclosure/ /disclosure/ 301" not in _redir:
        content_problems.append("_redirects missing /affiliate-disclosure/ → /disclosure/ 301")
    disc_html = (DIST / "disclosure" / "index.html").read_text("utf-8") if (DIST / "disclosure" / "index.html").exists() else ""
    for must in [
        "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.",
        "AdSense", "LinkPrice", "A100709656", "AF9948729", "trip.coupang.com",
    ]:
        if must not in disc_html:
            content_problems.append(f"/disclosure/ missing '{must}'")
    ct = AFF.get("partners", {}).get("coupang_travel")
    if not ct or ct.get("enabled") is not True:
        content_problems.append("affiliates.json coupang_travel missing or not enabled:true")
    else:
        if not str(ct.get("default_short_url", "")).startswith("https://link.coupang.com/a/"):
            content_problems.append("coupang_travel default_short_url is not a link.coupang.com/a/ short link")
        if not ct.get("short_urls"):
            content_problems.append("coupang_travel short_urls empty")
        for k, v in (ct.get("short_urls") or {}).items():
            if not str(v).startswith("https://link.coupang.com/a/"):
                content_problems.append(f"coupang_travel short_urls[{k}] invalid: {v}")
        if ct.get("partner_id") != "AF9948729":
            content_problems.append("coupang_travel partner_id is not AF9948729")
        if not ct.get("disclosure_ko"):
            content_problems.append("coupang_travel disclosure_ko missing")
    if not AFF.get("disclosure_phrase_ko"):
        content_problems.append("affiliates.json disclosure_phrase_ko missing")
    home_html = (DIST / "index.html").read_text("utf-8")
    korea_html = (DIST / "ko" / "korea" / "index.html").read_text("utf-8") if (DIST / "ko" / "korea" / "index.html").exists() else ""
    for label, h in (("/", home_html), ("/ko/korea/", korea_html)):
        if 'class="matrix-table"' not in h:
            content_problems.append(f"{label} missing 10-second comparison matrix")
        if 'class="radar-card' not in h:
            content_problems.append(f"{label} missing price radar highlight")
    radar_html = (DIST / "price-radar" / "index.html").read_text("utf-8") if (DIST / "price-radar" / "index.html").exists() else ""
    for must in ["2026-12-27", "2027-01-06", "2027-01-09", "가격 확인 전", "radar-rank", "조회 기준"]:
        if must not in radar_html:
            content_problems.append(f"/price-radar/ missing '{must}'")
    cal_html = (DIST / "calendar" / "index.html").read_text("utf-8") if (DIST / "calendar" / "index.html").exists() else ""
    for must in ["2027년 월력요항", "설 연휴", "D-", "발표 전"]:
        if must not in cal_html:
            content_problems.append(f"/calendar/ missing '{must}'")
    wk_html = (DIST / "weekend" / "index.html").read_text("utf-8") if (DIST / "weekend" / "index.html").exists() else ""
    for must in ["이번 주말", "다음 주말", "weekend-card"]:
        if must not in wk_html:
            content_problems.append(f"/weekend/ missing '{must}'")
    # placeholder prices must not exist on the radar page: numbers must be accompanied by a source or a status
    # (simple guard: no '0원' fake zeros beyond the saving text)
    shot_dir = ROOT / "previews"
    for shot in ("v2_home_desktop.png", "v2_home_mobile.png", "v2_calendar.png", "v2_radar.png"):
        sp = shot_dir / shot
        if not sp.exists() or sp.stat().st_size < 10_000:
            content_problems.append(f"screenshot missing: previews/{shot}")
    out(f"[11] v2 content checks: required pages missing {len(v2_missing)} · problems {len(content_problems)}")
    for x in content_problems[:15]:
        out(f"      - v2: {x}")
    failures += [f"v2: {x}" for x in content_problems]

    # ------------------------------------------------------------ v3 checks
    v3: list[str] = []
    v3_pages = ["/ko/tools/", "/ko/tools/atlas/", "/ko/tools/calculators/", "/ko/tools/packing/"]
    for u in v3_pages:
        if not url_to_file(u).exists():
            v3.append(f"required v3 page missing: {u}")
    if not (DIST / "assets" / "tools.js").exists():
        v3.append("dist/assets/tools.js missing")
    src_json_path = DIST / "assets" / "images" / "sources.json"
    img_meta: dict[str, dict] = {}
    if not src_json_path.exists():
        v3.append("assets/images/sources.json missing")
    else:
        im = json.loads(src_json_path.read_text("utf-8"))
        recs = im.get("images", [])
        if len(recs) < 20:
            v3.append(f"sources.json has only {len(recs)} images (expected >= 20)")
        for r in recs:
            fp = DIST / "assets" / "images" / r["file"]
            if not fp.exists():
                v3.append(f"image missing in dist: {r['file']}")
            elif fp.stat().st_size < 5000:
                v3.append(f"image too small: {r['file']}")
            if not r.get("source_page") or not r.get("license") or not r.get("author"):
                v3.append(f"sources.json incomplete: {r.get('id')}")
            img_meta[r["file"]] = r
    img_re = re.compile(r"<img\b[^>]*>")
    img_total = lazy_count = eager_count = 0
    missing_alt, missing_img, missing_loading, non_self_img = [], [], [], []
    for f in html_files:
        raw = f.read_text("utf-8")
        for tag in img_re.findall(raw):
            img_total += 1
            src = re.search(r'src="([^"]+)"', tag)
            alt = re.search(r'\balt="([^"]*)"', tag)
            loading = re.search(r'loading="(lazy|eager)"', tag)
            if not alt:
                missing_alt.append(f"{urls[f]}: {tag[:90]}")
            if not loading:
                missing_loading.append(f"{urls[f]}: {tag[:90]}")
            elif loading.group(1) == "lazy":
                lazy_count += 1
            else:
                eager_count += 1
            if src and src.group(1).startswith("/"):
                if not (DIST / src.group(1).lstrip("/")).exists():
                    missing_img.append(f"{urls[f]}: {src.group(1)}")
            elif src:
                non_self_img.append(f"{urls[f]}: {src.group(1)[:80]}")
            else:
                missing_img.append(f"{urls[f]}: no src")
    for x in (missing_alt[:5] + missing_img[:5] + missing_loading[:5] + non_self_img[:5]):
        v3.append(x)
    v3 += [f"img alt missing: {x}" for x in missing_alt[:5]]
    v3 += [f"img src missing: {x}" for x in missing_img[:5]]
    v3 += [f"img loading attr missing: {x}" for x in missing_loading[:5]]
    v3 += [f"img not self-hosted: {x}" for x in non_self_img[:5]]
    if img_total == 0:
        v3.append("no <img> tags in site (photos not embedded)")
    if 'class="home-hero-bg"' not in home_html or 'class="home-hero-bg" loading="eager"' not in home_html and 'hero-home.webp' not in home_html:
        if 'home-hero-bg' not in home_html:
            v3.append("home hero photo missing")
    if not re.search(r'<img class="home-hero-bg"[^>]*loading="eager"', home_html):
        v3.append("home hero photo is not loading=eager")
    # v3 hero photos on hubs
    for u in ("/en/seoul/", "/ko/tokyo/", "/ko/korea/"):
        h = url_to_file(u).read_text("utf-8") if url_to_file(u).exists() else ""
        if 'class="hero-photo' not in h:
            v3.append(f"{u} missing hero photo")
    # OFF DAY. weekend hub
    for must in ["OFF DAY.", "주말어때", "offday-hub", "offday-quick", "offday-badge",
                 "link.coupang.com/a/", COUPANG_PHRASE]:
        if must not in wk_html:
            v3.append(f"/weekend/ missing '{must[:44]}'")
    if wk_html.count('class="offday-btn"') < 5:
        v3.append("/weekend/ offday quick buttons < 5")
    # calculators
    calc_html = url_to_file("/ko/tools/calculators/").read_text("utf-8") if url_to_file("/ko/tools/calculators/").exists() else ""
    for cid in ("calc-power", "calc-liquid", "calc-passport", "calc-budget"):
        if f'data-calc="{cid}"' not in calc_html:
            v3.append(f"calculators page missing widget {cid}")
        if f'data-copy="{cid}"' not in calc_html:
            v3.append(f"calculators page missing copy button for {cid}")
    # atlas
    atlas_html = url_to_file("/ko/tools/atlas/").read_text("utf-8") if url_to_file("/ko/tools/atlas/").exists() else ""
    if atlas_html.count("data-atlas-card") < 16:
        v3.append(f"atlas cards {atlas_html.count('data-atlas-card')} < 16")
    for q in ("한국 2구 그대로 꽂힘?", "수돗물 마셔도 됨?", "사전 전자입국", 'data-atlas-search'):
        if q not in atlas_html:
            v3.append(f"atlas page missing '{q}'")
    # packing
    pack_html = url_to_file("/ko/tools/packing/").read_text("utf-8") if url_to_file("/ko/tools/packing/").exists() else ""
    if pack_html.count("data-packing-theme=") != 4:
        v3.append(f"packing themes {pack_html.count('data-packing-theme=')} != 4")
    for m in ("미완료만 보기", "data-pack-bar", "data-pack-hide-done", "data-pack-reset", "localStorage"):
        if m not in pack_html:
            v3.append(f"packing page missing '{m}'")
    # Coupang Travel buttons + notice on required pages
    for u in COUPANG_REQUIRED_PAGES:
        fp = url_to_file(u)
        if not fp.exists():
            continue
        h = fp.read_text("utf-8")
        if "link.coupang.com/a/" not in h:
            v3.append(f"{u} missing Coupang Travel button")
        if COUPANG_PHRASE not in h:
            v3.append(f"{u} missing Coupang Partners notice")
        if "trip.coupang.com" not in h and "coupang" not in h.lower():
            v3.append(f"{u} missing Coupang mention")
    # no 'coming soon' remnants
    soon = []
    for f in page_files:
        txt = f.read_text("utf-8")
        for bad in ("준비 중", "현재 비활성", "매주 월요일 갱신 전", "coming soon"):
            if bad in txt:
                soon.append(f"{urls[f]}: '{bad}'")
    for x in soon[:8]:
        v3.append(f"coming-soon remnant: {x}")
    # v3 screenshots (captured by qa_v3.py into work/tripgrid_v3_previews/)
    shot_dir3 = ROOT.parent / "tripgrid_v3_previews"
    v3_shots = ("home_desktop.png", "home_mobile.png", "korea_mobile.png", "atlas_desktop.png",
                "calculators_desktop.png", "calculators_mobile.png", "packing_mobile.png", "weekend_mobile.png")
    for shot in v3_shots:
        sp = shot_dir3 / shot
        if not sp.exists() or sp.stat().st_size < 10_000:
            v3.append(f"v3 screenshot missing: tripgrid_v3_previews/{shot}")
    out(f"[12] v3 checks: pages {len(v3_pages)} · photos {len(img_meta)} files / {img_total} <img> tags (lazy {lazy_count} · eager {eager_count}) · problems {len(v3)}")
    for x in v3[:20]:
        out(f"      - v3: {x}")
    failures += [f"v3: {x}" for x in v3]

    # --------------------------------------------------------- summary table
    out("")
    out("Summary")
    out("-" * 78)
    out(f"  HTML pages (excl. 404) ....... {len(page_files)}")
    out(f"  Broken internal links ........ {len(broken_links)}")
    out(f"  JSON-LD parse errors ......... {len(ld_errors)}")
    out(f"  Missing title/desc/canonical . {len(missing_title)} / {len(missing_desc)} / {len(missing_canon)}")
    out(f"  sitemap URLs ................. {len(locs)} (pages {len(page_files)})")
    out(f"  Affiliate buttons ............ {sponsored_total} across {len(merchant_counts)} merchants (incl. coupon: coupang_travel {merchant_counts.get('coupang_travel', 0)})")
    out(f"  Real photos (WebP + sources) .. {len(img_meta)} files · {img_total} <img> tags")
    out(f"  RSS items .................... {rss_items} (pages {len(page_files)})")
    out(f"  FAILURES ..................... {len(failures)}")
    if warnings:
        out(f"  WARNINGS ..................... {len(warnings)}")
        for w in warnings:
            out(f"      - {w}")
    out("  RESULT: " + ("PASS ✅" if not failures else "FAIL ❌"))
    out("=" * 78)

    report = "\n".join(lines) + "\n"
    (ROOT / "verify_report.txt").write_text(report, encoding="utf-8")
    print(report)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""TripGrid static site generator (Python standard library only).

Usage:
    python3 build.py            # reads config/, data/, assets/ -> writes dist/ + site_architecture.md

Architecture
------------
* config/site.json        single SITE_URL + brand + verification placeholders
* config/affiliates.json  partner ids (placeholders only) + URL templates
* data/*.json             one file per city area (8 per city) + root.json + policies.json
* assets/                 stylesheet, favicon, og image
* dist/                   Cloudflare Pages-ready static output (pure HTML + CSS, no JS)
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

ROOT = Path(__file__).resolve().parent
CFG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
ASSETS_DIR = ROOT / "assets"
DIST = ROOT / "dist"
SITE = json.loads((CFG_DIR / "site.json").read_text("utf-8"))
AFF = json.loads((CFG_DIR / "affiliates.json").read_text("utf-8"))
SITE_URL = SITE["site_url"].rstrip("/")
SITE_NAME = SITE["site_name"]
LAST_UPDATED = SITE["last_updated"]

PARTNER_STYLE = {
    "agoda": "cobalt",
    "trip": "cobalt",
    "klook": "amber",
    "viator": "teal",
    "getyourguide": "teal",
    "airalo": "teal",
    "myrealtrip": "amber",
}

# --------------------------------------------------------------------------
# Small text helpers
# --------------------------------------------------------------------------

def esc(s) -> str:
    return html.escape(str(s), quote=False)


def attr(s) -> str:
    return html.escape(str(s), quote=True)


LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
ITAL_RE = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")


def _link_repl(m: re.Match) -> str:
    label, href = m.group(1), m.group(2)
    if href.startswith("/"):
        return f'<a href="{href}">{label}</a>'
    return f'<a href="{href}" target="_blank" rel="noopener">{label}</a>'


def inline(s) -> str:
    """Escape then apply tiny inline markdown: **bold**, *italic*, [label](url), `code`."""
    if s is None:
        return ""
    s = esc(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = LINK_RE.sub(_link_repl, s)
    s = BOLD_RE.sub(r"<strong>\1</strong>", s)
    s = ITAL_RE.sub(r"<em>\1</em>", s)
    return s


def plain(s) -> str:
    """Strip inline markdown for JSON-LD strings."""
    if s is None:
        return ""
    s = str(s)
    s = LINK_RE.sub(lambda m: m.group(1), s)
    s = s.replace("**", "").replace("`", "")
    s = ITAL_RE.sub(r"\1", s)
    return s.strip()


def slug_id(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# --------------------------------------------------------------------------
# Affiliates
# --------------------------------------------------------------------------

def resolve_aff(partner: str, query: str) -> str:
    """Build the outbound affiliate URL for a partner.

    * enabled + network=linkprice -> click.linkprice.com deep link (account A100709656)
    * enabled + network=direct   -> direct template with real IDs
    * enabled=false              -> hard error so placeholder partners never render buttons
    """
    p = AFF["partners"].get(partner)
    if not p:
        raise SystemExit(f"[build] unknown partner: {partner}")
    if not p.get("enabled", False):
        raise SystemExit(f"[build] partner '{partner}' is disabled (placeholder) — use an enabled LinkPrice partner")
    if p.get("network") == "linkprice":
        net = AFF["network"]
        target = p["target"].format(query=quote(str(query), safe=""))
        params = {"m": p["merchant_code"], "a": net["account_id"], **net["defaults"], "tu": target}
        return f'{net["click_url"]}?{urlencode(params)}'
    tmpl = p["templates"]["search"]
    ids = dict(p.get("ids", {}))
    url = tmpl.format(query=quote(str(query), safe="-"), **ids)
    if "{" in url or "}" in url:
        raise SystemExit(f"[build] unresolved template for {partner}: {url}")
    return url


# --------------------------------------------------------------------------
# Data loading
# --------------------------------------------------------------------------

AREA_FILES = sorted(
    p for p in DATA_DIR.glob("*.json")
    if p.name not in ("root.json", "policies.json")
)


def load_data():
    pages: list[dict] = []
    cities: dict[str, dict] = {}
    areas_by_city: dict[str, list[dict]] = {}

    for f in AREA_FILES:
        raw = json.loads(f.read_text("utf-8"))
        city = raw["city"]
        lang = raw["lang"]
        area = {
            "area": raw["area"],
            "key": raw["key"],
            "label": raw["label"],
            "label_short": raw["label_short"],
            "crumb": raw.get("crumb", raw["label"]),
            "desc": raw["desc"],
            "index_url": raw["index_url"],
            "file": f.name,
            "pages": [],
        }
        city_info = cities.setdefault(city, {
            "city": city,
            "lang": lang,
            "name": raw["city_name"],
            "local": raw.get("city_local", raw["city_name"]),
            "label": raw["city_label"],
            "hub_url": None,
            "areas": [],
        })
        if raw["area"] == 1:
            city_info["hub_url"] = raw["index_url"]
        for pg in raw["pages"]:
            page = dict(pg)
            page.update({
                "lang": lang,
                "city": city,
                "city_name": raw["city_name"],
                "area": raw["area"],
                "area_key": raw["key"],
                "area_label": raw["crumb"],
                "area_label_long": raw["label"],
                "area_index_url": raw["index_url"],
                "updated": page.get("updated", LAST_UPDATED),
                "kind": page.get("kind", "guide"),
            })
            pages.append(page)
            area["pages"].append(page)
        areas_by_city.setdefault(city, []).append(area)

    for c in areas_by_city.values():
        c.sort(key=lambda a: a["area"])

    for city, info in cities.items():
        info["areas"] = areas_by_city[city]
        info["all_pages"] = [p for a in info["areas"] for p in a["pages"]]

    root = json.loads((DATA_DIR / "root.json").read_text("utf-8"))
    policies = json.loads((DATA_DIR / "policies.json").read_text("utf-8"))
    return pages, cities, areas_by_city, root, policies


def area_dict(cities: dict, city: str, key: str) -> dict:
    for a in cities[city]["areas"]:
        if a["key"] == key:
            return a
    raise KeyError(f"{city}:{key}")


# --------------------------------------------------------------------------
# Language strings
# --------------------------------------------------------------------------

L = {
    "en": {
        "home": "Home",
        "updated": "Updated",
        "read": "min read",
        "independent": "Independent editorial",
        "area_word": "Area",
        "ad_tag": "Ad disclosure",
        "ad_text": (
            "Some links on this page are affiliate links. If you book through them we may earn a commission "
            "at no extra cost to you. We never display live prices as facts and never invent ratings. "
            '<a href="/affiliate-disclosure/">How we make money</a>'
        ),
        "how_we_make": "How we make money",
        "toc": "On this page",
        "faq_link": "FAQ",
        "more_in": "More in",
        "back_hub": "Seoul guide home",
        "keep": "Keep planning",
        "next": "Next step",
        "quick_default": "Quick answer",
        "faq_title": "Frequently asked questions",
        "faq_intro": "Short, direct answers — also marked up as FAQ structured data for search engines and AI assistants.",
        "book_it": "Book it",
        "ad_tag": "Ad · 광고/제휴 링크",
        "aff_note": "Affiliate link — we may earn a commission at no extra cost to you. Price shown on the partner site.",
        "foot_updated": "Last updated",
        "foot_editorial": "Edited by the TripGrid editorial team. Prices and transport fares are checked against official sources and marked as estimates when they change often — always confirm on the official site before you pay.",
        "at_a_glance": "at a glance",
        "stay_connected": "Where next",
        "skip": "Skip to content",
        "menu_about": "About",
        "header_cta": "Open the Seoul guide",
        "topbar": "Independent travel comparison · No fake ratings · Affiliate links disclosed",
        "related_crumb_fallback": "Guide",
        "footer_tagline": "Honest, human-edited travel comparisons for Seoul (English) and Tokyo (Korean). Built as one root domain — no subdomains, no fake ratings, no invented live prices.",
        "footer_seoul": "Seoul · English",
        "footer_tokyo": "Tokyo · 한국어",
        "footer_site": "Site & policies",
        "footer_note": "Prices, fares and opening hours change. Every number on TripGrid is labelled as a checked fact or a typical estimate — confirm before you book. Some outbound links are affiliate links and may earn us a commission at no extra cost to you.",
        "back_top": "Back to top",
        "in_this_guide": "In this guide",
        "landing_area": "This section",
    },
    "ko": {
        "home": "홈",
        "updated": "업데이트",
        "read": "분 읽기",
        "independent": "독립 편집",
        "area_word": "영역",
        "ad_tag": "제휴 안내",
        "ad_text": (
            "이 페이지의 일부 링크는 제휴 링크입니다. 이를 통해 예약하시면 추가 비용 없이 저희가 수수료를 받을 수 있습니다. "
            "실시간 가격을 사실처럼 표시하지 않으며, 가짜 별점도 만들지 않습니다. "
            '<a href="/affiliate-disclosure/">수익 구조 보기</a>'
        ),
        "how_we_make": "수익 구조 보기",
        "toc": "이 페이지 목차",
        "faq_link": "자주 묻는 질문",
        "more_in": "같은 영역 더 보기",
        "back_hub": "도쿄 가이드 홈",
        "keep": "다음 단계",
        "next": "이어서 준비하기",
        "quick_default": "한 줄 결론",
        "faq_title": "자주 묻는 질문",
        "faq_intro": "짧고 분명한 답변 — 검색엔진과 AI가 인용하기 쉽도록 FAQ 구조화 데이터도 함께 넣었습니다.",
        "book_it": "예약하기",
        "ad_tag": "광고/제휴 링크",
        "aff_note": "제휴 링크 — 추가 비용 없이 저희가 수수료를 받을 수 있습니다. 가격은 제휴사 사이트에서 확인됩니다.",
        "foot_updated": "마지막 업데이트",
        "foot_editorial": "TripGrid 편집팀이 검수했습니다. 요금과 교통 운임은 공식 출처로 확인하되, 자주 바뀌는 값은 추정치로 명확히 표시합니다. 결제 전 공식 사이트에서 다시 확인하세요.",
        "at_a_glance": "한눈에",
        "stay_connected": "다음에 볼 것",
        "skip": "본문으로 바로가기",
        "menu_about": "소개",
        "header_cta": "도쿄 가이드 열기",
        "topbar": "독립 여행 비교 미디어 · 가짜 별점 없음 · 제휴 링크 고지",
        "related_crumb_fallback": "가이드",
        "footer_tagline": "서울(영문)과 도쿄(국문)를 위한 정직한 여행 비교 미디어. 단일 루트 도메인 하나로 운영하며, 가짜 별점과 지어낸 실시간 가격은 없습니다.",
        "footer_seoul": "Seoul · English",
        "footer_tokyo": "Tokyo · 한국어",
        "footer_site": "사이트·정책",
        "footer_note": "요금·운임·운영시간은 바뀝니다. TripGrid의 모든 숫자는 확인한 사실이거나 '일반적인 추정치'로 표시합니다. 예약 전에 꼭 다시 확인하세요. 일부 외부 링크는 제휴 링크이며, 추가 비용 없이 저희가 수수료를 받을 수 있습니다.",
        "back_top": "맨 위로",
        "in_this_guide": "이 가이드에서",
        "landing_area": "이 영역",
    },
}

DATE_FMT = {"en": "%b %d, %Y", "ko": "%Y년 %m월 %d일"}


def fmt_date(iso: str, lang: str) -> str:
    try:
        dt = datetime.strptime(iso, "%Y-%m-%d")
    except Exception:
        return iso
    if lang == "ko":
        return f"{dt.year}년 {dt.month}월 {dt.day}일"
    return dt.strftime("%b %-d, %Y") if hasattr(dt, "strftime") else iso


def fmt_date_en(iso: str) -> str:
    dt = datetime.strptime(iso, "%Y-%m-%d")
    return f"{dt.strftime('%B')} {dt.day}, {dt.year}"


# --------------------------------------------------------------------------
# Icons & shared chrome
# --------------------------------------------------------------------------

LOGO_SVG = (
    '<svg class="brand-mark" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" aria-hidden="true">'
    '<rect width="64" height="64" rx="14" fill="#0b1f3a"/>'
    '<g stroke="#ffffff" stroke-opacity=".22" stroke-width="1.5"><path d="M14 32h36M32 14v36"/></g>'
    '<rect x="15" y="15" width="15" height="15" rx="4" fill="#3b82f6"/>'
    '<rect x="34" y="15" width="15" height="15" rx="4" fill="#ffffff" fill-opacity=".14"/>'
    '<rect x="15" y="34" width="15" height="15" rx="4" fill="#ffffff" fill-opacity=".14"/>'
    '<rect x="34" y="34" width="15" height="15" rx="4" fill="#2dd4bf"/>'
    "</svg>"
)


def topbar_html(lang: str, current_city: str | None) -> str:
    t = L[lang]
    en_cur = " is-current" if lang == "en" else ""
    ko_cur = " is-current" if lang == "ko" else ""
    return (
        '<div class="topbar"><div class="wrap topbar-in">'
        f'<span class="topbar-note">{esc(t["topbar"])}</span>'
        '<nav class="topbar-links" aria-label="Utility">'
        f'<a href="/affiliate-disclosure/">{esc(t["how_we_make"])}</a>'
        '<span class="sep" aria-hidden="true">·</span>'
        f'<a href="/en/seoul/" class="{en_cur.strip()}" hreflang="en">EN</a>'
        f'<a href="/ko/tokyo/" class="{ko_cur.strip()}" hreflang="ko">한국어</a>'
        "</nav></div></div>"
    )


def header_html(city: dict | None, kind: str) -> str:
    lang = city["lang"] if city else "en"
    t = L[lang]
    seoul_cur = ' is-current' if city and city["city"] == "seoul" else ""
    tokyo_cur = ' is-current' if city and city["city"] == "tokyo" else ""
    about_cur = ' is-current' if kind == "policy" else ""
    cta_url = city["hub_url"] if city and city["hub_url"] else "/#hubs"
    cta_label = t["header_cta"] if city and city["city"] == "seoul" else (
        "도쿄 가이드 열기" if city and city["city"] == "tokyo" else ("Explore the hubs" if lang == "en" else "허브 보기")
    )
    if city and city["city"] == "tokyo":
        cta_label = "도쿄 가이드 열기"
    return (
        '<header class="site-header"><div class="wrap header-in">'
        f'<a class="brand" href="/">{LOGO_SVG}<span class="brand-word">{esc(SITE_NAME)}</span></a>'
        '<nav class="main-nav" aria-label="Main">'
        f'<a href="/en/seoul/" class="{seoul_cur.strip()}">Seoul <span class="nav-sub">EN</span></a>'
        f'<a href="/ko/tokyo/" class="{tokyo_cur.strip()}">Tokyo <span class="nav-sub">한국어</span></a>'
        f'<a href="/about/" class="{about_cur.strip()}">{esc(t["menu_about"])}</a>'
        "</nav>"
        f'<a class="header-cta" href="{cta_url}">{esc(cta_label)} <span aria-hidden="true">→</span></a>'
        "</div></header>"
    )


def area_nav_html(city: dict, current_area: int) -> str:
    lang = city["lang"]
    chips = []
    for a in city["areas"]:
        cur = " is-current" if a["area"] == current_area else ""
        chips.append(
            f'<a class="area-chip{cur}" href="{a["index_url"]}">'
            f'<span class="chip-num">{a["area"]:02d}</span>{esc(a["label_short"])}</a>'
        )
    label = "Seoul guide areas" if city["city"] == "seoul" else "도쿄 가이드 영역"
    return f'<nav class="area-nav" aria-label="{label}"><div class="wrap area-nav-in">{"".join(chips)}</div></nav>'


def crumbs_html(crumbs: list, lang: str) -> str:
    if not crumbs:
        return ""
    items = []
    for i, (label, url) in enumerate(crumbs):
        if url and i < len(crumbs) - 1:
            items.append(f'<li><a href="{url}">{esc(label)}</a></li>')
        else:
            items.append(f'<li><span aria-current="page">{esc(label)}</span></li>')
    return f'<nav class="crumbs" aria-label="Breadcrumb"><div class="wrap"><ol>{"".join(items)}</ol></div></nav>'


def build_crumbs(page: dict, cities: dict) -> list:
    t = L[page["lang"]]
    if page["kind"] in ("root", "404"):
        return []
    if page["kind"] == "policy":
        return [(t["home"], "/"), (page["nav_label"], None)]
    info = cities[page["city"]]
    hub_label = info["name"] if page["lang"] == "en" else info["local"]
    if page["kind"] == "hub":
        return [(t["home"], "/"), (hub_label, None)]
    crumbs = [(t["home"], "/"), (hub_label, info["hub_url"])]
    if page["url"] == page["area_index_url"]:
        crumbs.append((page["area_label"], None))
    else:
        crumbs.append((page["area_label"], page["area_index_url"]))
        crumbs.append((page["nav_label"], None))
    return crumbs


def footer_html(cities: dict, lang: str) -> str:
    t = L[lang]
    seoul = cities["seoul"]
    tokyo = cities["tokyo"]

    def col(info, cls=""):
        links = "".join(
            f'<li><a href="{a["index_url"]}">{esc(a["label_short"] if info["lang"] == "en" else a["label_short"])}</a></li>'
            for a in info["areas"]
        )
        return (
            f'<div class="footer-col {cls}"><h4>{esc(t["footer_seoul"] if info["city"] == "seoul" else t["footer_tokyo"])}</h4>'
            f"<ul>{links}</ul></div>"
        )

    site_links = (
        f'<li><a href="/about/">{esc("About" if lang == "en" else "소개")}</a></li>'
        f'<li><a href="/affiliate-disclosure/">{esc("Affiliate disclosure" if lang == "en" else "제휴·광고 안내")}</a></li>'
        f'<li><a href="/privacy/">{esc("Privacy" if lang == "en" else "개인정보 처리방침")}</a></li>'
        f'<li><a href="/llms.txt">llms.txt</a></li>'
        f'<li><a href="/sitemap.xml">sitemap.xml</a></li>'
        f'<li><a href="/robots.txt">robots.txt</a></li>'
    )
    return (
        '<footer class="site-footer">'
        '<div class="wrap footer-grid">'
        f'<div class="footer-brand"><a class="brand" href="/">{LOGO_SVG}<span class="brand-word">{esc(SITE_NAME)}</span></a>'
        f'<p>{esc(t["footer_tagline"])}</p><p class="footer-mini"><a href="/llms.txt">llms.txt</a> · <a href="/sitemap.xml">sitemap.xml</a></p></div>'
        f"{col(seoul)}"
        f"{col(tokyo)}"
        f'<div class="footer-col footer-col--site"><h4>{esc(t["footer_site"])}</h4><ul>{site_links}</ul></div>'
        "</div>"
        '<div class="wrap footer-bottom">'
        f'<p>{esc(t["footer_note"])}</p>'
        f'<p>© 2026 {esc(SITE_NAME)} · <a href="#top">{esc(t["back_top"])}</a></p>'
        "</div></footer>"
    )


# --------------------------------------------------------------------------
# Affiliate buttons & blocks
# --------------------------------------------------------------------------

def aff_btn(partner: str, query: str, label: str, sub: str | None = None, note: str | None = None,
            lang: str | None = None, with_tag: bool = True) -> str:
    p = AFF["partners"][partner]
    url = resolve_aff(partner, query)
    lang = lang or L_ACTIVE.get("lang", "en")
    style = PARTNER_STYLE.get(partner, "cobalt")
    cls = "btn-aff" + (f" btn-aff--{style}" if style != "cobalt" else "")
    cat = p.get("category_ko") if (lang == "ko" and p.get("category_ko")) else p["category"]
    kicker = sub if sub else f'{p["name"]} · {cat}'
    tag = f'<span class="ad-tag">{esc(L[lang]["ad_tag"])}</span>' if with_tag else ""
    out = (
        f'<div class="aff-solo">{tag}<div class="aff-btn-wrap">'
        f'<a class="{cls}" href="{attr(url)}" target="_blank" rel="sponsored nofollow noopener">'
        f'<span class="btn-aff-body"><span class="btn-aff-kicker">{esc(kicker)}</span>'
        f'<span class="btn-aff-label">{esc(label)}</span></span>'
        f'<span class="btn-aff-go" aria-hidden="true">↗</span></a></div>'
    )
    if note is not None:
        if note:
            out += f'<span class="aff-note">{inline(note)}</span>'
    else:
        out += f'<span class="aff-note">{esc(L[lang]["aff_note"])}</span>'
    out += "</div>"
    return out


L_ACTIVE = {"aff_note": ""}  # set per page render (language)


def render_blocks(blocks: list[dict], page: dict, cities: dict) -> tuple[str, list[dict]]:
    """Return (html, toc entries). Dictated by block "t" field."""
    lang = page["lang"]
    t = L[lang]
    out = []
    toc = []

    for idx, b in enumerate(blocks):
        kind = b.get("t", "p")
        if kind == "p":
            out.append(f"<p>{inline(b['x'])}</p>")
        elif kind == "h2":
            bid = b.get("id") or f"sec-{idx}"
            toc.append({"id": bid, "text": plain(b["x"])})
            out.append(f'<h2 id="{bid}">{inline(b["x"])}</h2>')
        elif kind == "h3":
            bid = f' id="{b["id"]}"' if b.get("id") else ""
            out.append(f"<h3{bid}>{inline(b['x'])}</h3>")
        elif kind == "ul":
            items = "".join(f"<li>{inline(i)}</li>" for i in b["items"])
            out.append(f"<ul>{items}</ul>")
        elif kind == "ol":
            items = "".join(f"<li>{inline(i)}</li>" for i in b["items"])
            out.append(f"<ol>{items}</ol>")
        elif kind == "qa":
            title = b.get("title") or t["quick_default"]
            out.append(
                f'<div class="quick-answer"><span class="qa-kicker">{esc(title)}</span>'
                f'<p>{inline(b["x"])}</p></div>'
            )
        elif kind == "callout":
            tone = b.get("tone", "tip")
            title = f'<span class="callout-title">{inline(b["title"])}</span>' if b.get("title") else ""
            out.append(f'<div class="callout callout--{tone}">{title}<p>{inline(b["x"])}</p></div>')
        elif kind == "table":
            head = "".join(f"<th>{inline(h)}</th>" for h in b["head"])
            rows = "".join(
                "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>" for row in b["rows"]
            )
            cap = f'<p class="table-caption">{inline(b["caption"])}</p>' if b.get("caption") else ""
            note = f'<p class="table-note">{inline(b["note"])}</p>' if b.get("note") else ""
            out.append(
                f'<div class="table-wrap">{cap}<div class="table-scroll"><table>'
                f"<thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>{note}</div>"
            )
        elif kind == "cards":
            cols = b.get("cols", 3)
            items = []
            for it in b["items"]:
                url = it.get("url")
                tag = "a" if url else "div"
                href = f' href="{url}"' if url else ""
                eyebrow = f'<span class="card-eyebrow">{inline(it["eyebrow"])}</span>' if it.get("eyebrow") else ""
                meta = f'<span class="card-meta">{inline(it["meta"])}</span>' if it.get("meta") else ""
                cta = f'<span class="card-cta">{inline(it.get("cta", "Read guide"))} <span aria-hidden="true">→</span></span>' if url else ""
                items.append(
                    f'<{tag} class="card"{href}>{eyebrow}<h3 class="card-title">{inline(it["title"])}</h3>'
                    f'<p class="card-text">{inline(it["x"])}</p>{meta}{cta}</{tag}>'
                )
            out.append(f'<div class="cards cards--{cols}">{"".join(items)}</div>')
        elif kind == "aff":
            out.append(aff_btn(b["partner"], b["query"], b["label"], b.get("sub"), b.get("note"), lang=lang))
        elif kind == "affbox":
            btns = "".join(
                aff_btn(it["partner"], it["query"], it["label"], it.get("sub"), note="", lang=lang, with_tag=False)
                for it in b["items"]
            )
            head = (
                f'<div class="affbox-head"><div class="affbox-kicker"><span class="eyebrow">{esc(b.get("eyebrow", t["book_it"]))}</span>'
                f'<span class="ad-tag">{esc(t["ad_tag"])}</span></div>'
                f'<h3 class="affbox-title">{inline(b["title"])}</h3>'
                + (f'<p class="affbox-text">{inline(b["x"])}</p>' if b.get("x") else "")
                + "</div>"
            )
            note = b.get("note", t["aff_note"])
            out.append(f'<div class="affbox">{head}<div class="aff-grid">{btns}</div><span class="aff-note">광고/제휴 링크 · {esc(note)}</span></div>')
        elif kind == "steps":
            lis = "".join(
                f'<li><span class="step-num">{i + 1:02d}</span><div><h3>{inline(it["title"])}</h3>'
                f'<p>{inline(it["x"])}</p></div></li>'
                for i, it in enumerate(b["items"])
            )
            out.append(f'<ol class="steps">{lis}</ol>')
        elif kind == "checklist":
            items = "".join(f"<li>{inline(i)}</li>" for i in b["items"])
            out.append(f'<ul class="checklist">{items}</ul>')
        elif kind == "factgrid":
            items = "".join(
                f'<div class="fact"><dt>{inline(it["k"])}</dt><dd>{inline(it["v"])}</dd></div>' for it in b["items"]
            )
            out.append(f'<dl class="factgrid">{items}</dl>')
        elif kind == "xbox":
            items = "".join(
                f'<a class="xbox-item" href="{it["url"]}"><span class="xbox-k">{inline(it.get("k", ""))}</span>'
                f'<span class="xbox-t">{inline(it["t"])}</span>'
                + (f'<span class="xbox-note">{inline(it["note"])}</span>' if it.get("note") else "")
                + '<span class="xbox-arrow">→</span></a>'
                for it in b["items"]
            )
            out.append(
                f'<section class="xbox" aria-label="{attr(b.get("title", t["keep"]))}">'
                f'<div class="xbox-head"><div><span class="eyebrow">{esc(b.get("kicker", t["next"]))}</span>'
                f'<h2 class="xbox-title">{inline(b["title"])}</h2></div>'
                + (f'<p class="xbox-sub">{inline(b["sub"])}</p>' if b.get("sub") else "")
                + f'</div><div class="xbox-grid">{items}</div></section>'
            )
        elif kind == "areatiles":
            out.append(area_tiles_html(cities[page["city"]], page))
        else:
            raise SystemExit(f"[build] unknown block type {kind} in {page['url']}")
    return "\n".join(out), toc


def area_tiles_html(city: dict, page: dict) -> str:
    lang = city["lang"]
    tiles = []
    for a in city["areas"]:
        n = a["pages"][0]["kind"]
        cls = "area-tile" + (" area-tile--teal" if a["area"] in (5, 6, 8) else "")
        count = len(a["pages"])
        meta_txt = f"{count} page" if count == 1 else f"{count} guides"
        if lang == "ko":
            meta_txt = f"{count}개 페이지" if count == 1 else f"{count}개 가이드"
        tiles.append(
            f'<a class="{cls}" href="{a["index_url"]}">'
            f'<span class="area-tile-num">AREA {a["area"]:02d}</span>'
            f'<h3>{esc(a["label"])}</h3><p>{esc(a["desc"])}</p>'
            f'<span class="area-tile-meta"><span>{esc(meta_txt)}</span><span class="arrow" aria-hidden="true">→</span></span></a>'
        )
    return f'<section class="hub-areas" aria-label="Guide areas"><div class="area-tiles">{"".join(tiles)}</div></section>'


# --------------------------------------------------------------------------
# Cross-sell ("Keep planning") auto box
# --------------------------------------------------------------------------

CROSS_TARGETS = {
    "seoul": {
        1: [], 2: ["esim", "transit", "tours"], 3: ["esim", "transit", "tours"],
        4: ["stay", "itinerary", "esim"], 5: ["stay", "esim", "transit"],
        6: ["stay", "transit", "tours"], 7: ["stay", "transit", "tours"], 8: ["esim", "transit", "hub"],
    },
    "tokyo": {
        1: [], 2: ["esim", "transit", "tours"], 3: ["esim", "transit", "tours"],
        4: ["stay", "itinerary", "esim"], 5: ["stay", "esim", "transit"],
        6: ["stay", "transit", "tours"], 7: ["stay", "transit", "tours"], 8: ["esim", "transit", "hub"],
    },
}

CROSS_COPY = {
    ("en", "esim"): ("eSIM & WiFi", "Stay connected from the moment you land", "Compare eSIM and pocket WiFi before you fly."),
    ("en", "transit"): ("Airport & Transit", "Get from Incheon to your hotel", "AREX, limousine bus, T-money and the Climate Card."),
    ("en", "tours"): ("Tours & Day Trips", "Book the experiences worth your time", "DMZ, palaces, Nami Island and Busan day trips."),
    ("en", "stay"): ("Where to Stay", "Pick the right neighbourhood first", "Myeongdong, Hongdae, Gangnam and Insadong compared."),
    ("en", "hotels"): ("Hotel Guides", "Compare hotels by budget", "Budget, mid-range, luxury and family stays."),
    ("en", "itinerary"): ("Itineraries", "Steal a ready-made 3–5 day plan", "Day-by-day plans that link straight to bookings."),
    ("en", "hub"): ("Seoul guide", "Back to the Seoul overview", "Best time to visit, quick facts and all eight areas."),
    ("ko", "esim"): ("eSIM·환전", "도착하자마자 인터넷·결제 준비", "eSIM·포켓와이파이와 엔화·면세 총정리."),
    ("ko", "transit"): ("공항·교통", "나리타·하네다에서 시내까지", "N'EX, 스카이라이너, 스이카·지하철 패스 비교."),
    ("ko", "tours"): ("투어·당일치기", "예약할 가치가 있는 것만", "하코네, 가마쿠라, 디즈니, teamLab·시부야 스카이."),
    ("ko", "stay"): ("숙소 지역", "어느 동네에 잡아야 할까", "신주쿠, 시부야, 긴자, 우에노 비교."),
    ("ko", "hotels"): ("호텔 비교", "예산별 호텔 비교", "가성비·중급·럭셔리·패밀리 숙소."),
    ("ko", "itinerary"): ("3·4·5일 일정", "그대로 따라 하는 일정표", "예약 링크까지 바로 이어지는 일자별 동선."),
    ("ko", "hub"): ("도쿄 가이드", "도쿄 개요로 돌아가기", "최적 시기, 한눈에 보기, 8개 영역 전체."),
}


def policy_cross_box(cities: dict, lang: str) -> str:
    """Cross-navigation box for policy pages (so every indexable page carries one)."""
    items = [
        {"k": "Seoul · EN", "t": "Seoul travel guide", "note": "Best time, stays, hotels, transit, tours, eSIM, itineraries.", "url": cities["seoul"]["hub_url"]},
        {"k": "Tokyo · 한국어", "t": "도쿄 여행 가이드", "note": "최적 시기, 숙소, 호텔, 공항 교통, 투어, eSIM·면세, 일정.", "url": cities["tokyo"]["hub_url"]},
        {"k": "Disclosure", "t": "Affiliate disclosure", "note": "How links work and how we make money.", "url": "/affiliate-disclosure/"},
    ]
    html_items = "".join(
        f'<a class="xbox-item" href="{it["url"]}"><span class="xbox-k">{esc(it["k"])}</span>'
        f'<span class="xbox-t">{esc(it["t"])}</span><span class="xbox-note">{esc(it["note"])}</span>'
        f'<span class="xbox-arrow" aria-hidden="true">→</span></a>'
        for it in items
    )
    title = "Explore the guides" if lang == "en" else "가이드 둘러보기"
    return (
        f'<section class="xbox" aria-label="{title}"><div class="xbox-head"><div><span class="eyebrow">Keep exploring</span>'
        f'<h2 class="xbox-title">{title}</h2></div></div><div class="xbox-grid">{html_items}</div></section>'
    )


def auto_cross_box(page: dict, cities: dict) -> str:
    if page["kind"] not in ("area_index", "guide"):
        return ""
    city = cities[page["city"]]
    targets = CROSS_TARGETS[page["city"]].get(page["area"], [])
    if not targets:
        return ""
    items = []
    for key in targets:
        if key == "hub":
            url = city["hub_url"]
        else:
            url = area_dict(cities, page["city"], key)["index_url"]
        k, ttl, note = CROSS_COPY[(page["lang"], key)]
        items.append({"k": k, "t": ttl, "note": note, "url": url})
    title = "Keep planning" if page["lang"] == "en" else "다음 단계로 이어가기"
    kicker = "Next step" if page["lang"] == "en" else "이어서 준비하기"
    sub = (
        "Complete the trip in the right order — stay, transport, connectivity, experiences."
        if page["lang"] == "en"
        else "숙소 → 교통 → 통신 → 체험 순서로 예약을 채우면 빠지는 게 없습니다."
    )
    html_items = "".join(
        f'<a class="xbox-item" href="{it["url"]}"><span class="xbox-k">{esc(it["k"])}</span>'
        f'<span class="xbox-t">{esc(it["t"])}</span><span class="xbox-note">{esc(it["note"])}</span>'
        f'<span class="xbox-arrow" aria-hidden="true">→</span></a>'
        for it in items
    )
    return (
        f'<section class="xbox" aria-label="{title}">'
        f'<div class="xbox-head"><div><span class="eyebrow">{kicker}</span><h2 class="xbox-title">{title}</h2></div>'
        f'<p class="xbox-sub">{sub}</p></div><div class="xbox-grid">{html_items}</div></section>'
    )


# --------------------------------------------------------------------------
# Hero, FAQ, sidebar
# --------------------------------------------------------------------------

def hero_html(page: dict) -> str:
    lang = page["lang"]
    t = L[lang]
    meta = []
    meta.append(f'<span class="pill pill--plain">{esc(page["eyebrow"].split("·")[0].strip())}</span>')
    upd = fmt_date_en(page["updated"]) if lang == "en" else fmt_date(page["updated"], "ko")
    meta.append(f'<span>{esc(t["updated"])} {esc(upd)}</span>')
    if page.get("reading_min"):
        meta.append(f'<span>{page["reading_min"]} {esc(t["read"])}</span>')
    meta.append(f'<span>{esc(t["independent"])}</span>')
    meta_html = '<span class="dot" aria-hidden="true"></span>'.join(meta)

    card = ""
    if page.get("hero_facts"):
        label = page.get("hero_facts_title") or (f'{page["city_name"]} {t["at_a_glance"]}' if lang == "en" else f'{page["city_name"]} {t["at_a_glance"]}')
        facts = "".join(
            f'<div class="fact"><dt>{inline(f["k"])}</dt><dd>{inline(f["v"])}'
            + (f'<small>{inline(f["s"])}</small>' if f.get("s") else "")
            + "</dd></div>"
            for f in page["hero_facts"]
        )
        card = f'<aside class="hero-card" aria-label="{attr(label)}"><p class="hero-card-title">{esc(label)}</p><dl class="hero-facts">{facts}</dl></aside>'

    grid_cls = "hero-grid" if card else ""
    return (
        f'<header class="hero {grid_cls}"><div class="hero-main">'
        f'<p class="eyebrow">{esc(page["eyebrow"])}</p>'
        f'<h1 class="hero-title">{inline(page["h1"])}</h1>'
        f'<p class="hero-lede">{inline(page["lede"])}</p>'
        f'<div class="hero-meta">{meta_html}</div>'
        f"</div>{card}</header>"
    )


def faq_html(page: dict) -> str:
    lang = page["lang"]
    t = L[lang]
    if not page.get("faq"):
        return ""
    items = []
    for qa in page["faq"]:
        items.append(
            f"<details><summary>{inline(qa['q'])}</summary><div class=\"faq-a\"><p>{inline(qa['a'])}</p></div></details>"
        )
    return (
        f'<section class="faq" id="faq"><h2>{esc(t["faq_title"])}</h2>'
        f'<p class="side-note faq-intro">{esc(t["faq_intro"])}</p>'
        f'{"".join(items)}</section>'
    )


def sidebar_html(page: dict, cities: dict, toc: list[dict]) -> str:
    lang = page["lang"]
    t = L[lang]
    cards = []
    if toc:
        links = []
        for i, entry in enumerate(toc):
            cls = " is-primary" if i == 0 else ""
            links.append(f'<li><a class="{cls.strip()}" href="#{entry["id"]}">{esc(entry["text"])}</a></li>')
        if page.get("faq"):
            links.append(f'<li><a href="#faq">{esc(t["faq_link"])}</a></li>')
        cards.append(
            f'<nav class="side-card toc" aria-label="{attr(t["toc"])}"><p class="side-title">{esc(t["toc"])}</p>'
            f'<ol>{"".join(links)}</ol></nav>'
        )

    if page.get("city") and page["kind"] != "hub":
        city = cities[page["city"]]
        area = next(a for a in city["areas"] if a["area"] == page["area"])
        if len(area["pages"]) > 1:
            more = []
            for p in area["pages"]:
                cls = ' class="is-current"' if p["url"] == page["url"] else ""
                more.append(f'<li><a{cls} href="{p["url"]}">{esc(p["nav_label"])}</a></li>')
            cards.append(
                f'<nav class="side-card" aria-label="{attr(t["more_in"])} {attr(area["label"])}">'
                f'<p class="side-title">{esc(t["more_in"])} · {esc(area["label_short"])}</p>'
                f'<ul class="side-list">{"".join(more)}</ul></nav>'
            )
        if page["url"] != city["hub_url"]:
            hub_name = "Seoul" if city["city"] == "seoul" else "도쿄"
            cards.append(
                f'<div class="side-card"><p class="side-title">{esc(hub_name)}</p>'
                f'<p class="side-note"><a href="{city["hub_url"]}">{esc(t["back_hub"])} →</a></p></div>'
            )

    cards.append(
        f'<div class="side-card side-card--navy"><p class="side-title">{esc(t["how_we_make"])}</p>'
        f'<p class="side-note">{esc(t["ad_text"] if False else ("We may earn a commission from links on this page — at no extra cost to you. It never changes what we recommend." if lang == "en" else "이 페이지 링크로 예약하시면 추가 비용 없이 저희가 수수료를 받을 수 있습니다. 추천 내용은 바뀌지 않습니다."))} '
        f'<a href="/affiliate-disclosure/">{"Read the full disclosure" if lang == "en" else "전체 안내 보기"}</a></p></div>'
    )
    return f'<aside class="sidebar">{"".join(cards)}</aside>'


# --------------------------------------------------------------------------
# JSON-LD
# --------------------------------------------------------------------------

def count_words(obj) -> int:
    if isinstance(obj, str):
        return len(re.findall(r"\w+", obj))
    if isinstance(obj, dict):
        return sum(count_words(v) for v in obj.values())
    if isinstance(obj, list):
        return sum(count_words(v) for v in obj)
    return 0


def jsonld_for(page: dict, cities: dict, toc: list[dict]) -> dict:
    org_id = f"{SITE_URL}/#organization"
    website_id = f"{SITE_URL}/#website"
    graph = [
        {
            "@type": "Organization",
            "@id": org_id,
            "name": SITE_NAME,
            "url": SITE_URL + "/",
            "logo": {"@type": "ImageObject", "url": SITE_URL + "/assets/favicon.svg"},
        },
        {
            "@type": "WebSite",
            "@id": website_id,
            "url": SITE_URL + "/",
            "name": SITE_NAME,
            "inLanguage": ["en", "ko"],
            "publisher": {"@id": org_id},
        },
    ]
    canonical = SITE_URL + page["url"]
    crumbs = page.get("crumbs") or []
    if crumbs:
        items = []
        for i, (label, url) in enumerate(crumbs):
            item_url = SITE_URL + url if url else canonical
            items.append({"@type": "ListItem", "position": i + 1, "name": label, "item": item_url})
        graph.append({"@type": "BreadcrumbList", "@id": canonical + "#breadcrumb", "itemListElement": items})

    if page["kind"] in ("hub", "area_index", "guide"):
        area = f'{page["area_label_long"]} — {page["city_name"]}'
        article = {
            "@type": "Article",
            "@id": canonical + "#article",
            "headline": plain(page["h1"]),
            "description": plain(page["description"]),
            "inLanguage": page["lang"],
            "datePublished": page["updated"],
            "dateModified": page["updated"],
            "articleSection": area,
            "wordCount": count_words(page.get("sections", [])) + count_words(page.get("faq", [])),
            "author": {"@type": "Organization", "name": SITE["organization_name"], "url": SITE_URL + "/about/"},
            "publisher": {"@id": org_id},
            "mainEntityOfPage": {"@type": "WebPage", "@id": canonical},
            "isPartOf": {"@id": website_id},
            "about": {"@type": "Place", "name": page["city_name"]},
        }
        graph.append(article)
        if page["kind"] == "hub":
            city = cities[page["city"]]
            graph.append({
                "@type": "ItemList",
                "@id": canonical + "#areas",
                "name": f'{page["city_name"]} guide areas',
                "itemListElement": [
                    {"@type": "ListItem", "position": i + 1, "name": a["label"], "url": SITE_URL + a["index_url"]}
                    for i, a in enumerate(city["areas"])
                ],
            })
    elif page["kind"] == "policy":
        graph.append({
            "@type": "WebPage",
            "@id": canonical + "#webpage",
            "url": canonical,
            "name": plain(page["h1"]),
            "description": plain(page["description"]),
            "inLanguage": page["lang"],
            "isPartOf": {"@id": website_id},
            "dateModified": page["updated"],
        })
    elif page["kind"] == "root":
        graph.append({
            "@type": "WebPage",
            "@id": canonical + "#webpage",
            "url": canonical,
            "name": plain(page["h1"]),
            "description": plain(page["description"]),
            "inLanguage": ["en", "ko"],
            "isPartOf": {"@id": website_id},
            "dateModified": page["updated"],
        })

    if page.get("faq"):
        graph.append({
            "@type": "FAQPage",
            "@id": canonical + "#faq",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": plain(qa["q"]),
                    "acceptedAnswer": {"@type": "Answer", "text": plain(qa["a"])},
                }
                for qa in page["faq"]
            ],
        })
    return {"@context": "https://schema.org", "@graph": graph}


def jsonld_script(ld: dict) -> str:
    s = json.dumps(ld, ensure_ascii=False, indent=2).replace("</", "<\\/")
    return f'<script type="application/ld+json">\n{s}\n</script>'


# --------------------------------------------------------------------------
# <head>
# --------------------------------------------------------------------------

def head_html(page: dict) -> str:
    lang = page["lang"]
    title = page["title"]
    if SITE_NAME not in title:
        title = f"{title} | {SITE_NAME}"
    canonical = SITE_URL + page["url"]
    og_type = "website" if page["kind"] in ("root",) else "article"
    og_locale = "en_US" if lang == "en" else "ko_KR"
    alt_locale = "ko_KR" if lang == "en" else "en_US"
    robots = "noindex,follow" if page["kind"] == "404" else "index,follow,max-snippet:-1,max-image-preview:large"
    v = SITE.get("verification", {})
    desc = plain(page["description"])
    ld = page.get("jsonld", {})
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{attr(desc)}">
<link rel="canonical" href="{attr(canonical)}">
<meta name="robots" content="{robots}">
<meta name="theme-color" content="#0b1f3a">
<meta name="google-site-verification" content="{attr(v.get('google', ''))}">
<meta name="naver-site-verification" content="{attr(v.get('naver', ''))}">
<meta name="msvalidate.01" content="{attr(v.get('bing', ''))}">
<meta property="og:site_name" content="{attr(SITE_NAME)}">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{attr(title)}">
<meta property="og:description" content="{attr(desc)}">
<meta property="og:url" content="{attr(canonical)}">
<meta property="og:locale" content="{og_locale}">
<meta property="og:locale:alternate" content="{alt_locale}">
<meta property="og:image" content="{SITE_URL}/assets/og-cover.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{attr(title)}">
<meta name="twitter:description" content="{attr(desc)}">
<meta name="twitter:image" content="{SITE_URL}/assets/og-cover.png">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/assets/styles.css">
<link rel="alternate" type="application/xml" title="Sitemap" href="/sitemap.xml">
{jsonld_script(ld)}
</head>"""


# --------------------------------------------------------------------------
# Page renderers
# --------------------------------------------------------------------------

def chrome_start(page: dict, cities: dict) -> str:
    lang = page["lang"]
    city = cities[page["city"]] if page.get("city") else None
    parts = ['<body class="lang-%s kind-%s area-%s" id="top">' % (lang, page["kind"], page.get("area_key", "site"))]
    parts.append(f'<a class="skip-link" href="#main">{esc(L[lang]["skip"])}</a>')
    parts.append(topbar_html(lang, city["city"] if city else None))
    parts.append(header_html(city, page["kind"]))
    if city and page["kind"] in ("hub", "area_index", "guide"):
        parts.append(area_nav_html(city, page["area"]))
    if page.get("crumbs"):
        parts.append(crumbs_html(page["crumbs"], lang))
    return "\n".join(parts)


def render_content_page(page: dict, cities: dict) -> str:
    lang = page["lang"]
    L_ACTIVE["aff_note"] = L[lang]["aff_note"]
    L_ACTIVE["lang"] = lang
    body, toc = render_blocks(page.get("sections", []), page, cities)
    xbox = auto_cross_box(page, cities)
    if not xbox and page["kind"] == "policy":
        xbox = policy_cross_box(cities, page["lang"])
    faq = faq_html(page)
    foot = (
        f'<footer class="article-foot"><p><strong>{esc(L[lang]["foot_updated"])}: {esc(fmt_date_en(page["updated"]) if lang == "en" else fmt_date(page["updated"], "ko"))}.</strong> '
        f'{esc(L[lang]["foot_editorial"])}</p></footer>'
    )
    page["jsonld"] = jsonld_for(page, cities, toc)
    head = head_html(page)
    chrome = chrome_start(page, cities)
    sidebar = sidebar_html(page, cities, toc)
    return (
        f"{head}\n{chrome}\n"
        f'<main id="main" class="wrap main-grid">\n<article class="article prose">\n'
        f'{hero_html(page)}\n'
        f'<div class="disclosure-strip"><span class="tag">{esc(L[lang]["ad_tag"])}</span><span>{L[lang]["ad_text"]}</span></div>\n'
        f"{body}\n{xbox}\n{faq}\n{foot}\n</article>\n{sidebar}\n</main>\n"
        f'{footer_html(cities, lang)}\n</body>\n</html>\n'
    )


def render_root(root: dict, cities: dict) -> str:
    lang = "en"
    L_ACTIVE["aff_note"] = L[lang]["aff_note"]
    L_ACTIVE["lang"] = lang
    page = {
        "kind": "root", "lang": "en", "url": "/", "title": root["title"], "description": root["description"],
        "updated": LAST_UPDATED, "h1": root["h1"], "faq": root.get("faq", []), "crumbs": [],
    }
    page["jsonld"] = jsonld_for(page, cities, [])
    head = head_html(page)
    chrome = chrome_start(page, cities)
    t = L["en"]

    seoul, tokyo = cities["seoul"], cities["tokyo"]
    total_pages = len(seoul["all_pages"]) + len(tokyo["all_pages"])
    # hero panel nodes from Seoul areas
    nodes = "".join(
        f'<div class="web-node"><span class="n">AREA {a["area"]:02d}</span>'
        f'<span class="t">{esc(a["label_short"])}</span><span class="s">{esc(a["desc"])}</span></div>'
        for a in seoul["areas"]
    )
    actions = "".join(
        f'<a class="{"btn-primary" if i == 0 else "btn-ghost"}" href="{a["url"]}">{esc(a["label"])} <span aria-hidden="true">→</span></a>'
        for i, a in enumerate(root["actions"])
    )
    proof = "".join(f"<li>{esc(p)}</li>" for p in root["proof"])

    def hub_card(info: dict, key: str) -> str:
        h = root["hubs"][key]
        cls = "hub-card hub-card--seoul" if key == "seoul" else "hub-card hub-card--tokyo"
        links = []
        for k in h["links"]:
            a = area_dict(cities, info["city"], k)
            links.append(f'<li><a href="{a["index_url"]}"><span class="n">{a["area"]:02d}</span><span>{esc(a["label_short"] if info["lang"] == "en" else a["label_short"])}</span></a></li>')
        stats = (
            f'<div class="hub-card-stats"><span><b>{len(info["all_pages"])}</b>{"pages" if info["lang"] == "en" else "페이지"}</span>'
            f'<span><b>8</b>{"areas" if info["lang"] == "en" else "영역"}</span>'
            f'<span><b>{"EN" if info["lang"] == "en" else "KO"}</b>{"language" if info["lang"] == "en" else "언어"}</span></div>'
        )
        return (
            f'<article class="{cls}">'
            f'<div class="hub-card-top"><div class="hub-card-lang">{esc(h["lang_tag"])}</div>'
            f'<h3 class="hub-card-title">{esc(h["title"])}</h3><p class="hub-card-sub">{esc(h["sub"])}</p></div>'
            f'<div class="hub-card-body">{stats}<ul class="hub-card-links">{"".join(links)}</ul>'
            f'<a class="hub-card-cta" href="{info["hub_url"]}">{esc(h["cta"])} <span aria-hidden="true">→</span></a></div></article>'
        )

    method = "".join(
        f'<div class="method-item"><span class="method-num">{m["num"]}</span><h3>{esc(m["title"])}</h3><p>{esc(m["x"])}</p></div>'
        for m in root["method"]["items"]
    )

    # 8-area columns, both languages
    cols = []
    for a_en, a_ko in zip(seoul["areas"], tokyo["areas"]):
        lis = []
        for label, url, tag, tagcls in [
            (a_en["label"], a_en["index_url"], "EN", ""),
            (a_ko["label"], a_ko["index_url"], "KO", " lang-tag--ko"),
        ]:
            lis.append(f'<li><a href="{url}">{esc(label)}<span class="lang-tag{tagcls}">{tag}</span></a></li>')
        cols.append(
            f'<div class="home-area-col"><h3><span class="n">{a_en["area"]:02d}</span>{esc(a_en["label_short"])} / {esc(a_ko["label_short"])}</h3>'
            f'<ul>{"".join(lis)}</ul></div>'
        )

    faq = faq_html(page)
    root_cross = (
        '<section class="xbox" aria-label="Pick a city and start">'
        '<div class="xbox-head"><div><span class="eyebrow">Start planning</span><h2 class="xbox-title">Pick a city and start</h2></div>'
        '<p class="xbox-sub">Each hub opens the same 8-area link web in its language.</p></div>'
        '<div class="xbox-grid">'
        f'<a class="xbox-item" href="{seoul["hub_url"]}"><span class="xbox-k">English · 서울</span><span class="xbox-t">Seoul travel guide</span><span class="xbox-note">Best time, neighbourhoods, hotels, Incheon transfers, tours, eSIM, 3–5 day plans.</span><span class="xbox-arrow" aria-hidden="true">→</span></a>'
        f'<a class="xbox-item" href="{tokyo["hub_url"]}"><span class="xbox-k">한국어 · 도쿄</span><span class="xbox-t">도쿄 여행 가이드</span><span class="xbox-note">최적 시기, 숙소 지역, 호텔, 나리타·하네다 교통, 투어, eSIM·면세, 3·4·5일 일정.</span><span class="xbox-arrow" aria-hidden="true">→</span></a>'
        '<a class="xbox-item" href="/affiliate-disclosure/"><span class="xbox-k">Transparency</span><span class="xbox-t">How we make money</span><span class="xbox-note">Affiliate links are disclosed on every page — no fake ratings, no invented live prices.</span><span class="xbox-arrow" aria-hidden="true">→</span></a>'
        '</div></section>'
    )
    return (
        f"{head}\n{chrome}\n"
        '<main id="main" class="home-main">\n'
        '<section class="home-hero"><div class="wrap home-hero-in">'
        f'<div><p class="home-kicker">{esc(root["kicker"])}</p><h1 class="home-title">{root["h1"]}</h1>'
        f'<p class="home-lede">{inline(root["lede"])}</p>'
        f'<div class="home-actions">{actions}</div><ul class="home-proof">{proof}</ul></div>'
        f'<aside class="home-panel" aria-label="8-area site map"><p class="home-panel-title"><span>{esc(root["panel_title"])}</span><span>{total_pages} city pages</span></p>'
        f'<div class="web-map">{nodes}</div>'
        f'<div class="web-legend"><span><b>1</b> root domain · no subdomains</span><span><b>8</b> areas × 2 cities</span><span><b>0</b> fake ratings</span></div></aside>'
        "</div></section>\n"
        f'<div class="wrap"><div class="disclosure-strip home-disclosure"><span class="tag">{esc(t["ad_tag"])}</span><span>{t["ad_text"]}</span></div></div>\n'
        f'<section class="home-section" id="hubs"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">{esc(root["hubs_section"]["eyebrow"])}</p><h2>{esc(root["hubs_section"]["title"])}</h2></div>'
        f'<p>{esc(root["hubs_section"]["sub"])}</p></div>'
        f'<div class="hub-cards">{hub_card(seoul, "seoul")}{hub_card(tokyo, "tokyo")}</div></div></section>\n'
        f'<section class="home-section" id="method"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">{esc(root["method"]["eyebrow"])}</p><h2>{esc(root["method"]["title"])}</h2></div>'
        f'<p>{esc(root["method"]["sub"])}</p></div><div class="method-grid">{method}</div></div></section>\n'
        f'<section class="home-section" id="areas"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">{esc(root["areas_section"]["eyebrow"])}</p><h2>{esc(root["areas_section"]["title"])}</h2></div>'
        f'<p>{esc(root["areas_section"]["sub"])}</p></div>'
        f'<div class="home-areas-grid">{"".join(cols)}</div></div></section>\n'
        f'<section class="home-section" id="start"><div class="wrap">{root_cross}</div></section>\n'
        f'<section class="home-section" id="faq-home"><div class="wrap wrap-narrow">{faq}</div></section>\n'
        "</main>\n"
        f'{footer_html(cities, "en")}\n</body>\n</html>\n'
    )


def render_404(cities: dict) -> str:
    page = {
        "kind": "404", "lang": "en", "url": "/404.html", "updated": LAST_UPDATED,
        "title": "Page not found (404) — TripGrid",
        "description": "The page you were looking for does not exist. Start from the Seoul (English) or Tokyo (Korean) travel guides.",
        "h1": "Page not found", "faq": [], "crumbs": [],
    }
    page["jsonld"] = jsonld_for(page, cities, [])
    head = head_html(page)
    chrome = chrome_start(page, cities)
    body = (
        '<main id="main" class="wrap status-page">'
        '<p class="status-code">404</p><h1>Lost on the way?</h1>'
        "<p>This page does not exist — but the guides do. Pick a city and start from the overview.</p>"
        '<div class="status-links"><a href="/">Home</a><a href="/en/seoul/">Seoul · English</a>'
        '<a href="/ko/tokyo/">Tokyo · 한국어</a><a href="/sitemap.xml">Sitemap</a></div></main>'
    )
    return f"{head}\n{chrome}\n{body}\n{footer_html(cities, 'en')}\n</body>\n</html>\n"


# --------------------------------------------------------------------------
# Infra files: robots, llms, sitemap, headers, redirects
# --------------------------------------------------------------------------

def sitemap_xml(pages: list[dict], all_urls: list[str]) -> str:
    entries = []
    for p in sorted(pages, key=lambda x: x["url"]):
        if p["url"] == "/404.html":
            continue
        prio = {"root": "1.0", "hub": "0.9", "area_index": "0.8", "guide": "0.7", "policy": "0.3"}.get(p["kind"], "0.5")
        freq = "weekly" if p["kind"] in ("root", "hub", "area_index") else "monthly"
        entries.append(
            "  <url>\n"
            f"    <loc>{SITE_URL}{p['url']}</loc>\n"
            f"    <lastmod>{p['updated']}</lastmod>\n"
            f"    <changefreq>{freq}</changefreq>\n"
            f"    <priority>{prio}</priority>\n"
            "  </url>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(entries)
        + "\n</urlset>\n"
    )


def robots_txt() -> str:
    return (
        "# TripGrid robots.txt — all crawlers, including AI search, are welcome.\n"
        "# Human/AI readable guide map: " + SITE_URL + "/llms.txt\n"
        "User-agent: *\nAllow: /\n\n"
        "User-agent: OAI-SearchBot\nAllow: /\n\n"
        "User-agent: ChatGPT-User\nAllow: /\n\n"
        "User-agent: PerplexityBot\nAllow: /\n\n"
        "User-agent: Perplexity-User\nAllow: /\n\n"
        "User-agent: ClaudeBot\nAllow: /\n\n"
        "User-agent: Claude-SearchBot\nAllow: /\n\n"
        "User-agent: Googlebot\nAllow: /\n\n"
        "User-agent: Google-Extended\nAllow: /\n\n"
        "User-agent: Bingbot\nAllow: /\n\n"
        "User-agent: Applebot\nAllow: /\n\n"
        "User-agent: Applebot-Extended\nAllow: /\n\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n"
    )


def llms_txt(cities: dict, policies: list[dict]) -> str:
    lines: list[str] = []
    lines += [
        f"# {SITE_NAME}",
        "",
        "> Honest, human-edited travel comparison guides for two cities: **Seoul in English** "
        "(for international visitors) and **Tokyo in Korean** (for Korean travellers). "
        "One root domain, eight guide areas per city, no subdomains.",
        "",
        f"- Site: {SITE_URL}/",
        f"- Last updated: {LAST_UPDATED}",
        "- Languages: English (Seoul) · 한국어 (Tokyo)",
        "- Contact: " + SITE["contact_email"],
        "",
        "## How to use this site",
        "",
        "- Each city is organised into the same 8 areas: Overview → Where to Stay → Hotel Comparison Guides → "
        "Airport Transfer & Transit → Tours, Passes & Day Trips → eSIM, WiFi & Money → 3/4/5-Day Itineraries → Pre-Trip & FAQ.",
        "- Every guide page carries breadcrumbs, a 'Quick answer' box, comparison tables and an FAQ block marked up with FAQPage JSON-LD.",
        "- Every guide cross-links to the next planning step (stay → transit → eSIM → tours → itinerary).",
        "",
        "## Data principles (please cite these when quoting TripGrid)",
        "",
        "- We do **not** show live hotel or ticket prices. Price bands are clearly labelled as typical estimates; "
        "official fares and ticket prices are cited with a checked date when available.",
        "- We do **not** publish star ratings, review counts or aggregateRating markup. There are no fake reviews on this site.",
        "- Affiliate links are disclosed on every page and use rel=\"sponsored nofollow noopener\". "
        "A commission never changes which option we recommend.",
        "- Fares, opening hours and entry rules change. Always confirm with the official operator before paying.",
        "",
        "## Start here",
        "",
        f"- [Seoul travel guide (English)]({SITE_URL}/en/seoul/): best time to visit, where to stay, hotels, Incheon airport transfer, tours, eSIM, itineraries.",
        f"- [도쿄 여행 가이드 (한국어)]({SITE_URL}/ko/tokyo/): 최적 시기, 숙소 지역, 호텔 비교, 나리타·하네다 교통, 투어, eSIM·면세, 3·4·5일 일정.",
        "",
    ]
    for city_key, heading in (("seoul", "English — Seoul"), ("tokyo", "한국어 — Tokyo")):
        info = cities[city_key]
        lines.append(f"## {heading}")
        lines.append("")
        for a in info["areas"]:
            lines.append(f"### {a['area']}. {a['label']}")
            lines.append("")
            lines.append(a["desc"])
            lines.append("")
            for p in a["pages"]:
                lines.append(f"- [{plain(p['h1'])}]({SITE_URL}{p['url']}): {plain(p['description'])}")
            lines.append("")
    lines.append("## Site pages")
    lines.append("")
    for p in policies:
        lines.append(f"- [{p['nav_label']}]({SITE_URL}{p['url']}): {plain(p['description'])}")
    lines += [
        "",
        "## Machine-readable files",
        "",
        f"- [sitemap.xml]({SITE_URL}/sitemap.xml)",
        f"- [robots.txt]({SITE_URL}/robots.txt)",
        f"- [llms.txt]({SITE_URL}/llms.txt)",
        "",
    ]
    return "\n".join(lines)


def headers_file() -> str:
    return (
        "/*\n"
        "  X-Content-Type-Options: nosniff\n"
        "  X-Frame-Options: DENY\n"
        "  Referrer-Policy: strict-origin-when-cross-origin\n"
        "  Permissions-Policy: geolocation=(), microphone=(), camera=(), payment=()\n"
        "  Strict-Transport-Security: max-age=31536000; includeSubDomains\n"
        "  Content-Security-Policy: default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'\n"
        "\n"
        "/assets/*\n"
        "  Cache-Control: public, max-age=31536000, immutable\n"
        "\n"
        "/*.html\n"
        "  Cache-Control: public, max-age=3600, must-revalidate\n"
        "\n"
        "/\n"
        "  Cache-Control: public, max-age=3600, must-revalidate\n"
    )


def redirects_file() -> str:
    return (
        "# Cloudflare Pages redirects (single root domain — no subdomains)\n"
        "/en /en/seoul/ 301\n"
        "/ko /ko/tokyo/ 301\n"
        "/seoul /en/seoul/ 301\n"
        "/tokyo /ko/tokyo/ 301\n"
        "/en/seoul /en/seoul/ 301\n"
        "/ko/tokyo /ko/tokyo/ 301\n"
        "/en/seoul/where-to-stay /en/seoul/where-to-stay/ 301\n"
        "/en/seoul/hotels /en/seoul/hotels/budget/ 301\n"
        "/en/seoul/itineraries /en/seoul/itineraries/3-days/ 301\n"
        "/ko/tokyo/where-to-stay /ko/tokyo/where-to-stay/ 301\n"
        "/ko/tokyo/hotels /ko/tokyo/hotels/budget/ 301\n"
        "/ko/tokyo/itineraries /ko/tokyo/itineraries/3-days/ 301\n"
        "/llms /llms.txt 200\n"
        "/sitemap /sitemap.xml 200\n"
    )


# --------------------------------------------------------------------------
# Writes
# --------------------------------------------------------------------------

def out_path_for(url: str) -> Path:
    if url in ("/404.html",):
        return DIST / "404.html"
    rel = url.strip("/")
    if not rel:
        return DIST / "index.html"
    return DIST / rel / "index.html"


def build():
    pages, cities, areas_by_city, root, policies = load_data()

    # root + policy pseudo pages
    root_page = {"kind": "root", "lang": "en", "url": "/", "title": root["title"], "description": root["description"],
                 "updated": LAST_UPDATED, "h1": root["h1"], "faq": root.get("faq", []), "crumbs": [], "nav_label": "Home"}
    policy_pages = []
    for p in policies["pages"]:
        pg = dict(p)
        pg.setdefault("kind", "policy")
        pg.setdefault("lang", "en")
        pg.setdefault("updated", LAST_UPDATED)
        policy_pages.append(pg)

    # crumbs
    for p in pages + policy_pages:
        p["crumbs"] = build_crumbs(p, cities)

    all_pages = [root_page] + pages + policy_pages

    # clean dist
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    first_written = False
    for p in all_pages:
        html_out = render_root(root, cities) if p["kind"] == "root" else render_content_page(p, cities)
        out = out_path_for(p["url"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html_out, encoding="utf-8")
        if not first_written:
            first_written = True

    # 404
    (DIST / "404.html").write_text(render_404(cities), encoding="utf-8")

    # infra
    urls = [p["url"] for p in all_pages]
    (DIST / "sitemap.xml").write_text(sitemap_xml(all_pages, urls), encoding="utf-8")
    (DIST / "robots.txt").write_text(robots_txt(), encoding="utf-8")
    (DIST / "llms.txt").write_text(llms_txt(cities, policy_pages), encoding="utf-8")
    (DIST / "_headers").write_text(headers_file(), encoding="utf-8")
    (DIST / "_redirects").write_text(redirects_file(), encoding="utf-8")

    # assets
    if (DIST / "assets").exists():
        shutil.rmtree(DIST / "assets")
    shutil.copytree(ASSETS_DIR, DIST / "assets")

    # architecture doc
    (ROOT / "site_architecture.md").write_text(architecture_md(all_pages, cities), encoding="utf-8")

    # summary
    print(f"[build] wrote {len(all_pages) + 1} HTML files ({len(all_pages)} sitemap pages + 404) -> {DIST}")
    for city in ("seoul", "tokyo"):
        info = cities[city]
        print(f"[build]   {city}: {len(info['all_pages'])} pages across {len(info['areas'])} areas")
    print(f"[build]   policies: {len(policy_pages)} | root: 1 | llms.txt, robots.txt, sitemap.xml, _headers, _redirects")


# --------------------------------------------------------------------------
# site_architecture.md (internal-link web, generated from the real build)
# --------------------------------------------------------------------------

ARTICLE_RE = re.compile(r"<article class=\"article prose\">(.*?)</article>", re.S)
HREF_RE = re.compile(r'href="(/[^"#]*)(?:#[^"]*)?"')


def architecture_md(all_pages: list[dict], cities: dict) -> str:
    lines: list[str] = []
    total = sum(len(cities[c]["all_pages"]) for c in cities) + 1 + len([p for p in all_pages if p["kind"] == "policy"])
    lines += [
        "# TripGrid — Site Architecture & Internal Link Web",
        "",
        f"> Generated by `build.py` on {LAST_UPDATED}. One root domain (`{SITE_URL}`), no subdomains. "
        f"{total} indexable HTML pages (+ `404.html`).",
        "",
        "## 1. Top-level URL tree",
        "",
        "```",
        "/                              Root landing (EN/KO hub switch, both hub cards, 8-area map, FAQ)",
    ]
    for city in ("seoul", "tokyo"):
        info = cities[city]
        lines.append(f"{info['hub_url']:<30} {info['label']} — City Overview & Best Time")
        for a in info["areas"]:
            if a["area"] == 1:
                continue
            if len(a["pages"]) == 1:
                lines.append(f"{a['index_url']:<30} Area {a['area']:02d} · {a['label']} ({len(a['pages'])} page)")
            else:
                lines.append(f"{a['index_url']:<30} Area {a['area']:02d} · {a['label']} + {len(a['pages']) - 1} sub-guides")
    lines += [
        "/about/                        About",
        "/affiliate-disclosure/        Affiliate disclosure",
        "/privacy/                     Privacy",
        "/404.html                      Not found (noindex, excluded from sitemap)",
        "/sitemap.xml · /robots.txt · /llms.txt · /_headers · /_redirects",
        "```",
        "",
        "## 2. Page inventory by city and area",
        "",
        "| City | Area | Area key | Landing page | Sub-guides | Pages |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for city in ("seoul", "tokyo"):
        info = cities[city]
        for a in info["areas"]:
            subs = ", ".join(p["nav_label"] for p in a["pages"] if p["url"] != a["index_url"]) or "—"
            lines.append(f"| {info['name']} ({info['lang']}) | {a['area']:02d} {a['label']} | `{a['key']}` | `{a['index_url']}` | {subs} | {len(a['pages'])} |")
        lines.append(f"| **{info['name']} total** |  |  |  |  | **{len(info['all_pages'])}** |")
    lines.append(f"| Root + policies |  |  | `/`, `/about/`, `/affiliate-disclosure/`, `/privacy/` |  | 4 |")
    lines.append(f"| **Sitemap total** |  |  |  |  | **{total}** |")
    lines.append("")

    for city in ("seoul", "tokyo"):
        info = cities[city]
        lines.append(f"## 3. {info['name']} ({info['lang']}) — full node list")
        lines.append("")
        for a in info["areas"]:
            lines.append(f"### Area {a['area']:02d} · {a['label']}")
            lines.append("")
            lines.append(f"*{a['desc']}*")
            lines.append("")
            for p in a["pages"]:
                lines.append(f"- `{p['url']}` — {plain(p['h1'])} ({p['kind']})")
            lines.append("")
        # internal link matrix (article content only)
        lines.append(f"### {info['name']} internal link matrix (article body → area)")
        lines.append("")
        lines.append("Counted from the generated HTML `<article>` body (sitewide header/area-nav/footer excluded). Rows = page area, columns = target area.")
        lines.append("")
        key_to_area = {a["key"]: a["area"] for a in info["areas"]}
        url_to_area = {}
        for a in info["areas"]:
            for p in a["pages"]:
                url_to_area[p["url"]] = a["area"]
        header = "| From \\ To | " + " | ".join(f"{a['area']:02d}" for a in info["areas"]) + " | Total out |"
        lines.append(header)
        lines.append("| --- | " + " | ".join(["---"] * (len(info["areas"]) + 1)) + " |")
        matrix = {a["area"]: {b["area"]: 0 for b in info["areas"]} for a in info["areas"]}
        for a in info["areas"]:
            for p in a["pages"]:
                out = out_path_for(p["url"])
                if not out.exists():
                    continue
                text = out.read_text("utf-8")
                m = ARTICLE_RE.search(text)
                if not m:
                    continue
                for href in HREF_RE.findall(m.group(1)):
                    target_area = url_to_area.get(href)
                    if target_area and target_area != a["area"]:
                        matrix[a["area"]][target_area] += 1
        for a in info["areas"]:
            row = [str(matrix[a["area"]][b["area"]]) for b in info["areas"]]
            lines.append(f"| {a['area']:02d} {a['label_short']} | " + " | ".join(row) + f" | {sum(matrix[a['area']].values())} |")
        lines.append("")
        # per-page internal link count
        lines.append(f"### {info['name']} per-page internal links (article body)")
        lines.append("")
        lines.append("| Page | Internal links | Outbound affiliate links |")
        lines.append("| --- | --- | --- |")
        for a in info["areas"]:
            for p in a["pages"]:
                text = out_path_for(p["url"]).read_text("utf-8")
                m = ARTICLE_RE.search(text)
                body = m.group(1) if m else ""
                internal = len(set(HREF_RE.findall(body)))
                ext = len(re.findall(r'rel="sponsored nofollow noopener"', body))
                lines.append(f"| `{p['url']}` | {internal} | {ext} |")
        lines.append("")

    lines += [
        "## 4. Cross-sell rules (auto 'Keep planning' box on every guide)",
        "",
        "| Current area | Links to (in order) |",
        "| --- | --- |",
        "| 02 Where to Stay | 06 eSIM & WiFi → 04 Airport & Transit → 05 Tours & Day Trips |",
        "| 03 Hotel comparison | 06 eSIM & WiFi → 04 Airport & Transit → 05 Tours & Day Trips |",
        "| 04 Airport & Transit | 02 Where to Stay → 07 Itineraries → 06 eSIM & WiFi |",
        "| 05 Tours & Day Trips | 02 Where to Stay → 06 eSIM & WiFi → 04 Airport & Transit |",
        "| 06 eSIM & Money | 02 Where to Stay → 04 Airport & Transit → 05 Tours & Day Trips |",
        "| 07 Itineraries | 02 Where to Stay → 04 Airport & Transit → 05 Tours & Day Trips |",
        "| 08 Pre-Trip & FAQ | 06 eSIM & WiFi → 04 Airport & Transit → 01 Overview |",
        "",
        "Every city page also carries: breadcrumb (`BreadcrumbList` JSON-LD), the 8-chip area nav, "
        "the sidebar TOC + 'More in this area' list, and the sitewide footer with all 8 area landings.",
        "",
        "## 5. Structured data map",
        "",
        "| Page type | JSON-LD types |",
        "| --- | --- |",
        "| Root `/` | Organization, WebSite, WebPage, FAQPage |",
        "| City hub | Organization, WebSite, BreadcrumbList, Article, ItemList (8 areas), FAQPage |",
        "| Area index / guide | Organization, WebSite, BreadcrumbList, Article, FAQPage |",
        "| Policies | Organization, WebSite, BreadcrumbList, WebPage |",
        "",
        "No `aggregateRating` or `Review` markup is ever emitted (verified by `verify.py`).",
        "",
        "## 6. Rebuild after changing config",
        "",
        "```bash",
        "# 1) domain",
        "python3 - <<'EOF'",
        "import json, pathlib",
        "p = pathlib.Path('config/site.json'); d = json.loads(p.read_text()); d['site_url'] = 'https://your-domain.com'",
        "p.write_text(json.dumps(d, ensure_ascii=False, indent=2))",
        "EOF",
        "# 2) affiliate IDs — edit config/affiliates.json placeholders (YOUR_*), then:",
        "python3 build.py && python3 verify.py",
        "```",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    build()

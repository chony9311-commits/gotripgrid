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
KOREA = json.loads((DATA_DIR / "korea.json").read_text("utf-8"))
SITE_URL = SITE["site_url"].rstrip("/")
SITE_NAME = SITE["site_name"]
LAST_UPDATED = SITE["last_updated"]
AS_OF = KOREA.get("as_of", LAST_UPDATED)

V2_ARTICLE_KINDS = ("korea_hub", "korea_guide", "stay_index", "stay", "tool", "lang_hub", "tool_hub")
STAYS_BY_SLUG = {s["slug"]: s for s in KOREA["stays"]}
GUIDES_BY_KEY = {g["key"]: g for g in KOREA["guides"]}
V2_GUIDES = KOREA["guides"]
V2_STAYS = KOREA["stays"]
V2_PAGES = KOREA["pages"]

# --------------------------------------------------------------------------
# v3: real photos (Pexels, assets/images/sources.json) + tools data
# --------------------------------------------------------------------------
TOOLS = json.loads((DATA_DIR / "tools.json").read_text("utf-8"))
DESTINATIONS = TOOLS["destinations"]
DEST_BY_ID = {d["id"]: d for d in DESTINATIONS}
IMAGE_META = json.loads((ASSETS_DIR / "images" / "sources.json").read_text("utf-8"))
IMAGES = {im["id"]: im for im in IMAGE_META["images"]}

STAY_IMAGES = {s["slug"]: f"hotel-{s['slug']}" for s in KOREA["stays"]}
GUIDE_IMAGES = {
    "/ko/korea/onsen/": "guide-onsen",
    "/ko/korea/winter-ski/": "guide-winter-ski",
    "/ko/korea/hotelcation/": "guide-hotelcation",
    "/ko/korea/family/": "guide-family",
    "/ko/korea/sunrise/": "guide-sunrise",
}
HUB_IMAGES = {
    "/en/": "hero-en",
    "/ko/": "hero-ko",
    "/en/seoul/": "hero-seoul",
    "/ko/tokyo/": "hero-tokyo",
    "/ko/korea/": "hero-korea",
    "/stays/": "hero-stays",
    "/price-radar/": "hero-radar",
    "/calendar/": "hero-calendar",
    "/weekend/": "hero-weekend",
    "/ko/tools/": "hero-atlas",
    "/ko/tools/atlas/": "hero-atlas",
    "/ko/tools/calculators/": "hero-calculators",
    "/ko/tools/packing/": "hero-packing",
}
TOOL_CARDS = [
    {"url": "/ko/tools/atlas/", "img": "hero-atlas", "eyebrow": "3초 비교표", "title": "16개국 전압·콘센트·입국허가·수질",
     "x": "한국 2구 그대로 꽂힘? 사전 전자입국 필수? 수돗물 마셔도 됨? — 진짜 궁금한 질문으로 바로 거르는 비교표.", "cta": "비교표 열기"},
    {"url": "/ko/tools/calculators/", "img": "hero-calculators", "eyebrow": "계산기 4종", "title": "보조배터리 Wh · 액체 100ml · 여권 · 경비",
     "x": "숫자만 넣으면 즉시 통과/주의/반입불가 판정, 해야 할 일 한 줄, 결과 복사까지.", "cta": "계산기 열기"},
    {"url": "/ko/tools/packing/", "img": "hero-packing", "eyebrow": "짐 싸기 체크리스트", "title": "일본·유럽·동남아·국내 겨울 체크리스트",
     "x": "체크하면 이 브라우저에 자동 저장. 미완료만 보기·진행률 바·규정 항목 공식 출처 패널.", "cta": "체크리스트 열기"},
]

DEST_FILTERS = {
    "region": {"label": "권역", "values": [("전체", "전체")] + [(r, r) for r in TOOLS["atlas"]["regions"]]},
    "flight": {"label": "비행시간", "values": [("전체", "전체"), ("4h", "4시간 이내"), ("8h", "8시간 이내"), ("far", "8시간 이상")]},
    "visa": {"label": "입국허가", "values": [("전체", "전체"), ("free", "무비자만")]},
    "preauth": {"label": "사전 전자입국", "values": [("전체", "전체"), ("yes", "필수(ETA·ESTA·eTA)"), ("no", "불필요")]},
    "krfit": {"label": "한국 2구 그대로 꽂힘?", "values": [("전체", "전체"), ("yes", "그대로 꽂힘"), ("partial", "일부 호환"), ("no", "변환 플러그 필요")]},
    "water": {"label": "수돗물 마셔도 됨?", "values": [("전체", "전체"), ("yes", "마셔도 됨"), ("no", "직접 음용 비권장")]},
    "budget": {"label": "예산", "values": [("전체", "전체"), ("저", "저렴"), ("중", "중간"), ("고", "높음")]},
    "season": {"label": "추천 시즌", "values": [("전체", "전체"), ("겨울", "겨울"), ("봄·가을", "봄·가을"), ("여름", "여름"), ("연중", "연중")]},
}

from datetime import date as _date, timezone as _timezone
from email.utils import format_datetime as _format_datetime

WEEKDAY_KO = ["월", "화", "수", "목", "금", "토", "일"]


def parse_iso(d: str):
    y, m, dd = (int(x) for x in d.split("-")[:3])
    return _date(y, m, dd)


def days_from_as_of(d: str) -> int:
    return (parse_iso(d) - parse_iso(AS_OF)).days


def won(n) -> str:
    if n is None:
        return ""
    return f"{n:,}원"


def price_status_label(status: str, lang: str = "ko") -> str:
    if status == "official":
        return "공식 홈페이지 요금표" if lang == "ko" else "Official rate table"
    if status == "public_table":
        return "공개 요금표·관광정보" if lang == "ko" else "Published rate table"
    return "가격 확인 전 · 예약처 확인" if lang == "ko" else "Check the booking site"


def stay_price_short(stay: dict) -> str:
    if stay.get("price_weekday") and stay.get("price_weekend"):
        src = "공식" if stay["price_status"] == "official" else "공개"
        return f"{won(stay['price_weekday'])}~ / {won(stay['price_weekend'])}~ · {src}"
    return "가격 확인 전 · 예약처 확인"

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


def img_alt(im_id: str, lang: str = "ko", alt: str | None = None) -> str:
    if alt:
        return alt
    im = IMAGES[im_id]
    if lang == "en":
        return im.get("alt_en") or im["alt"]
    return im["alt"]


def photo_img(im_id: str, lang: str = "ko", cls: str = "", eager: bool = False, alt: str | None = None) -> str:
    """Real photo tag from assets/images/sources.json. Hero images are eager, everything else lazy."""
    im = IMAGES[im_id]
    loading = "eager" if eager else "lazy"
    fp = ' fetchpriority="high"' if eager else ""
    cls_attr = f' class="{attr(cls)}"' if cls else ""
    return (
        f'<img src="/assets/images/{im["file"]}" alt="{attr(img_alt(im_id, lang, alt))}" '
        f'width="{im["width"]}" height="{im["height"]}" loading="{loading}" decoding="async"{fp}{cls_attr}>'
    )


def photo_credit(im_id: str, lang: str = "ko") -> str:
    im = IMAGES[im_id]
    if im.get("credit"):
        return im["credit"] if lang == "ko" else (im.get("credit_en") or im["credit"])
    txt = ("Photo: Pexels · " if lang == "en" else "사진: Pexels · ") + im["author"]
    if im.get("illustrative"):
        txt += " · Atmosphere photo (not the property)" if lang == "en" else " · 분위기 예시 · 실제 숙소 사진 아님"
    return txt


def illustrative_tag(lang: str = "ko") -> str:
    if lang == "en":
        return '<span class="img-tag">Atmosphere photo</span>'
    return '<span class="img-tag">분위기 예시 · 실제 숙소 사진 아님</span>'


def official_tag(im: dict, lang: str = "ko") -> str:
    if not im.get("official"):
        return ""
    label = im.get("official_tag") or ("Official hotel photo" if lang == "en" else "공식 홈페이지 사진")
    if lang == "en" and im.get("official_tag"):
        label = im.get("official_tag_en") or "Official hotel photo"
    return f'<span class="img-tag img-tag--official">{esc(label)}</span>'


def card_media(im_id: str, lang: str = "ko", cls: str = "card-img") -> str:
    im = IMAGES[im_id]
    if im.get("illustrative"):
        tag = illustrative_tag(lang)
    else:
        tag = official_tag(im, lang)
    return f'<span class="{cls}">{photo_img(im_id, lang)}{tag}</span>'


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
    if p.get("network") == "coupang_partners":
        su = p.get("short_urls") or {}
        key = (str(query) or "").strip()
        url = su.get(key) or su.get("home") or p.get("default_short_url")
        if not url or not url.startswith("https://link.coupang.com/a/"):
            raise SystemExit("[build] coupang_travel enabled but no valid link.coupang.com/a/ short link")
        return url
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
    if p.name not in ("root.json", "policies.json", "korea.json", "tools.json")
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
            '<a href="/disclosure/">How we make money</a>'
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
            "일부 링크는 제휴 링크입니다. 예약 시 추가 비용 없이 수수료를 받을 수 있으며, 가짜 별점은 만들지 않습니다. "
            '<a href="/disclosure/">수익 구조 보기</a>'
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
        f'<a href="/disclosure/" class="topbar-hide-sm">{esc(t["how_we_make"])}</a>'
        '<span class="sep topbar-hide-sm" aria-hidden="true">·</span>'
        f'<a href="/weekend/">주말어때</a>'
        '<span class="sep" aria-hidden="true">·</span>'
        f'<a href="/ko/korea/">국내 여행</a>'
        '<span class="sep" aria-hidden="true">·</span>'
        f'<a href="/en/" class="{en_cur.strip()}" hreflang="en">EN English</a>'
        f'<a href="/ko/" class="{ko_cur.strip()}" hreflang="ko">한국어</a>'
        '<span class="sep" aria-hidden="true">·</span>'
        '<a href="/rss.xml">RSS</a>'
        "</nav></div></div>"
    )


def header_html(city: dict | None, kind: str, current_url: str | None = None, lang: str | None = None) -> str:
    if lang is None:
        lang = city["lang"] if city else ("ko" if (kind == "root" or (current_url or "").startswith("/ko/")) else "en")
    t = L[lang]
    cur = current_url or ""

    def nav_cls(url: str) -> str:
        return " is-current" if (cur == url or (url != "/" and cur.startswith(url))) else ""

    seoul_cur = nav_cls("/en/seoul/")
    tokyo_cur = nav_cls("/ko/tokyo/")
    about_cur = ' is-current' if kind == "policy" else ""
    korea_cur = nav_cls("/ko/korea/")
    radar_cur = nav_cls("/price-radar/")
    cal_cur = nav_cls("/calendar/")
    wk_cur = nav_cls("/weekend/")
    tools_cur = nav_cls("/ko/tools/")
    if lang == "ko":
        labels = ("서울", "도쿄", "국내 여행", "가격 레이더", "일정 캘린더", "주말 추천", "여행 도구", "소개")
        cta_url = "/ko/korea/"
        cta_label = "국내 겨울 여행 보기"
    else:
        labels = ("Seoul", "Tokyo", "Korea", "Price radar", "Calendar", "Weekend", "Travel tools", "About")
        cta_url = "/en/seoul/"
        cta_label = "Open the Seoul guide"
    return (
        '<header class="site-header"><div class="wrap header-in">'
        f'<a class="brand" href="/">{LOGO_SVG}<span class="brand-word">{esc(SITE_NAME)}</span></a>'
        '<nav class="main-nav" aria-label="Main">'
        f'<a href="/en/seoul/" class="{seoul_cur.strip()}">{esc(labels[0])} <span class="nav-sub">EN</span></a>'
        f'<a href="/ko/tokyo/" class="{tokyo_cur.strip()}">{esc(labels[1])} <span class="nav-sub">한국어</span></a>'
        f'<a href="/ko/korea/" class="{korea_cur.strip()}">{esc(labels[2])}</a>'
        f'<a href="/price-radar/" class="{radar_cur.strip()}">{esc(labels[3])}</a>'
        f'<a href="/calendar/" class="{cal_cur.strip()}">{esc(labels[4])}</a>'
        f'<a href="/weekend/" class="{wk_cur.strip()}">{esc(labels[5])}</a>'
        f'<a href="/ko/tools/" class="{tools_cur.strip()}">{esc(labels[6])}</a>'
        f'<a href="/about/" class="{about_cur.strip()}">{esc(labels[7])}</a>'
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
            f'<li><a href="{a["index_url"]}">{esc(a["label_short"])}</a></li>'
            for a in info["areas"]
        )
        return (
            f'<div class="footer-col {cls}"><h4>{esc(t["footer_seoul"] if info["city"] == "seoul" else t["footer_tokyo"])}</h4>'
            f"<ul>{links}</ul></div>"
        )

    korea_links = [
        ("/weekend/", "OFF DAY. 주말어때 픽"),
        ("/ko/korea/", "국내 겨울·온천 허브"),
        ("/ko/tools/", "여행 도구 3초 비교"),
        ("/ko/tools/atlas/", "16개국 전압·입국 표"),
        ("/ko/tools/calculators/", "기내반입·액체·여권 계산기"),
        ("/ko/tools/packing/", "짐 싸기 체크리스트"),
        ("/price-radar/", "가격 레이더"),
        ("/calendar/", "일정 캘린더"),
        ("/stays/", "숙소 비교 카드"),
        ("/ko/korea/onsen/", "온천 숙소 비교"),
        ("/ko/korea/winter-ski/", "스키 리조트 숙소"),
        ("/ko/korea/hotelcation/", "겨울 호캉스"),
    ]
    korea_col = (
        '<div class="footer-col footer-col--korea"><h4>한국 · Korea</h4><ul>'
        + "".join(f'<li><a href="{u}">{esc(lbl)}</a></li>' for u, lbl in korea_links)
        + "</ul></div>"
    )
    site_links = (
        f'<li><a href="/about/">{esc("About" if lang == "en" else "소개")}</a></li>'
        f'<li><a href="/disclosure/">{esc("Disclosure" if lang == "en" else "제휴·광고 안내")}</a></li>'
        f'<li><a href="/terms/">{esc("Terms" if lang == "en" else "이용약관")}</a></li>'
        f'<li><a href="/privacy/">{esc("Privacy" if lang == "en" else "개인정보 처리방침")}</a></li>'
        '<li><a href="/rss.xml">RSS</a></li>'
        '<li><a href="/llms.txt">llms.txt</a></li>'
        '<li><a href="/sitemap.xml">sitemap.xml</a></li>'
        '<li><a href="/robots.txt">robots.txt</a></li>'
    )
    return (
        '<footer class="site-footer">'
        '<div class="wrap footer-grid footer-grid--v2">'
        f'<div class="footer-brand"><a class="brand" href="/">{LOGO_SVG}<span class="brand-word">{esc(SITE_NAME)}</span></a>'
        f'<p>{esc(t["footer_tagline"])}</p><p class="footer-mini"><a href="/llms.txt">llms.txt</a> · <a href="/sitemap.xml">sitemap.xml</a> · <a href="/rss.xml">rss.xml</a></p></div>'
        f"{korea_col}"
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


# --------------------------------------------------------------------------
# v2 block renderers: stays, cross-booking, radar, d-day, weekend, matrix
# --------------------------------------------------------------------------

def stays_for_block(b: dict) -> list[dict]:
    if b.get("all"):
        return V2_STAYS
    return [STAYS_BY_SLUG[s] for s in b.get("slugs", []) if s in STAYS_BY_SLUG]


def staycards_html(b: dict) -> str:
    stays = stays_for_block(b)
    cards = []
    for s in stays:
        tags = "".join(f'<span class="stay-tag">{esc(t)}</span>' for t in s.get("tags", []))
        cards.append(
            f'<a class="stay-card" href="/stays/{s["slug"]}/">'
            f'{card_media(STAY_IMAGES[s["slug"]], "en" if False else "ko", "stay-card-img")}'
            f'<span class="stay-card-top"><span class="stay-badge">{esc(s["badge"])}</span>'
            f'<span class="stay-region">{esc(s["region"])} · {esc(s["type"])}</span></span>'
            f'<h3 class="stay-card-name">{esc(s["name"])}</h3>'
            f'<span class="stay-card-sum">{esc(s["summary"])}</span>'
            f'<span class="stay-tags">{tags}</span>'
            f'<span class="stay-card-price">{esc(s["price_memo"])}</span>'
            f'<span class="stay-card-meta">공식 안내 대조 조사 · 미방문 · 조회 {esc(AS_OF)} <span aria-hidden="true">→</span></span>'
            f'</a>'
        )
    cap = f'<p class="staycards-note">{inline(b["note"])}</p>' if b.get("note") else ""
    return f'<div class="stay-grid">{"".join(cards)}</div>{cap}'


def coupang_button_html(lang: str = "ko") -> str:
    """Coupang Travel button (enabled 2026-12-28) or the pending note when disabled."""
    p = AFF["partners"].get("coupang_travel", {})
    cp = AFF.get("coupang_partners", {})
    phrase = p.get("disclosure_ko") or cp.get("disclosure_ko") or AFF.get("disclosure_phrase_ko", "")
    if not p.get("enabled"):
        if lang == "en":
            return (
                '<div class="aff-pending" role="note">'
                '<span class="aff-pending-kicker">쿠팡 트래블 · Coupang Partners</span>'
                '<span class="aff-pending-title">Slot ready — button opens after partner links are issued</span>'
                f'<span class="aff-pending-note">{esc(phrase)}</span></div>'
            )
        return (
            '<div class="aff-pending" role="note">'
            '<span class="aff-pending-kicker">쿠팡 트래블 · 쿠팡 파트너스</span>'
            '<span class="aff-pending-title">파트너스 링크 발급 후 열립니다</span>'
            f'<span class="aff-pending-note">{esc(phrase)}</span></div>'
        )
    url = resolve_aff("coupang_travel", "home")
    label = "쿠팡 트래블에서 보기" if lang == "ko" else "Open Coupang Travel"
    kicker = "쿠팡 파트너스 · 쿠팡 트래블 (AF9948729)" if lang == "ko" else "Coupang Partners · Coupang Travel (AF9948729)"
    tag = L[lang]["ad_tag"]
    return (
        f'<div class="aff-solo aff-solo--coupang">'
        f'<span class="ad-tag">{esc(tag)}</span>'
        f'<div class="aff-btn-wrap"><a class="btn-aff btn-aff--coupang" href="{attr(url)}" target="_blank" rel="sponsored nofollow noopener">'
        f'<span class="btn-aff-body"><span class="btn-aff-kicker">{esc(kicker)}</span>'
        f'<span class="btn-aff-label">{esc(label)}</span></span>'
        f'<span class="btn-aff-go" aria-hidden="true">↗</span></a></div>'
        f'<span class="aff-note coupang-notice">{esc(phrase)}</span></div>'
    )


def crossbook_html(b: dict, lang: str) -> str:
    partners = b.get("partners") or ["agoda", "expedia", "yanolja", "myrealtrip", "klook", "kkday"]
    query = b.get("query", "")
    btns = "".join(
        aff_btn(p, query, b.get("label") or ("예약처에서 확인" if lang == "ko" else "Check live rates"), None, "", lang=lang, with_tag=False)
        for p in partners
        if p != "coupang_travel"
    )
    eyebrow = b.get("eyebrow") or ("예약처 교차 비교" if lang == "ko" else "Cross-booking")
    note = b.get("note") or (
        "제휴 링크로 예약하시면 추가 비용 없이 저희가 수수료를 받을 수 있습니다. 가격·잔여 객실은 예약처 사이트에서 확인됩니다."
        if lang == "ko" else
        "Affiliate links — we may earn a commission at no extra cost to you. Prices and availability are shown on the partner site."
    )
    return (
        f'<div class="affbox crossbook">'
        f'<div class="affbox-head"><div class="affbox-kicker"><span class="eyebrow">{esc(eyebrow)}</span>'
        f'<span class="ad-tag">{esc(L[lang]["ad_tag"])}</span></div>'
        f'<h3 class="affbox-title">{inline(b.get("title", ""))}</h3>'
        + (f'<p class="affbox-text">{inline(b["x"])}</p>' if b.get("x") else "")
        + '</div>'
        + f'<div class="aff-grid">{btns}{coupang_button_html(lang)}</div>'
        + f'<span class="aff-note">광고/제휴 링크 · {esc(note)}</span></div>'
    )


def radar_html(b: dict, lang: str = "ko") -> str:
    R = KOREA["radar"]
    items = R["items"][: b.get("limit", 99)]
    wl, wd = R["weekday_label"], R["weekend_label"]
    cards = []
    for it in items:
        st = it["status"]
        if st == "unconfirmed":
            saving = '<span class="radar-saving radar-saving--pending">가격 확인 전 · 예약처 확인</span>'
        elif it.get("saving") and it["saving"] > 0:
            saving = f'<span class="radar-saving" data-tween>절약 {esc(it["saving_text"])}</span>'
        else:
            saving = f'<span class="radar-saving radar-saving--same" data-tween>{esc(it["saving_text"])}</span>'
        cards.append(
            f'<a class="radar-card radar-card--{st}" href="/stays/{it["slug"]}/">'
            f'{card_media(STAY_IMAGES[it["slug"]], "ko", "radar-img")}'
            f'<span class="radar-top"><span class="radar-region">{esc(it["region"])}</span>'
            f'<span class="radar-status radar-status--{st}">{esc(it["status_text"])}</span></span>'
            f'<h3 class="radar-name">{esc(it["name"])}</h3>'
            f'<span class="radar-room">{esc(it["room"])}</span>'
            f'<span class="radar-prices">'
            f'<span class="radar-p"><span>수요일 {esc(wl)}</span><b data-tween>{esc(it["weekday_text"]).replace("~", "~<wbr>")}</b></span>'
            f'<span class="radar-p"><span>토요일 {esc(wd)}</span><b data-tween>{esc(it["weekend_text"]).replace("~", "~<wbr>")}</b></span>'
            f'</span>{saving}'
            f'<span class="radar-basis">{esc(it["basis"])}</span>'
            f'<span class="radar-cta">숙소 카드 · 예약처 확인 <span aria-hidden="true">→</span></span>'
            f'</a>'
        )
    head = (
        '<div class="radar-head">'
        f'<p class="radar-headline"><b>{esc(R["headline"])}</b> · {esc(R["weekday_date"])}(수) vs {esc(R["weekend_date"])}(토)</p>'
        f'<p class="radar-cond">{esc(R["condition"])} · 조회일 {esc(R["as_of"])}</p>'
        '</div>'
    )
    out = f'<div class="radar">{head}<div class="radar-grid">{"".join(cards)}</div></div>'
    if b.get("rank"):
        def key(it):
            return (-(it["saving"] if it.get("saving") is not None else -1))
        ranked = sorted(items, key=key)
        rows = []
        for it in ranked:
            rows.append(
                f'<tr><td><a href="/stays/{it["slug"]}/">{esc(it["name"])}</a></td>'
                f'<td>{esc(it["weekday_text"])}</td><td>{esc(it["weekend_text"])}</td>'
                f'<td>{esc(it["saving_text"])}</td><td>{esc(it["status_text"])}</td></tr>'
            )
        out += (
            '<div class="table-wrap radar-rank"><p class="table-caption">절약액 큰 순 — (토요일 − 수요일) 차이, 공개 값이 없는 곳은 계산하지 않습니다</p>'
            '<div class="table-scroll"><table><thead><tr><th>숙소</th><th>수요일 ' + esc(wl) + '</th><th>토요일 ' + esc(wd) + '</th><th>절약액</th><th>확인 상태</th></tr></thead><tbody>'
            + "".join(rows) + '</tbody></table></div>'
            f'<p class="table-note">조회일 {esc(R["as_of"])} · {esc(R["condition"])}. 실시간 예약 가격이 아닙니다.</p></div>'
        )
    return out


DD_TYPE_CLASS = {"연휴": "holiday", "공휴일": "holiday", "시즌": "season", "절기": "season", "가격 레이더": "radar"}


def dday_label(ev: dict) -> tuple[str, str]:
    start = ev["date"]
    end = ev.get("end") or start
    d = days_from_as_of(start)
    end_d = days_from_as_of(end)
    if end_d < 0:
        return ("지남", "past")
    if d <= 0 <= end_d:
        return ("진행 중", "now")
    if d == 1:
        return ("내일 · D-1", "soon")
    return (f"D-{d}", "soon" if d <= 7 else "later")


def dday_item_html(ev: dict) -> str:
    dt = parse_iso(ev["date"])
    end = ev.get("end") or ""
    label, cls = dday_label(ev)
    date_txt = f"{dt.month}.{dt.day}"
    if end and end != ev["date"]:
        ed = parse_iso(end)
        date_txt += f"–{ed.month}.{ed.day}"
    wd = WEEKDAY_KO[dt.weekday()]
    tc = DD_TYPE_CLASS.get(ev["type"], "season")
    url = ev.get("url", "")
    link = ""
    if ev.get("link"):
        link = f'<a class="dday-link" href="{ev["link"]}">자세히 보기 →</a>'
    elif url and url.startswith("https://"):
        link = f'<a class="dday-link" href="{attr(url)}" target="_blank" rel="noopener">{esc(ev.get("source") or "출처")} ↗</a>'
    src = f'<span class="dday-source">{esc(ev["source"])}</span>' if ev.get("source") and not link else ""
    return (
        f'<li class="dday-item dday-item--{cls}">'
        f'<span class="dday-date"><b>{esc(date_txt)}</b><span>{esc(wd)}</span></span>'
        f'<span class="dday-body">'
        f'<span class="dday-meta"><span class="dday-type dday-type--{tc}">{esc(ev["type"])}</span>'
        f'<span class="dday-badge dday-badge--{cls}" data-tween>{esc(label)}</span></span>'
        f'<span class="dday-title">{inline(ev["title"])}</span>'
        f'<span class="dday-note">{inline(ev.get("note", ""))}</span>'
        f'{link}{src}</span></li>'
    )


def dday_html(b: dict) -> str:
    events = sorted(KOREA["calendar"]["events"], key=lambda e: (e["date"], e.get("end") or e["date"]))
    if b.get("upcoming"):
        events = [e for e in events if days_from_as_of(e.get("end") or e["date"]) >= 0]
    events = events[: b.get("limit", 99)]
    if b.get("group"):
        groups: dict[str, list[dict]] = {}
        for e in events:
            dt = parse_iso(e["date"])
            groups.setdefault(f"{dt.year}년 {dt.month}월", []).append(e)
        parts = []
        for g, evs in groups.items():
            parts.append(
                f'<div class="dday-group"><h3 class="dday-month">{esc(g)}</h3>'
                f'<ul class="dday-list">{"".join(dday_item_html(e) for e in evs)}</ul></div>'
            )
        return f'<div class="dday dday--grouped">{"".join(parts)}</div>'
    return f'<div class="dday"><ul class="dday-list">{"".join(dday_item_html(e) for e in events)}</ul></div>'


def pending_html(b: dict) -> str:
    items = b.get("items", [])
    lis = []
    for it in items:
        link = ""
        if it.get("url"):
            link = f' <a href="{attr(it["url"])}" target="_blank" rel="noopener">{esc(it.get("source") or "출처")} ↗</a>'
        lis.append(
            f'<li><b>{inline(it["title"])}</b><span>{inline(it["note"])}{link}</span></li>'
        )
    title = f'<h3 class="pending-title">{inline(b["title"])}</h3>' if b.get("title") else ""
    return f'<div class="pending">{title}<ul class="pending-list">{"".join(lis)}</ul></div>'


def weekendpicks_html(b: dict) -> str:
    W = KOREA["weekend"]
    which = b.get("which", "both")
    blocks = []
    keys = [which] if which in ("this", "next") else ["this", "next"]
    for k in keys:
        wk = W[k]
        cards = []
        for pk in wk["picks"]:
            cards.append(
                f'<a class="weekend-card" href="/stays/{pk["slug"]}/">'
                f'{card_media(STAY_IMAGES[pk["slug"]], "ko", "weekend-img")}'
                f'<span class="weekend-theme">{esc(pk["theme"])} · {esc(pk["region"])}</span>'
                f'<h3 class="weekend-title">{esc(pk["title"])}</h3>'
                f'<span class="weekend-why">{esc(pk["why"])}</span>'
                f'<span class="weekend-price" data-tween>{esc(pk["price"])}</span>'
                f'<span class="weekend-note">{esc(pk["note"])}</span>'
                f'<span class="weekend-cta">숙소 카드 보기 <span aria-hidden="true">→</span></span>'
                f'</a>'
            )
        blocks.append(
            f'<div class="weekend-block weekend-block--{k}">'
            f'<div class="weekend-head"><span class="weekend-kicker">{esc(wk["kicker"])}</span>'
            f'<h3 class="weekend-range">{esc(wk["range"])}</h3>'
            f'<span class="weekend-status">{esc(wk["status"])}</span></div>'
            f'<div class="weekend-grid">{"".join(cards)}</div></div>'
        )
    return f'<div class="weekend">{"".join(blocks)}</div>'


def matrix_html(b: dict, lang: str = "ko") -> str:
    M = KOREA["matrix"]
    en = (b.get("lang") or lang) == "en"
    if en:
        head = ["Basis", "Stay", "Region", "Budget", "Access"]
        cap = M["title_en"] + " — " + M["sub_en"]
        note = "As of " + AS_OF + " · sourced official/published figures, not live rates."
    else:
        head = ["기준", "추천 숙소", "지역", "예산", "이동·접근"]
        cap = M["title"] + " — " + M["sub"]
        note = M["note"]
    rows = []
    for r in M["rows"]:
        ps = STAYS_BY_SLUG[r["primary_slug"]]
        alt = STAYS_BY_SLUG.get(r.get("alt_slug") or "")
        alt_txt = (
            f'<span class="matrix-alt">대안: <a href="/stays/{alt["slug"]}/">{esc(alt["name"])}</a></span>' if alt and not en else
            (f'<span class="matrix-alt">Also: <a href="/stays/{alt["slug"]}/">{esc(alt["name"])}</a></span>' if alt else "")
        )
        rows.append(
            "<tr>"
            f'<td class="matrix-key"><b>{esc(r["key_en"] if en else r["key"])}</b><span>{esc(r["who_en"] if en else r["who"])}</span></td>'
            f'<td class="matrix-stay"><a href="/stays/{ps["slug"]}/">{esc(ps["name"])}</a>{alt_txt}</td>'
            f'<td>{esc(r["region_en"] if en else r["region"])}</td>'
            f'<td class="matrix-budget" data-tween>{esc(r["budget_en"] if en else r["budget"])}</td>'
            f'<td class="matrix-move">{esc(r["mobility_en"] if en else r["mobility"])}'
            f'<span class="matrix-note">{esc(r["note_en"] if en else r["note"])}</span></td>'
            "</tr>"
        )
    btn = "Compare all 8 stay cards →" if en else "숙소 비교 카드 8곳 전체 보기 →"
    return (
        f'<div class="matrix-wrap" id="quick-matrix">'
        f'<p class="matrix-caption">{esc(cap)}</p>'
        '<div class="table-scroll"><table class="matrix-table"><thead><tr>'
        + "".join(f"<th>{esc(h)}</th>" for h in head)
        + "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
        f'<p class="table-note">{esc(note)}</p>'
        f'<p class="matrix-more"><a href="/stays/">{esc(btn)}</a></p>'
        '</div>'
    )


def sources_html(b: dict) -> str:
    lis = []
    for it in b.get("items", []):
        note = f'<span class="source-note">{inline(it["note"])}</span>' if it.get("note") else ""
        lis.append(
            f'<li><a href="{attr(it["url"])}" target="_blank" rel="noopener">{esc(it["label"])} ↗</a>{note}</li>'
        )
    return (
        f'<div class="sources"><ul class="source-list">{"".join(lis)}</ul>'
        f'<p class="source-meta">모든 출처는 {esc(AS_OF)}에 확인했습니다.</p></div>'
    )


def dest_attrs(d: dict) -> str:
    kw = (d["name_ko"] + " " + d["name_en"] + " " + d["region"] + " " + d["visa"] + " " + d["season_txt"] + " " + d["plug"] + " " + d["kr_fit_txt"]).lower()
    return (
        f'data-region="{attr(d["region"])}" data-flight="{d["flight_h"]}" '
        f'data-visa-free="{1 if d["visa_free"] else 0}" data-preauth="{1 if d["preauth"] else 0}" '
        f'data-krfit="{d["kr_fit"]}" data-water="{1 if d["water_ok"] else 0}" '
        f'data-budget="{attr(d["budget"])}" data-seasons="{attr(",".join(d["seasons"]))}" data-keywords="{attr(kw)}"'
    )


def filter_widget_html(groups: list[str], scope: str, total: int, lang: str = "ko") -> str:
    rows = []
    for g in groups:
        f = DEST_FILTERS[g]
        chips = "".join(
            f'<button type="button" class="chip{" is-active" if val == "전체" else ""}" data-filter-key="{g}" data-filter-val="{attr(val)}" aria-pressed="{"true" if val == "전체" else "false"}">{esc(label)}</button>'
            for val, label in f["values"]
        )
        rows.append(
            f'<div class="filter-row"><span class="filter-label">{esc(f["label"])}</span>'
            f'<div class="chips" role="group" aria-label="{attr(f["label"])}">{chips}</div></div>'
        )
    count_label = f'<b data-filter-count>{total}</b>개국 표시' if lang == "ko" else f'<b data-filter-count>{total}</b> countries shown'
    return (
        f'<div class="filterbar" data-filter-widget="{scope}">{"".join(rows)}'
        f'<div class="filter-foot"><p class="filter-count" aria-live="polite">{count_label}</p>'
        f'<button type="button" class="filter-reset" data-filter-reset>필터 초기화</button></div></div>'
    )


def destfilter_html(b: dict, lang: str = "ko") -> str:
    groups = b.get("groups") or ["region", "flight", "visa", "budget", "season"]
    cards = []
    for d in DESTINATIONS:
        cards.append(
            f'<article class="dest-card" data-dest-card {dest_attrs(d)}>'
            f'<div class="dest-head"><span class="dest-flag" aria-hidden="true">{d["flag"]}</span><div>'
            f'<h3 class="dest-name">{esc(d["name_ko"])} <small>{esc(d["name_en"])}</small></h3>'
            f'<span class="dest-region">{esc(d["region"])} · {esc(d["flight_txt"])}</span></div></div>'
            f'<dl class="dest-facts">'
            f'<div><dt>입국허가</dt><dd>{esc(d["visa"])}</dd></div>'
            f'<div><dt>전압·콘센트</dt><dd>{esc(d["freq_txt"])} · {esc(d["plug"])} — {esc(d["kr_fit_txt"])}</dd></div>'
            f'<div><dt>예산</dt><dd>{esc(d["budget"])} · {esc(d["budget_txt"])}</dd></div>'
            f'<div><dt>추천 시즌</dt><dd>{esc(d["season_txt"])}</dd></div>'
            f'</dl>'
            f'<a class="dest-link" href="/ko/tools/atlas/#atlas-{d["id"]}">전체 비교표에서 보기 <span aria-hidden="true">→</span></a>'
            f'</article>'
        )
    return (
        f'<div class="destfilter" data-filter-scope="dest">{filter_widget_html(groups, "dest", len(DESTINATIONS), lang)}'
        f'<div class="dest-grid" data-filter-cards="dest">{"".join(cards)}</div>'
        '<p class="filter-empty" data-filter-empty hidden>조건에 맞는 나라가 없어요 — 필터를 하나씩 풀어 보세요.</p></div>'
    )


def atlas_html(b: dict, lang: str = "ko") -> str:
    groups = b.get("groups") or ["krfit", "preauth", "water", "region", "flight"]
    rows = []
    cards = []
    for d in DESTINATIONS:
        attrs = dest_attrs(d)
        kr_cls = {"yes": "ok", "partial": "warn", "no": "no"}[d["kr_fit"]]
        wt_cls = "ok" if d["water_ok"] else "warn"
        pre_txt = "필수" if d["preauth"] else "불필요"
        rows.append(
            f'<tr data-atlas-row {attrs}>'
            f'<th scope="row"><span class="atlas-flag" aria-hidden="true">{d["flag"]}</span>{esc(d["name_ko"])} <small>{esc(d["name_en"])}</small></th>'
            f'<td>{esc(d["region"])}</td>'
            f'<td><span class="yn yn--{kr_cls}">{esc(d["kr_fit_txt"])}</span></td>'
            f'<td>{pre_txt}</td><td><span class="yn yn--{wt_cls}">{esc(d["water_txt"])}</span></td>'
            f'<td>{esc(d["freq_txt"])}</td><td>{esc(d["plug"])}</td><td>{esc(d["visa"])}</td>'
            f'<td>{esc(d["tip"])}</td><td>{esc(d["pay"])}</td>'
            f'</tr>'
        )
        cards.append(
            f'<article class="atlas-card" id="atlas-{d["id"]}" data-atlas-card {attrs}>'
            f'<header class="atlas-card-head"><span class="dest-flag" aria-hidden="true">{d["flag"]}</span><div>'
            f'<h3>{esc(d["name_ko"])} <small>{esc(d["name_en"])}</small></h3>'
            f'<span class="dest-region">{esc(d["region"])} · {esc(d["flight_txt"])}</span></div></header>'
            f'<dl class="atlas-dl">'
            f'<div><dt>한국 2구 그대로?</dt><dd><span class="yn yn--{kr_cls}">{esc(d["kr_fit_txt"])}</span></dd></div>'
            f'<div><dt>전압·주파수</dt><dd>{esc(d["freq_txt"])}</dd></div>'
            f'<div><dt>콘센트</dt><dd>{esc(d["plug"])}</dd></div>'
            f'<div><dt>입국허가</dt><dd>{esc(d["visa"])}</dd></div>'
            f'<div><dt>사전 전자입국</dt><dd>{pre_txt}</dd></div>'
            f'<div><dt>수돗물</dt><dd><span class="yn yn--{wt_cls}">{esc(d["water_txt"])}</span></dd></div>'
            f'<div><dt>팁</dt><dd>{esc(d["tip"])}</dd></div>'
            f'<div><dt>결제·교통</dt><dd>{esc(d["pay"])}</dd></div>'
            f'<div><dt>예산</dt><dd>{esc(d["budget"])} · {esc(d["budget_txt"])}</dd></div>'
            f'</dl><p class="atlas-note">{esc(d["note"])}</p></article>'
        )
    widget = filter_widget_html(groups, "atlas", len(DESTINATIONS), lang)
    return (
        f'<div class="atlas" data-filter-scope="atlas">'
        '<div class="atlas-search"><label class="field"><span>국가·도시·키워드 검색</span>'
        '<input type="search" data-atlas-search placeholder="예: 일본, 유럽, 무비자, G형" aria-label="국가 검색" autocomplete="off"></label></div>'
        f'{widget}'
        '<div class="atlas-table-wrap"><div class="table-scroll"><table class="atlas-table"><thead><tr>'
        '<th>국가</th><th>권역</th><th>한국 2구 그대로?</th><th>사전 전자입국</th><th>수돗물 마셔도?</th>'
        '<th>전압·주파수</th><th>콘센트</th><th>입국허가</th><th>팁</th><th>결제·교통</th>'
        f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div></div>'
        f'<div class="atlas-cards" data-atlas-cards>{"".join(cards)}</div>'
        '<p class="filter-empty" data-filter-empty hidden>조건에 맞는 나라가 없어요 — 검색어나 필터를 바꿔 보세요.</p>'
        '</div>'
    )


def calculators_html(lang: str = "ko") -> str:
    def card(cid, num, title, sub, fields, out_idle, action, formula):
        dis = " disabled" if False else ""
        return (
            f'<section class="calc-card" id="{cid}" data-calc="{cid}">'
            f'<header class="calc-head"><span class="calc-num">{num}</span><div><h3>{title}</h3><p>{sub}</p></div></header>'
            f'<div class="calc-fields">{fields}</div>'
            f'<div class="calc-out" data-out="{cid}" aria-live="polite">'
            f'<span class="calc-verdict calc-verdict--idle">{out_idle}</span>'
            f'<p class="calc-detail">{formula}</p>'
            f'<p class="calc-action">{action}</p></div>'
            f'<div class="calc-foot"><button type="button" class="calc-copy" data-copy="{cid}">결과 복사</button>'
            f'<span class="calc-copy-state" data-copy-state aria-live="polite"></span></div>'
            f'</section>'
        )

    power_fields = (
        '<label class="field"><span>보조배터리 용량 (mAh)</span><input type="number" inputmode="numeric" min="0" step="500" placeholder="예: 20000" data-in="mah" id="pb-mah"></label>'
        '<label class="field"><span>공칭 전압 (V)</span><select data-in="volt" id="pb-volt">'
        '<option value="3.7" selected>3.7V (리튬이온)</option><option value="3.85">3.85V</option><option value="5">5V (표기 기준)</option><option value="custom">직접 입력</option></select></label>'
        '<label class="field" data-custom="volt" hidden><span>전압 직접 입력 (V)</span><input type="number" inputmode="decimal" min="0" step="0.1" placeholder="예: 3.7" data-in="volt-custom" id="pb-volt-custom"></label>'
    )
    liquid_fields = (
        '<label class="field"><span>용기 1개 용량 (ml)</span><input type="number" inputmode="decimal" min="0" step="10" placeholder="예: 120" data-in="ml" id="lq-ml"></label>'
        '<label class="field"><span>용기 개수</span><input type="number" inputmode="numeric" min="1" step="1" value="1" data-in="count" id="lq-count"></label>'
    )
    passport_fields = (
        '<label class="field"><span>출국일</span><input type="date" data-in="depart" id="pp-depart"></label>'
        '<label class="field"><span>여권 만료일</span><input type="date" data-in="expiry" id="pp-expiry"></label>'
    )
    budget_fields = (
        '<label class="field"><span>환율 (1 외화 = ? 원) — 직접 입력</span><input type="number" inputmode="decimal" min="0" step="0.01" placeholder="예: 950" data-in="rate" id="bg-rate"></label>'
        '<label class="field"><span>현지 경비 합계 (외화)</span><input type="number" inputmode="decimal" min="0" step="1" placeholder="예: 800" data-in="amount" id="bg-amount"></label>'
        '<label class="field"><span>여행 일수</span><input type="number" inputmode="numeric" min="1" step="1" value="3" data-in="days" id="bg-days"></label>'
        '<label class="field"><span>인원</span><input type="number" inputmode="numeric" min="1" step="1" value="2" data-in="people" id="bg-people"></label>'
    )
    return (
        '<div class="calc-grid">'
        + card("calc-power", "01", "보조배터리 기내 반입 (Wh)",
               "mAh와 전압을 넣으면 Wh로 바꿔 100Wh·160Wh 기준으로 즉시 판정합니다.", power_fields,
               "용량을 입력하면 바로 판정해요",
               "100Wh 이하: 기내 반입 가능 · 100~160Wh: 항공사 승인 필요(최대 2개) · 160Wh 초과: 반입 금지",
               "Wh = mAh × V ÷ 1,000 · 위탁수하물에는 넣을 수 없어요")
        + card("calc-liquid", "02", "액체·젤 100ml 용기 체크",
               "용기 용량과 개수를 넣으면 기내 반입 가능 여부를 바로 판정합니다.", liquid_fields,
               "용기 용량을 입력하면 바로 판정해요",
               "기내 반입 액체는 용기당 100ml 이하, 1인당 투명 1L 지퍼백 1개예요",
               "용기 자체 용량 기준 — 반만 채워도 150ml 용기는 반입 불가")
        + card("calc-passport", "03", "여권 만료일 판정 (6개월·3개월)",
               "출국일과 여권 만료일을 넣으면 잔여 기간과 판정을 바로 보여줍니다.", passport_fields,
               "출국일과 만료일을 입력하면 바로 판정해요",
               "대부분 6개월 이상을 권장하고, 솅겐 등 일부 국가는 3개월 기준이에요",
               "출국일 기준 잔여 일수로 계산 — 항공사·목적지 규정을 꼭 확인하세요")
        + card("calc-budget", "04", "여행 경비·환율 계산",
               "환율은 실시간이 아니에요. 직접 넣은 환율로만 원화 환산과 1인 1일 경비를 계산합니다.", budget_fields,
               "환율을 직접 입력하면 바로 계산해요",
               "환율은 사용자가 직접 입력한 값 기준이며 실시간 환율이 아닙니다",
               "원화 = 외화 × 환율 · 1인 1일 = 원화 ÷ 인원 ÷ 일수")
        + '</div>'
    )


def packing_html(lang: str = "ko") -> str:
    blocks = []
    for t in TOOLS["packing"]["themes"]:
        items = []
        for it in t["items"]:
            pid = f'{t["id"]}:{it["id"]}'
            reg = '<span class="packing-reg">규정</span>' if it.get("reg") else ""
            src = ""
            if it.get("src"):
                src = f'<details class="packing-src"><summary>공식 출처</summary><p>{esc(it["src"])}</p></details>'
            items.append(
                f'<li class="packing-item" data-pack-item>'
                f'<label class="packing-label"><input type="checkbox" data-pack-id="{attr(pid)}"><span>{esc(it["label"])}</span>{reg}</label>{src}</li>'
            )
        n = len(t["items"])
        blocks.append(
            f'<section class="packing-theme" data-packing-theme="{t["id"]}">'
            f'<header class="packing-head"><div class="packing-title"><span class="packing-emoji" aria-hidden="true">{t["emoji"]}</span>'
            f'<div><h3>{esc(t["name"])}</h3><span class="packing-sub">{esc(t["sub"])}</span></div></div>'
            f'<div class="packing-meter"><div class="packing-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" data-pack-bar><span data-pack-fill></span></div>'
            f'<span class="packing-count" data-pack-count>0 / {n} 완료 · 0%</span></div></header>'
            f'<div class="packing-tools"><label class="packing-toggle"><input type="checkbox" data-pack-hide-done><span>미완료만 보기</span></label>'
            f'<button type="button" class="packing-reset" data-pack-reset>이 테마 초기화</button></div>'
            f'<ul class="packing-list">{"".join(items)}</ul></section>'
        )
    return (
        f'<div class="packing" data-packing>{"".join(blocks)}</div>'
        '<p class="packing-save-note"><b>자동 저장</b> · 체크 상태는 이 브라우저(localStorage)에만 저장돼요 — 다른 기기와 동기화되지 않습니다. '
        '새로고침해도 그대로 남아 있어요.</p>'
    )


def offday_hub_html(lang: str = "ko") -> str:
    od = TOOLS["offday"]
    quick = "".join(
        f'<a class="offday-btn" href="{q["url"]}"><span class="offday-emoji" aria-hidden="true">{q["emoji"]}</span>'
        f'<span class="offday-btn-body"><b>{esc(q["label"])}</b><small>{esc(q["sub"])}</small></span>'
        f'<span class="offday-arrow" aria-hidden="true">→</span></a>'
        for q in od["quick"]
    )
    courses = "".join(
        f'<a class="offday-course" href="{c["url"]}"><span class="offday-course-img">{photo_img(c["img"], "ko")}</span>'
        f'<span class="offday-course-body"><span class="offday-course-theme">{esc(c["theme"])} · {esc(c["meta"])}</span>'
        f'<b>{esc(c["title"])}</b><span>{esc(c["x"])}</span></span></a>'
        for c in od["courses"]
    )
    return (
        f'<section class="offday-hub" id="offday-hub" aria-label="{attr(od["badge"])}">'
        f'<div class="offday-head"><span class="offday-badge">{esc(od["badge"])}</span>'
        f'<h2 class="offday-title">{esc(od["title"])}</h2><p class="offday-sub">{esc(od["sub"])}</p></div>'
        f'<div class="offday-quick">{quick}</div>'
        f'<h3 class="offday-courses-title">주말 코스 3선 — 사진으로 먼저 보기</h3>'
        f'<div class="offday-courses">{courses}</div></section>'
    )


def photocards_html(b: dict, lang: str = "ko") -> str:
    cards = []
    for it in b["items"]:
        im_id = it["img"]
        im = IMAGES[im_id]
        if im.get("illustrative"):
            tag = illustrative_tag(lang)
        else:
            tag = official_tag(im, lang)
        cards.append(
            f'<a class="photo-card" href="{it["url"]}"><span class="photo-card-img">{photo_img(im_id, lang)}{tag}</span>'
            f'<span class="photo-card-body"><span class="photo-card-k">{esc(it["k"])}</span>'
            f'<h3>{esc(it["t"])}</h3><p>{esc(it["x"])}</p>'
            f'<span class="photo-card-cta">{esc(it.get("cta", ""))} <span aria-hidden="true">→</span></span></span></a>'
        )
    return f'<div class="photo-cards">{"".join(cards)}</div>'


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
                im_id = it.get("img") or GUIDE_IMAGES.get(url or "")
                media = card_media(im_id, lang) if im_id else ""
                media_cls = " card--media" if media else ""
                items.append(
                    f'<{tag} class="card{media_cls}"{href}>{media}{eyebrow}<h3 class="card-title">{inline(it["title"])}</h3>'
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
        elif kind == "staycards":
            out.append(staycards_html(b))
        elif kind == "crossbook":
            out.append(crossbook_html(b, lang))
        elif kind == "radar":
            out.append(radar_html(b, lang))
        elif kind == "dday":
            out.append(dday_html(b))
        elif kind == "pending":
            out.append(pending_html(b))
        elif kind == "weekendpicks":
            out.append(weekendpicks_html(b))
        elif kind == "matrix":
            out.append(matrix_html(b, lang))
        elif kind == "sources":
            out.append(sources_html(b))
        elif kind == "destfilter":
            out.append(destfilter_html(b, lang))
        elif kind == "atlas":
            out.append(atlas_html(b, lang))
        elif kind == "calculators":
            out.append(calculators_html(lang))
        elif kind == "packing":
            out.append(packing_html(lang))
        elif kind == "offday_hub":
            out.append(offday_hub_html(lang))
        elif kind == "photocards":
            out.append(photocards_html(b, lang))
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
        {"k": "Disclosure", "t": "Disclosure & ads", "note": "LinkPrice partners, Coupang Partners slot and future ads notice.", "url": "/disclosure/"},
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
        if page.get("hero_facts_title"):
            label = page["hero_facts_title"]
        elif page.get("city_name"):
            label = f'{page["city_name"]} {t["at_a_glance"]}'
        else:
            label = f'{page.get("nav_label", "")} {t["at_a_glance"]}'.strip()
        facts = "".join(
            f'<div class="fact"><dt>{inline(f["k"])}</dt><dd>{inline(f["v"])}'
            + (f'<small>{inline(f["s"])}</small>' if f.get("s") else "")
            + "</dd></div>"
            for f in page["hero_facts"]
        )
        card = f'<aside class="hero-card" aria-label="{attr(label)}"><p class="hero-card-title">{esc(label)}</p><dl class="hero-facts">{facts}</dl></aside>'

    grid_cls = "hero-grid" if card else ""
    badge = f'<span class="offday-badge">{esc(page["hero_badge"])}</span>' if page.get("hero_badge") else ""
    quick = ""
    if page.get("hero_quick"):
        quick = '<div class="hero-quick">' + "".join(
            f'<a class="hero-quick-btn" href="{q["url"]}"><span class="hero-quick-emoji" aria-hidden="true">{q["emoji"]}</span>'
            f'<span class="hero-quick-body"><b>{esc(q["label"])}</b><small>{esc(q["sub"])}</small></span></a>'
            for q in page["hero_quick"]
        ) + "</div>"
    jumps = ""
    if page.get("jump_links"):
        jumps = '<nav class="jump-links" aria-label="바로가기">' + "".join(
            f'<a class="jump-link" href="{j["href"]}">{esc(j["label"])} <span aria-hidden="true">↓</span></a>' for j in page["jump_links"]
        ) + "</nav>"
    inner = (
        f'<div class="hero-main">{badge}'
        f'<p class="eyebrow">{esc(page["eyebrow"])}</p>'
        f'<h1 class="hero-title">{inline(page["h1"])}</h1>{quick}'
        f'<p class="hero-lede">{inline(page["lede"])}</p>'
        f'<div class="hero-meta">{meta_html}</div>{jumps}'
        f"</div>{card}"
    )
    if page.get("hero_image"):
        im_id = page["hero_image"]
        credit = photo_credit(im_id, lang)
        compact = " hero-photo--compact" if (page.get("hero_compact") or page.get("kind") in ("tool", "tool_hub")) else ""
        fig = (
            f'<figure class="hero-photo{compact}">{photo_img(im_id, lang, eager=True)}'
            f'<figcaption class="photo-credit">{esc(credit)}</figcaption></figure>'
        )
        return f'<header class="hero hero--photo">{fig}<div class="hero-body {grid_cls}">{inner}</div></header>'
    return f'<header class="hero {grid_cls}">{inner}</header>'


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
        f'<a href="/disclosure/">{"Read the full disclosure" if lang == "en" else "전체 안내 보기"}</a></p></div>'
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

    if page["kind"] in ("hub", "area_index", "guide") or page["kind"] in V2_ARTICLE_KINDS:
        if page["kind"] in ("hub", "area_index", "guide"):
            area = f'{page["area_label_long"]} — {page["city_name"]}'
            about = {"@type": "Place", "name": page["city_name"]}
        else:
            area = page.get("section_label") or page.get("nav_label") or plain(page["h1"])
            about = page.get("about_std") or {"@type": "Place", "name": page.get("about_name") or plain(page["h1"])}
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
            "about": about,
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
        if page.get("item_list"):
            graph.append({
                "@type": "ItemList",
                "@id": canonical + "#list",
                "name": page.get("item_list_name") or plain(page["h1"]),
                "itemListElement": [
                    {"@type": "ListItem", "position": i + 1, "name": name, "url": SITE_URL + url}
                    for i, (name, url) in enumerate(page["item_list"])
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
            "inLanguage": page.get("lang", "ko"),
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
<link rel="stylesheet" href="/assets/motion.css">
<link rel="alternate" type="application/xml" title="Sitemap" href="/sitemap.xml">
<link rel="alternate" type="application/rss+xml" title="TripGrid RSS" href="/rss.xml">
{jsonld_script(ld)}
<script src="/assets/motion.js" defer></script>
<script src="/assets/tools.js" defer></script>
</head>"""


# --------------------------------------------------------------------------
# Page renderers
# --------------------------------------------------------------------------

def chrome_start(page: dict, cities: dict) -> str:
    lang = page["lang"]
    city = cities[page["city"]] if page.get("city") else None
    vf = " visual-first" if page.get("url") in ("/ko/", "/ko/korea/", "/stays/", "/weekend/") else ""
    parts = ['<body class="lang-%s kind-%s area-%s%s" id="top">' % (lang, page["kind"], page.get("area_key", "site"), vf)]
    parts.append(f'<a class="skip-link" href="#main">{esc(L[lang]["skip"])}</a>')
    parts.append(topbar_html(lang, city["city"] if city else None))
    parts.append(header_html(city, page["kind"], page.get("url"), page.get("lang")))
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
    """TripGrid v3.1 — Korean-first visual home ('/'), miritip-style photo curation.

    Keeps every v2/v3 home block (matrix, radar, dday, weekend, tools, xbox, FAQ) so the
    English SEO pages (/en/seoul/, /en/tokyo/ ...) and the verify checks stay intact.
    """
    lang = "ko"
    L_ACTIVE["aff_note"] = L[lang]["aff_note"]
    L_ACTIVE["lang"] = lang
    page = {
        "kind": "root", "lang": "ko", "url": "/", "title": root["title"], "description": root["description"],
        "updated": LAST_UPDATED, "h1": root["h1"], "faq": root.get("faq", []), "crumbs": [],
    }
    page["jsonld"] = jsonld_for(page, cities, [])
    head = head_html(page)
    chrome = chrome_start(page, cities)
    t = L["ko"]

    seoul, tokyo = cities["seoul"], cities["tokyo"]
    total_pages = len(seoul["all_pages"]) + len(tokyo["all_pages"])

    chips = "".join(
        f'<a class="home-chip" href="{attr(c["url"])}">{esc(c["label"])}</a>'
        for c in root.get("chips", [])
    )
    actions = "".join(
        f'<a class="{"btn-primary" if i == 0 else "btn-ghost"}" href="{attr(a["url"])}">{esc(a["label"])} <span aria-hidden="true">→</span></a>'
        for i, a in enumerate(root["actions"])
    )
    proof = "".join(f"<li>{esc(p)}</li>" for p in root["proof"])

    # --- official hotel photo cards (8 stays) — the first content block after the hero ---
    official_cards = []
    for s in V2_STAYS:
        im_id = STAY_IMAGES[s["slug"]]
        official_cards.append(
            f'<a class="photo-card" href="/stays/{s["slug"]}/">'
            f'<span class="photo-card-img">{photo_img(im_id, "ko")}{official_tag(IMAGES[im_id], "ko")}</span>'
            f'<span class="photo-card-body"><span class="photo-card-k">{esc(s["region"])} · {esc(s["type"])}</span>'
            f'<h3>{esc(s["name"])}</h3>'
            f'<p class="photo-card-price">{esc(stay_price_short(s))}</p>'
            f'<span class="photo-card-cta">숙소 카드 보기 <span aria-hidden="true">→</span></span></span></a>'
        )
    official_grid = '<div class="photo-cards photo-cards--official">' + "".join(official_cards) + "</div>"

    # hero link web (kept from v2/v3)
    nodes = "".join(
        f'<div class="web-node"><span class="n">AREA {a["area"]:02d}</span>'
        f'<span class="t">{esc(a["label_short"])}</span><span class="s">{esc(a["desc"])}</span></div>'
        for a in tokyo["areas"]
    )

    def hub_card(info: dict, key: str) -> str:
        h = root["hubs"][key]
        cls = "hub-card hub-card--seoul" if key == "seoul" else "hub-card hub-card--tokyo"
        links = []
        for k in h["links"]:
            a = area_dict(cities, info["city"], k)
            links.append(f'<li><a href="{a["index_url"]}"><span class="n">{a["area"]:02d}</span><span>{esc(a["label_short"])}</span></a></li>')
        stats = (
            f'<div class="hub-card-stats"><span><b data-tween>{len(info["all_pages"])}</b>페이지</span>'
            f'<span><b data-tween>8</b>영역</span>'
            f'<span><b>{"EN" if info["lang"] == "en" else "KO"}</b>언어</span></div>'
        )
        return (
            f'<article class="{cls}">'
            f'<div class="hub-card-media">{photo_img("hero-" + key, "en" if info["lang"] == "en" else "ko")}</div>'
            f'<div class="hub-card-top"><div class="hub-card-lang">{esc(h["lang_tag"])}</div>'
            f'<h3 class="hub-card-title">{esc(h["title"])}</h3><p class="hub-card-sub">{esc(h["sub"])}</p></div>'
            f'<div class="hub-card-body">{stats}<ul class="hub-card-links">{"".join(links)}</ul>'
            f'<a class="hub-card-cta" href="{info["hub_url"]}">{esc(h["cta"])} <span aria-hidden="true">→</span></a></div></article>'
        )

    method = "".join(
        f'<div class="method-item"><span class="method-num">{m["num"]}</span><h3>{esc(m["title"])}</h3><p>{esc(m["x"])}</p></div>'
        for m in root["method"]["items"]
    )

    korea_card = (
        '<article class="hub-card hub-card--korea">'
        f'<div class="hub-card-media">{photo_img("hero-korea", "ko")}</div>'
        '<div class="hub-card-top"><div class="hub-card-lang">한국어 · 국내 여행</div>'
        '<h3 class="hub-card-title">국내 겨울, 온천·호캉스</h3>'
        '<p class="hub-card-sub">공개 확인된 요금과 일정만으로 국내 겨울 숙소를 고릅니다. 온천·스키·호캉스·키즈·해돋이 가이드 5편과 숙소 카드 8곳.</p></div>'
        '<div class="hub-card-body"><div class="hub-card-stats"><span><b data-tween>8</b>숙소 카드</span><span><b data-tween>5</b>가이드</span><span><b data-tween>3</b>갱신 도구</span></div>'
        '<ul class="hub-card-links">'
        '<li><a href="/ko/korea/"><span class="n">01</span><span>국내 겨울 허브</span></a></li>'
        '<li><a href="/stays/"><span class="n">02</span><span>숙소 비교 카드</span></a></li>'
        '<li><a href="/ko/korea/onsen/"><span class="n">03</span><span>온천 숙소 비교</span></a></li>'
        '<li><a href="/ko/korea/winter-ski/"><span class="n">04</span><span>스키 리조트</span></a></li>'
        '<li><a href="/price-radar/"><span class="n">05</span><span>가격 레이더</span></a></li>'
        '<li><a href="/calendar/"><span class="n">06</span><span>일정 캘린더</span></a></li>'
        '</ul>'
        '<a class="hub-card-cta" href="/ko/korea/">국내 허브 열기 <span aria-hidden="true">→</span></a></div></article>'
    )

    offday = TOOLS["offday"]
    offday_teaser = (
        '<section class="offday-band" id="offday" aria-label="OFF DAY. 주말어때 픽">'
        '<div class="wrap offday-band-in">'
        '<div class="offday-band-copy"><span class="offday-badge">🌿 ' + esc(offday["badge"]) + '</span>'
        '<h2>이번 주말, 3초 만에 정하기</h2>'
        '<p>OFF DAY.에서 온 주말 나들이 5개 바로가기 + 주말 코스·숙소 카드. 이번·다음 주말 추천, 겨울 온천·호캉스, 설 연휴 D-day까지 한 번에.</p>'
        '<div class="offday-band-actions"><a class="offday-band-cta" href="/weekend/">OFF DAY. 주말어때 허브 열기 <span aria-hidden="true">→</span></a>'
        '<a class="offday-band-ghost" href="/ko/tools/atlas/">16개국 전압·입국 표</a>'
        '<a class="offday-band-ghost" href="/ko/tools/calculators/">기내반입 계산기</a></div></div>'
        f'<a class="offday-band-thumb" href="/weekend/" aria-label="OFF DAY. 주말어때 픽">{photo_img("card-weekend", "ko")}</a>'
        '</div></section>'
    )

    photo_dest = photocards_html({"items": [
        {"img": "card-tokyo", "k": "도쿄 · 한국어", "t": "도쿄 24페이지 가이드", "x": "최적 시기·숙소·호텔 비교·나리타·하네다 교통·투어·eSIM·면세.", "url": "/ko/tokyo/", "cta": "도쿄 가이드"},
        {"img": "card-korea", "k": "국내 겨울 · 한국어", "t": "온천·스키·호캉스·해돋이", "x": "가이드 5편 + 숙소 비교 카드 8곳 + 주중·주말 가격 레이더.", "url": "/ko/korea/", "cta": "국내 허브"},
        {"img": "card-weekend", "k": "OFF DAY. 주말어때", "t": "이번 주말 나들이", "x": "주말 코스·숙소 카드 6선, 설 연휴 D-day, 7곳 제휴 교차 비교.", "url": "/weekend/", "cta": "주말어때 픽"},
        {"img": "card-seoul", "k": "Seoul · English", "t": "서울 24페이지 가이드", "x": "Best time, stay areas, hotels, Incheon transfers, tours, eSIM, 3–5 day plans.", "url": "/en/seoul/", "cta": "Seoul guide (EN)"},
    ]}, "ko")

    tool_cards = "".join(
        f'<a class="tool-card" href="{c["url"]}"><span class="tool-card-img">{photo_img(c["img"], "ko")}</span>'
        f'<span class="tool-card-body"><span class="card-eyebrow">{esc(c["eyebrow"])}</span>'
        f'<h3 class="tool-card-title">{esc(c["title"])}</h3><p class="tool-card-text">{esc(c["x"])}</p>'
        f'<span class="card-cta">{esc(c["cta"])} <span aria-hidden="true">→</span></span></span></a>'
        for c in TOOL_CARDS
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
            f'<div class="home-area-col"><h3><span class="n">{a_ko["area"]:02d}</span>{esc(a_ko["label_short"])} / {esc(a_en["label_short"])}</h3>'
            f'<ul>{"".join(lis)}</ul></div>'
        )

    faq = faq_html(page)
    root_cross = (
        '<section class="xbox" aria-label="도시를 고르고 시작하기">'
        '<div class="xbox-head"><div><span class="eyebrow">Start planning</span><h2 class="xbox-title">도시를 고르고 시작하기</h2></div>'
        '<p class="xbox-sub">국내·도쿄는 한국어로, 서울은 영어로 같은 8개 영역 구조를 이어 갑니다.</p></div>'
        '<div class="xbox-grid">'
        f'<a class="xbox-item" href="{tokyo["hub_url"]}"><span class="xbox-k">한국어 · 도쿄</span><span class="xbox-t">도쿄 여행 가이드 24페이지</span><span class="xbox-note">최적 시기, 숙소 지역, 호텔, 나리타·하네다 교통, 투어, eSIM·면세, 3·4·5일 일정.</span><span class="xbox-arrow" aria-hidden="true">→</span></a>'
        '<a class="xbox-item" href="/ko/korea/"><span class="xbox-k">한국어 · 국내</span><span class="xbox-t">국내 겨울·온천·호캉스</span><span class="xbox-note">온천·스키·호캉스·키즈·해돋이 가이드 5편, 공식 사진 숙소 카드 8곳, 가격 레이더·일정 캘린더.</span><span class="xbox-arrow" aria-hidden="true">→</span></a>'
        '<a class="xbox-item" href="/weekend/"><span class="xbox-k">OFF DAY. 주말어때</span><span class="xbox-t">이번 주말 나들이 허브</span><span class="xbox-note">주말 코스·숙소 카드 6선, 바로가기 5개, 7곳 제휴 교차 비교.</span><span class="xbox-arrow" aria-hidden="true">→</span></a>'
        '<a class="xbox-item" href="/ko/tools/"><span class="xbox-k">여행 도구 · 한국어</span><span class="xbox-t">16개국 비교표 · 계산기 4종 · 짐싸기</span><span class="xbox-note">전압·입국·수질 3초 비교표, 보조배터리·액체·여권·경비 계산기, 체크리스트.</span><span class="xbox-arrow" aria-hidden="true">→</span></a>'
        f'<a class="xbox-item" href="{seoul["hub_url"]}"><span class="xbox-k">English · 서울</span><span class="xbox-t">Seoul travel guide (EN)</span><span class="xbox-note">Best time, neighbourhoods, hotels, Incheon transfers, tours, eSIM, 3–5 day plans.</span><span class="xbox-arrow" aria-hidden="true">→</span></a>'
        '<a class="xbox-item" href="/en/"><span class="xbox-k">EN English hub</span><span class="xbox-t">All English guides</span><span class="xbox-note">Seoul guide in English, plus price radar, calendar and weekend picks.</span><span class="xbox-arrow" aria-hidden="true">→</span></a>'
        '</div></section>'
    )
    hero_img_alt = img_alt("hero-home", "ko")
    return (
        f"{head}\n{chrome}\n"
        '<main id="main" class="home-main">\n'
        '<section class="home-hero home-hero--ko">'
        f'<img class="home-hero-bg" src="/assets/images/hero-home.webp" alt="{attr(hero_img_alt)}" width="1400" height="788" loading="eager" fetchpriority="high" decoding="async">'
        '<span class="home-hero-shade" aria-hidden="true"></span>'
        '<div class="wrap home-hero-in">'
        '<div class="home-hero-copy">'
        '<div class="home-hero-top">'
        f'<p class="home-kicker">{esc(root["kicker"])}</p>'
        '<a class="home-en-btn" href="/en/" hreflang="en">EN English <span aria-hidden="true">→</span></a>'
        '</div>'
        f'<h1 class="home-title">{esc(root["h1"])}</h1>'
        f'<p class="home-lede">{esc(root["lede"])}</p>'
        f'<nav class="home-chips" aria-label="빠른 이동">{chips}</nav>'
        f'<div class="home-actions">{actions}</div>'
        f'<ul class="home-proof">{proof}</ul>'
        f'<p class="photo-credit photo-credit--hero">{esc(photo_credit("hero-home", "ko"))}</p>'
        '</div>'
        f'<aside class="home-panel" aria-label="8-area site map"><p class="home-panel-title"><span>{esc(root["panel_title"])}</span><span>{total_pages} pages</span></p>'
        f'<div class="web-map">{nodes}</div>'
        '<div class="web-legend"><span><b>1</b> 대표 도메인 · 서브도메인 없음</span><span><b>8</b> 영역 × 2 도시</span><span><b>0</b> 가짜 별점</span></div></aside>'
        "</div></section>\n"
        '<div class="wrap"><div class="disclosure-strip home-disclosure"><span class="tag">광고/제휴 링크</span><span>일부 링크는 제휴 링크입니다. 예약 시 추가 비용 없이 수수료를 받을 수 있으며, 가짜 별점은 만들지 않습니다. <a href="/disclosure/">제휴·광고 안내</a></span></div></div>\n'
        f'<section class="home-section home-section--official" id="official-stays"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">공식 사진으로 먼저 보기</p><h2>이번 겨울 국내 숙소 8곳</h2></div>'
        f'<p>각 숙소 공식 홈페이지에 공개된 사진입니다(출처는 <a href="/assets/images/sources.json">sources.json</a>). <a href="/stays/">숙소 비교 카드 전체 →</a></p></div>'
        f'{official_grid}</div></section>\n'
        f'{offday_teaser}\n'
        f'<section class="home-section" id="photo-dest"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">사진으로 먼저 보기 · Photo guide</p><h2>어디로 갈까 — 사진으로 먼저 고르기</h2></div>'
        f'<p>지역 카드는 Pexels 라이선스 실사 사진이고, 숙소 카드는 각 숙소 공식 홈페이지 사진입니다. <a href="/assets/images/sources.json">sources.json</a> · <a href="/weekend/">OFF DAY. 주말어때 →</a></p></div>'
        f'{photo_dest}</div></section>\n'
        f'<section class="home-section" id="tools"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">여행 준비 3초 도구 · Tools</p><h2>출발 전 폰으로 꺼내 쓰는 도구 3종</h2></div>'
        f'<p>비교표·계산기·체크리스트는 로그인 없이 브라우저에서 바로 작동합니다. <a href="/ko/tools/">도구 허브 →</a></p></div>'
        f'<div class="tool-grid">{tool_cards}</div></div></section>\n'
        f'<section class="home-section" id="destfilter"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">목적지 3초 비교 · When &amp; Where</p><h2>어디로 갈지, 칩 하나로 3초 만에 거르기</h2></div>'
        f'<p>권역·비행시간·무비자·예산·추천 시즌을 누르면 카드가 바로 걸러집니다. <a href="/ko/tools/atlas/">16개국 전압·입국 표 →</a></p></div>'
        f'{destfilter_html({"groups": ["region", "flight", "visa", "budget", "season"]}, "ko")}</div></section>\n'
        f'<section class="home-section home-section--matrix" id="quick-matrix"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">10초 비교 · Companion · Budget · Mobility</p><h2>동행·예산·이동으로 10초 만에 고르기</h2></div>'
        f'<p>동행·예산·이동을 고르면 어울리는 숙소 카드로 바로 이어집니다. 확인된 값만 숫자로 적었습니다.</p></div>'
        f'{matrix_html({"lang": "ko"}, "ko")}</div></section>\n'
        f'<section class="home-section" id="radar"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">가격 레이더 · Weekday vs Saturday</p><h2>수요일과 토요일, 1박 요금 차이</h2></div>'
        f'<p>같은 조건(성인 2명·1실·1박·세금 포함)으로 2027-01-06(수)·2027-01-09(토) 입실 요금. 확인한 값만 숫자로 적었습니다. <a href="/price-radar/">전체 레이더 →</a></p></div>'
        f'{radar_html({"limit": 3}, "ko")}</div></section>\n'
        f'<section class="home-section" id="dday"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">일정 캘린더 · D-day</p><h2>놓치면 아쉬운 일정</h2></div>'
        f'<p>2026년 12월~2027년 5월 공식 발표로 확인된 연휴·시즌만. <a href="/calendar/">전체 캘린더 →</a></p></div>'
        f'{dday_html({"limit": 5, "upcoming": True})}</div></section>\n'
        f'<section class="home-section" id="weekend"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">주말 추천 · Weekend picks</p><h2>이번 주말 · 다음 주말</h2></div>'
        f'<p>매주 월요일 갱신합니다. <a href="/weekend/">주말 추천 전체 →</a></p></div>'
        f'{weekendpicks_html({"which": "both"})}</div></section>\n'
        f'<section class="home-section" id="hubs"><div class="wrap">'
        f'<div class="section-head"><div><p class="eyebrow">{esc(root["hubs_section"]["eyebrow"])}</p><h2>{esc(root["hubs_section"]["title"])}</h2></div>'
        f'<p>{esc(root["hubs_section"]["sub"])}</p></div>'
        f'<div class="hub-cards hub-cards--3">{hub_card(seoul, "seoul")}{hub_card(tokyo, "tokyo")}{korea_card}</div></div></section>\n'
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
        f'{footer_html(cities, "ko")}\n</body>\n</html>\n'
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
        prio = {
            "root": "1.0", "lang_hub": "0.9", "hub": "0.9", "korea_hub": "0.9", "tool_hub": "0.8",
            "area_index": "0.8", "stay_index": "0.8", "tool": "0.8",
            "guide": "0.7", "korea_guide": "0.7", "stay": "0.7", "policy": "0.3",
        }.get(p["kind"], "0.5")
        freq = "weekly" if p["kind"] in ("root", "hub", "area_index", "lang_hub", "korea_hub", "stay_index", "tool", "tool_hub") else "monthly"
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
        "# RSS feed: " + SITE_URL + "/rss.xml\n"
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


def llms_txt(cities: dict, policies: list[dict], v2_pages: list[dict] | None = None) -> str:
    lines: list[str] = []
    lines += [
        f"# {SITE_NAME}",
        "",
        "> Honest, human-edited travel comparison guides: **Seoul in English** (for international visitors), "
        "**Tokyo in Korean** (for Korean travellers) and **Korea winter stays in Korean** — onsen, ski resorts, "
        "hotelcations, family stays and sunrise trips. One root domain, no subdomains, no invented live prices.",
        "",
        f"- Site: {SITE_URL}/",
        f"- Last updated: {LAST_UPDATED}",
        "- Languages: English (Seoul) · 한국어 (Tokyo, Korea winter stays)",
        "- Contact: " + SITE["contact_email"],
        "",
        "## How to use this site",
        "",
        "- Each city is organised into the same 8 areas: Overview → Where to Stay → Hotel Comparison Guides → "
        "Airport Transfer & Transit → Tours, Passes & Day Trips → eSIM, WiFi & Money → 3/4/5-Day Itineraries → Pre-Trip & FAQ.",
        "- Korean domestic travel has its own hub: /ko/korea/ with 5 theme guides, 8 stay comparison cards (/stays/), "
        "a weekday-vs-weekend price radar (/price-radar/), a D-day calendar (/calendar/) and weekend picks (/weekend/).",
        "- Every guide page carries breadcrumbs, a 'Quick answer' box, comparison tables and an FAQ block marked up with FAQPage JSON-LD.",
        "- Every guide cross-links to the next planning step (stay → transit → eSIM → tours → itinerary).",
        "",
        "## Data principles (please cite these when quoting TripGrid)",
        "",
        "- We do **not** show live hotel or ticket prices. Prices are either checked official/published figures with a checked date, "
        "or marked '가격 확인 전 · 예약처 확인' (check the booking site). We never invent a number.",
        "- We do **not** publish star ratings, review counts or aggregateRating markup. There are no fake reviews on this site.",
        "- Korean stay cards are **research-based comparisons, not visit reviews** (label: 공식 안내 및 예약 조건 대조 조사 · 미방문).",
        "- Affiliate links are disclosed on every page and use rel=\"sponsored nofollow noopener\". "
        "A commission never changes which option we recommend. Coupang Partners (쿠팡 파트너스) notice: "
        + AFF.get("disclosure_phrase_ko", ""),
        "- Fares, opening hours and entry rules change. Always confirm with the official operator before paying.",
        "",
        "## Start here",
        "",
        f"- [Seoul travel guide (English)]({SITE_URL}/en/seoul/): best time to visit, where to stay, hotels, Incheon airport transfer, tours, eSIM, itineraries.",
        f"- [도쿄 여행 가이드 (한국어)]({SITE_URL}/ko/tokyo/): 최적 시기, 숙소 지역, 호텔 비교, 나리타·하네다 교통, 투어, eSIM·면세, 3·4·5일 일정.",
        f"- [국내 겨울·온천·호캉스 허브 (한국어)]({SITE_URL}/ko/korea/): 온천·스키·호캉스·아이 동반·해돋이 가이드 5편과 숙소 비교 카드 8곳.",
        f"- [OFF DAY. 주말어때 픽 (한국어)]({SITE_URL}/weekend/): 이번·다음 주말 추천 6선, 주말 코스 3선, 바로가기 5개, 7곳 제휴 교차 비교.",
        f"- [여행 도구 허브 (한국어)]({SITE_URL}/ko/tools/): 목적지 3초 비교 필터와 비교표·계산기·체크리스트.",
        f"- [16개국 전압·콘센트·입국허가 3초 비교표]({SITE_URL}/ko/tools/atlas/): 한국 2구 그대로 꽂힘? 사전 전자입국 필수? 수돗물 마셔도 됨? 질문 필터.",
        f"- [여행 계산기 4종]({SITE_URL}/ko/tools/calculators/): 보조배터리 Wh, 액체 100ml, 여권 만료일, 경비·환율 — 즉시 판정·해야 할 일·결과 복사.",
        f"- [짐 싸기 체크리스트]({SITE_URL}/ko/tools/packing/): 일본·유럽·동남아·국내 겨울 53개 항목, localStorage 자동 저장, 미완료만 보기, 공식 출처 패널.",
        f"- [한국어 허브]({SITE_URL}/ko/) · [English hub]({SITE_URL}/en/)",
        f"- [가격 레이더]({SITE_URL}/price-radar/) · [일정 캘린더]({SITE_URL}/calendar/) · [주말 추천]({SITE_URL}/weekend/) · [숙소 비교 카드]({SITE_URL}/stays/)",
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
    if v2_pages:
        groups = [
            ("국내 겨울 여행·여행 도구 — 허브와 도구", ("korea_hub", "stay_index", "tool_hub", "tool")),
            ("국내 겨울 여행 — 테마 가이드", ("korea_guide",)),
            ("국내 겨울 여행 — 숙소 비교 카드", ("stay",)),
            ("Language hubs", ("lang_hub",)),
        ]
        for heading, kinds in groups:
            picked = [pg for pg in v2_pages if pg["kind"] in kinds]
            if not picked:
                continue
            lines.append(f"## {heading}")
            lines.append("")
            for pg in sorted(picked, key=lambda x: x["url"]):
                lines.append(f"- [{plain(pg['h1'])}]({SITE_URL}{pg['url']}): {plain(pg['description'])}")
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
        f"- [rss.xml]({SITE_URL}/rss.xml) — every page, newest first",
        "",
    ]
    return "\n".join(lines)


def rss_xml(pages: list[dict]) -> str:
    """RSS 2.0 feed of every indexable page — daily distribution and crawler discovery."""
    def x(s: str) -> str:
        return html.escape(str(s), quote=False)

    ordered = sorted(pages, key=lambda p: (p.get("updated", LAST_UPDATED), p["url"]), reverse=True)
    items = []
    for p in ordered:
        if p["url"] == "/404.html":
            continue
        dt = parse_iso(p.get("updated", LAST_UPDATED))
        pub = _format_datetime(datetime(dt.year, dt.month, dt.day, 9, 0, 0, tzinfo=_timezone.utc))
        title = p.get("title") or p.get("h1") or p["url"]
        if SITE_NAME not in title:
            title = f"{title} | {SITE_NAME}"
        cat = p.get("nav_label") or p.get("kind", "")
        items.append(
            "    <item>\n"
            f"      <title>{x(title)}</title>\n"
            f"      <link>{x(SITE_URL + p['url'])}</link>\n"
            f"      <guid isPermaLink=\"true\">{x(SITE_URL + p['url'])}</guid>\n"
            f"      <pubDate>{x(pub)}</pubDate>\n"
            f"      <category>{x(cat)}</category>\n"
            f"      <description>{x(plain(p.get('description', '')))}</description>\n"
            "    </item>"
        )
    build_dt = parse_iso(LAST_UPDATED)
    last_build = _format_datetime(datetime(build_dt.year, build_dt.month, build_dt.day, 9, 0, 0, tzinfo=_timezone.utc))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        f"    <title>{x(SITE_NAME)} — Travel comparisons RSS</title>\n"
        f"    <link>{x(SITE_URL)}/</link>\n"
        f"    <atom:link href=\"{x(SITE_URL)}/rss.xml\" rel=\"self\" type=\"application/rss+xml\" />\n"
        "    <description>Honest travel comparisons — Seoul (EN), Tokyo (KO) and Korea winter stays (KO). No invented live prices, no fake ratings.</description>\n"
        "    <language>ko</language>\n"
        f"    <lastBuildDate>{x(last_build)}</lastBuildDate>\n"
        f"    <generator>TripGrid build.py</generator>\n"
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )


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
        "\n"
        "/rss.xml\n"
        "  Content-Type: application/rss+xml; charset=utf-8\n"
        "  Cache-Control: public, max-age=1800, must-revalidate\n"
    )


def redirects_file() -> str:
    return (
        "# Cloudflare Pages redirects (single root domain — no subdomains)\n"
        "# v2: /en/ and /ko/ are real language hubs now (no redirect).\n"
        "/seoul /en/seoul/ 301\n"
        "/tokyo /ko/tokyo/ 301\n"
        "/korea /ko/korea/ 301\n"
        "/en/seoul /en/seoul/ 301\n"
        "/ko/tokyo /ko/tokyo/ 301\n"
        "/en/seoul/where-to-stay /en/seoul/where-to-stay/ 301\n"
        "/en/seoul/hotels /en/seoul/hotels/budget/ 301\n"
        "/en/seoul/itineraries /en/seoul/itineraries/3-days/ 301\n"
        "/ko/tokyo/where-to-stay /ko/tokyo/where-to-stay/ 301\n"
        "/ko/tokyo/hotels /ko/tokyo/hotels/budget/ 301\n"
        "/ko/tokyo/itineraries /ko/tokyo/itineraries/3-days/ 301\n"
        "/affiliate-disclosure /disclosure/ 301\n"
        "/affiliate-disclosure/ /disclosure/ 301\n"
        "/llms /llms.txt 200\n"
        "/sitemap /sitemap.xml 200\n"
        "/rss /rss.xml 200\n"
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


ALL6 = ["agoda", "expedia", "yanolja", "myrealtrip", "klook", "kkday"]


def _crumb(c_label, url=None):
    return (c_label, url)


CR_KO = [("홈", "/"), ("한국어", "/ko/")]
CR_KOREA = CR_KO + [("국내 겨울 여행", "/ko/korea/")]


def build_stay_page(stay: dict) -> dict:
    related = [GUIDES_BY_KEY[k] for k in stay.get("guides", []) if k in GUIDES_BY_KEY]
    price_label = price_status_label(stay["price_status"])
    xitems = [{"k": "숙소 카드", "t": "국내 겨울 숙소 8곳 비교 카드", "note": "온천·스키·호캉스·키즈·해돋이 숙소 모음.", "url": "/stays/"}]
    for g in related[:1]:
        xitems.append({"k": "테마 가이드", "t": g["nav_label"], "note": plain(g["description"])[:80] + "…", "url": g["url"]})
    xitems.append({"k": "가격 레이더", "t": "수요일 vs 토요일 1박 요금", "note": "2027-01-06(수) · 01-09(토) 같은 조건 비교.", "url": "/price-radar/"})
    sections = [
        {"t": "qa", "title": "한 줄 결론", "x": stay["summary"] + " " + stay["why"][0]},
        {"t": "h2", "id": "glance", "x": "한눈에"},
        {"t": "factgrid", "items": stay["facts"]},
        {"t": "h2", "id": "price", "x": "요금 메모"},
        {"t": "callout", "tone": "info", "title": price_label, "x": stay["price_memo"] + " — " + stay["price_note"]},
        {"t": "h2", "id": "fit", "x": "누구에게 맞나"},
        {"t": "ul", "items": stay["why"]},
        {"t": "h3", "x": "맞지 않는 경우"},
        {"t": "ul", "items": stay["not_for"]},
        {"t": "h2", "id": "check", "x": "예약 전 확인 포인트"},
        {"t": "checklist", "items": stay["checkpoints"]},
        {"t": "h2", "id": "sources", "x": "공식 안내 · 출처"},
        {"t": "sources", "items": stay["sources"]},
        {"t": "h2", "id": "book", "x": "예약처 교차 비교"},
        {"t": "crossbook", "query": stay["booking_query"], "title": stay["name"] + " — 예약처 7곳에서 교차 비교",
         "x": "제휴 예약처 7곳(쿠팡 트래블 포함)으로 이동합니다. 쿠팡 트래블 버튼 아래에는 공정위 고지 문구가 함께 표시됩니다.", "partners": ALL6},
        {"t": "callout", "tone": "warn", "title": "미방문 · 조사 안내",
         "x": "이 카드는 공식 안내 및 예약 조건 대조 조사이며 직접 방문한 후기가 아닙니다. 요금·운영시간은 예약 시점에 달라질 수 있습니다."},
        {"t": "xbox", "kicker": "이어서 보기", "title": "관련 가이드와 도구", "sub": "비교 카드에서 가이드·가격·일정으로 이어집니다.", "items": xitems},
    ]
    faq = [
        {"q": f"{stay['name']}은 어디에 있나요?", "a": f"{stay['address']} ({stay['region']} · {stay['type']}). 전화 {stay['phone']}."},
        {"q": "요금은 얼마인가요?", "a": f"{stay['price_memo']} {stay['price_note']}"},
        {"q": "누구에게 맞나요?", "a": " ".join(stay["why"][:2]) + " 반대로 " + stay["not_for"][0]},
        {"q": "현장 방문 후기인가요?", "a": "아니요. 공식 안내와 예약 조건을 대조 조사한 비교 카드입니다(미방문). 방문 후기나 별점은 넣지 않습니다."},
    ]
    return {
        "kind": "stay",
        "lang": "ko",
        "url": f"/stays/{stay['slug']}/",
        "hero_image": STAY_IMAGES[stay["slug"]],
        "nav_label": stay["name"],
        "title": f"{stay['name']} 숙소 비교 카드: {stay['region']} {stay['type']} | TripGrid",
        "description": (stay["summary"] + " 공식 안내 대조 조사 · 미방문. " + stay["price_memo"])[:300],
        "eyebrow": f"숙소 비교 카드 · {stay['region']} · {stay['type']}",
        "h1": stay["name"],
        "lede": stay["summary"] + " 공식 안내 및 예약 조건 대조 조사 · 미방문.",
        "reading_min": 4,
        "hero_facts": [
            {"k": "지역", "v": stay["region_long"]},
            {"k": "유형", "v": stay["type"]},
            {"k": "공개 요금", "v": stay_price_short(stay)},
            {"k": "기준일", "v": AS_OF},
        ],
        "hero_facts_title": f"{stay['name']} 한눈에",
        "section_label": f"국내 겨울 여행 — {stay['name']} 숙소 비교 카드",
        "about_std": {"@type": "LodgingBusiness", "name": stay["name"], "address": {"@type": "PostalAddress", "streetAddress": stay["address"], "addressCountry": "KR"}},
        "updated": AS_OF,
        "crumbs": CR_KOREA + [("숙소 비교 카드", "/stays/"), (stay["name"], None)],
        "sections": sections,
        "faq": faq,
    }


def build_tools_pages() -> list[dict]:
    """v3: /ko/tools/ hub + atlas + calculators + packing (kind tool_hub / tool)."""
    out: list[dict] = []
    tools_as_of = TOOLS["as_of"]
    cr_hub = CR_KO + [("여행 도구", None)]
    cr_tool = lambda label: CR_KO + [("여행 도구", "/ko/tools/"), (label, None)]

    shared_xbox = lambda kicker, title, sub, items: {"t": "xbox", "kicker": kicker, "title": title, "sub": sub, "items": items}

    hub = {
        "kind": "tool_hub", "lang": "ko", "url": "/ko/tools/", "nav_label": "여행 도구",
        "title": "여행 도구 — 16개국 전압·입국 비교표, 계산기 4종, 짐 싸기 체크리스트 | TripGrid",
        "description": "출발 전 폰으로 꺼내 쓰는 여행 도구 3종: 16개국 전압·콘센트·입국허가·수질 3초 비교표, 보조배터리 Wh·액체 100ml·여권·경비 계산기 4종, 일본·유럽·동남아·국내 겨울 짐 싸기 체크리스트. 로그인 없이 브라우저에서 바로 작동합니다.",
        "eyebrow": "여행 도구 · 3초 비교",
        "h1": "출발 전 3초 도구 — 비교표, 계산기, 체크리스트",
        "lede": "출발 전 궁금한 건 세 가지입니다 — '한국 플러그 그대로 꽂히나?', '보조배터리 기내 반입 되나?', '짐 뭐 챙기지?'. 로그인 없이 브라우저에서 바로 쓰는 도구 3종과 16개국 목적지 필터를 모았습니다.",
        "reading_min": 4,
        "hero_facts": [
            {"k": "비교표", "v": "16개국 · 전압·콘센트·입국허가·수질"},
            {"k": "계산기", "v": "4종 (보조배터리·액체·여권·경비)"},
            {"k": "체크리스트", "v": "4개 테마 · 53개 항목 · 자동 저장"},
            {"k": "로그인", "v": "없음 · 브라우저에서 바로"},
        ],
        "hero_facts_title": "여행 도구 3종 한눈에",
        "section_label": "여행 도구 — 허브",
        "about_name": "여행 준비 도구",
        "updated": tools_as_of,
        "crumbs": cr_hub,
        "jump_links": [
            {"label": "목적지 3초 비교", "href": "#destfilter"},
            {"label": "여행 도구 3종", "href": "#tools"},
            {"label": "주말어때", "href": "#weekend"},
            {"label": "제휴 7곳 비교", "href": "#book"},
        ],
        "item_list": [
            ("16개국 전압·입국 비교표", "/ko/tools/atlas/"),
            ("기내반입·액체·여권·경비 계산기", "/ko/tools/calculators/"),
            ("짐 싸기 체크리스트", "/ko/tools/packing/"),
            ("OFF DAY. 주말어때 픽", "/weekend/"),
        ],
        "item_list_name": "TripGrid 여행 도구",
        "sections": [
            {"t": "qa", "title": "한 줄 결론", "x": "**전압·입국허가·수돗물**은 16개국 비교표에서 질문으로 거르고, **보조배터리·액체·여권·경비**는 계산기에 숫자만 넣으면 즉시 판정, **짐**은 4개 테마 체크리스트로 챙기세요. 전부 로그인 없이 브라우저에서 작동합니다."},
            {"t": "h2", "id": "destfilter", "x": "목적지 3초 비교 — 칩 하나로 거르기"},
            {"t": "p", "x": "권역·비행시간·무비자·예산·추천 시즌을 누르면 16개국 카드가 바로 걸러집니다. 마음에 드는 나라를 누르면 전압·콘센트·입국허가까지 한 번에 보여줍니다."},
            {"t": "destfilter", "groups": ["region", "flight", "visa", "budget", "season"]},
            {"t": "h2", "id": "tools", "x": "여행 도구 3종"},
            {"t": "cards", "cols": 3, "items": TOOL_CARDS},
            {"t": "h2", "id": "why", "x": "이 도구들이 믿을 수 있는 이유"},
            {"t": "ul", "items": [
                "**가짜 가격·가짜 별점을 넣지 않습니다** — 계산 결과는 입력한 숫자와 공개된 공식 기준으로만 산출합니다.",
                "**공식 출처를 붙였습니다** — 인천공항·외교부 해외안전여행·국토교통부·관세청 안내를 근거로 적었습니다.",
                "**로그인·설치가 없습니다** — 브라우저에서 바로 열리고, 체크리스트는 이 기기(localStorage)에만 저장됩니다.",
                "**환율은 직접 입력합니다** — 실시간 환율을 아는 척하지 않습니다.",
            ]},
            {"t": "callout", "tone": "info", "title": "확인일 2026-12-28", "x": "입국허가·보조배터리 규정은 바뀔 수 있습니다. 출국 전 외교부 해외안전여행(0404.go.kr)과 항공사 공지를 다시 확인하세요."},
            {"t": "h2", "id": "weekend", "x": "OFF DAY. 주말어때 — 이번 주말 나들이"},
            {"t": "photocards", "items": [
                {"img": "card-weekend", "k": "OFF DAY. 주말어때 픽", "t": "이번 주말 나들이 허브", "x": "주말 코스·숙소 카드 6선, 바로가기 5개, 7곳 제휴 교차 비교.", "url": "/weekend/", "cta": "주말어때 열기"},
                {"img": "card-korea", "k": "국내 겨울", "t": "온천·스키·호캉스", "x": "가이드 5편 + 숙소 카드 8곳 + 주중·주말 가격 레이더.", "url": "/ko/korea/", "cta": "국내 허브"},
            ]},
            {"t": "h2", "id": "book", "x": "제휴 예약처 7곳 교차 비교"},
            {"t": "crossbook", "query": "해외여행 숙소 항공", "title": "숙소·항공을 예약처 7곳에서 교차 비교", "x": "LinkPrice 6곳(아고다·익스피디아·야놀자·마이리얼트립·클룩·KKday)과 쿠팡 트래블에서 바로 확인합니다.", "partners": ALL6},
            shared_xbox("이어서 보기", "여행 도구와 가이드", "도구에서 가이드로 이어집니다.", [
                {"k": "3초 비교표", "t": "16개국 전압·콘센트·입국허가", "note": "한국 2구 그대로? 사전 전자입국? 수돗물?", "url": "/ko/tools/atlas/"},
                {"k": "계산기 4종", "t": "보조배터리 Wh·액체·여권·경비", "note": "즉시 판정 + 해야 할 일 + 결과 복사", "url": "/ko/tools/calculators/"},
                {"k": "체크리스트", "t": "일본·유럽·동남아·국내 겨울", "note": "체크하면 자동 저장 · 미완료만 보기", "url": "/ko/tools/packing/"},
                {"k": "OFF DAY. 주말어때", "t": "주말어때 픽", "note": "이번 주말 나들이 5개 바로가기", "url": "/weekend/"},
                {"k": "국내 겨울", "t": "온천·호캉스·스키 허브", "note": "가이드 5편 + 숙소 카드 8곳", "url": "/ko/korea/"},
                {"k": "도쿄 가이드", "t": "도쿄 여행 가이드", "note": "숙소·교통·투어·eSIM·일정", "url": "/ko/tokyo/"},
            ]),
        ],
        "faq": [
            {"q": "여행 도구는 로그인이 필요한가요?", "a": "아니요. 모든 도구는 로그인·설치 없이 브라우저에서 바로 작동합니다. 체크리스트만 이 기기의 localStorage에 저장됩니다."},
            {"q": "계산기 결과가 실시간 가격·환율인가요?", "a": "아니요. 계산기는 사용자가 넣은 숫자와 공개된 공식 기준(100Wh·160Wh, 100ml·1L, 여권 6개월·3개월)으로만 판정합니다. 환율도 사용자가 직접 입력한 값만 씁니다."},
            {"q": "정보는 언제 확인했나요?", "a": "전압·콘센트·입국허가·수질 정보는 2026-12-28에 공개 자료를 대조해 정리했습니다. 입국 규정은 출국 전 외교부 해외안전여행에서 다시 확인하세요."},
            {"q": "주말 나들이는 어디서 보나요?", "a": "OFF DAY. 주말어때 픽(/weekend/)에서 이번·다음 주말 추천, 겨울 온천·호캉스, 설 연휴 D-day, 도구 바로가기를 한 번에 볼 수 있습니다."},
        ],
    }
    out.append(hub)

    # ---------------- atlas ----------------
    atlas = {
        "kind": "tool", "lang": "ko", "url": "/ko/tools/atlas/", "nav_label": "16개국 비교표",
        "title": "16개국 전압·콘센트·입국허가·수질 3초 비교표 (2026) | TripGrid",
        "description": "일본·대만·홍콩·중국·베트남·태국·싱가포르·말레이시아·프랑스·영국·스위스·체코·미국·캐나다·호주·UAE 16개국의 전압·콘센트·입국허가·사전 전자입국·팁·수돗물·결제를 질문 필터로 바로 거르는 3초 비교표.",
        "eyebrow": "여행 도구 · 3초 비교표",
        "h1": "16개국 전압·콘센트·입국허가 3초 비교표",
        "lede": "한국 2구 플러그가 그대로 꽂히는 나라인지, 사전 전자입국(ETA·ESTA·eTA)이 필수인지, 수돗물을 마셔도 되는지 — 16개국을 질문으로 바로 거릅니다. 입국허가는 대한민국 여권 소지자 기준 일반 정보이며 확인일은 2026-12-28입니다.",
        "reading_min": 5,
        "hero_facts": [
            {"k": "비교 국가", "v": "16개국 · 5개 권역"},
            {"k": "질문 필터", "v": "한국 2구 · 전자입국 · 수돗물 · 권역 · 비행시간"},
            {"k": "입국 기준", "v": "대한민국 여권 소지자 일반 정보"},
            {"k": "확인일", "v": "2026-12-28"},
        ],
        "hero_facts_title": "16개국 비교표 한눈에",
        "section_label": "여행 도구 — 16개국 전압·입국 비교표",
        "about_name": "해외여행 국가별 여행 조건",
        "updated": tools_as_of,
        "crumbs": cr_tool("16개국 비교표"),
        "jump_links": [
            {"label": "16개국 비교표", "href": "#table"},
            {"label": "알아두면 좋은 3가지", "href": "#tips"},
            {"label": "공식 출처", "href": "#sources"},
        ],
        "item_list": [(d["name_ko"], f"/ko/tools/atlas/#atlas-{d['id']}") for d in DESTINATIONS],
        "item_list_name": "16개국 전압·입국허가 비교",
        "sections": [
            {"t": "qa", "title": "한 줄 결론", "x": "**한국 2구 그대로 꽂힘**은 프랑스·스위스·체코·베트남 4개국(중국·태국은 일부 호환), **사전 전자입국 필수**는 영국(ETA)·미국(ESTA)·캐나다(eTA)·호주(ETA) 4개국, **수돗물 마셔도 됨**은 10개국입니다. 아래 질문 칩으로 바로 거르세요."},
            {"t": "h2", "id": "table", "x": "질문으로 거르는 16개국 비교표"},
            {"t": "atlas", "groups": ["krfit", "preauth", "water", "region", "flight"]},
            {"t": "callout", "tone": "warn", "title": "입국허가는 바뀔 수 있습니다", "x": "중국 무비자 30일 시범은 2026-12-31까지로 안내돼 있고, 태국 무비자 기간은 2025-05 조정 이력이 있습니다. 출국 전 외교부 해외안전여행(0404.go.kr)과 대사관 공지를 꼭 확인하세요."},
            {"t": "h2", "id": "tips", "x": "알아두면 좋은 3가지"},
            {"t": "ul", "items": [
                "**110V 국가(일본·대만·미국·캐나다)** — 변환 플러그만으로는 부족합니다. 220V 기기는 강압기도 필요해요.",
                "**G형 국가(홍콩·싱가포르·말레이시아·영국·UAE)** — 영국식 3핀 변환 플러그가 필요합니다.",
                "**수돗물** — '음용 가능' 표시도 지역·배관에 따라 다를 수 있고, '직접 음용 비권장' 국가는 생수·정수기가 안전합니다.",
            ]},
            {"t": "h2", "id": "sources", "x": "공식 출처"},
            {"t": "sources", "items": TOOLS["atlas"]["sources"]},
            {"t": "callout", "tone": "info", "title": "정리 기준", "x": TOOLS["atlas"]["note"]},
            {"t": "h2", "id": "book", "x": "제휴 예약처 7곳 교차 비교"},
            {"t": "crossbook", "query": "해외여행 숙소 항공", "title": "항공·숙소를 예약처 7곳에서 교차 비교", "x": "LinkPrice 6곳(아고다·익스피디아·야놀자·마이리얼트립·클룩·KKday)과 쿠팡 트래블에서 바로 확인합니다.", "partners": ALL6},
            shared_xbox("이어서 보기", "여행 준비 도구와 주말", "비교표에서 계산기·체크리스트·주말로 이어집니다.", [
                {"k": "계산기 4종", "t": "보조배터리 Wh·액체·여권·경비", "note": "즉시 판정 + 해야 할 일 + 결과 복사", "url": "/ko/tools/calculators/"},
                {"k": "체크리스트", "t": "일본·유럽·동남아·국내 겨울", "note": "체크하면 자동 저장 · 미공식 출처 패널", "url": "/ko/tools/packing/"},
                {"k": "OFF DAY. 주말어때", "t": "주말어때 픽", "note": "이번 주말 나들이 5개 바로가기", "url": "/weekend/"},
                {"k": "국내 겨울", "t": "온천·호캉스·스키 허브", "note": "가이드 5편 + 숙소 카드 8곳", "url": "/ko/korea/"},
                {"k": "도쿄 가이드", "t": "도쿄 여행 가이드", "note": "숙소·교통·투어·eSIM·일정", "url": "/ko/tokyo/"},
                {"k": "도구 허브", "t": "여행 도구 3종", "note": "비교표·계산기·체크리스트", "url": "/ko/tools/"},
            ]),
        ],
        "faq": [
            {"q": "한국 2구 플러그가 그대로 꽂히는 나라는?", "a": "프랑스·스위스·체코·베트남 4개국입니다(C·F형 호환). 중국·태국은 C형이 일부만 있어 변환 플러그를 권장하고, 나머지 10개국은 변환 플러그가 필요합니다. 110V 국가는 강압기도 챙기세요."},
            {"q": "사전 전자입국(ETA·ESTA·eTA)이 필요한 나라는?", "a": "영국 ETA, 미국 ESTA, 캐나다 eTA, 호주 ETA 4개국입니다. 모두 출국 전 온라인 신청·승인이 필요합니다."},
            {"q": "수돗물을 마셔도 되는 나라는?", "a": "일본·홍콩·싱가포르·프랑스·영국·스위스·체코·미국·캐나다·호주 10개국입니다. 대만·중국·베트남·태국·말레이시아·UAE는 직접 음용을 권장하지 않습니다."},
            {"q": "무비자 체류 기간이 바뀔 수 있나요?", "a": "네. 중국 무비자 30일 시범은 2026-12-31까지로 안내돼 있고 태국은 2025-05 조정 이력이 있습니다. 출국 전 외교부 해외안전여행에서 확인하세요."},
        ],
    }
    out.append(atlas)

    # ---------------- calculators ----------------
    calc = {
        "kind": "tool", "lang": "ko", "url": "/ko/tools/calculators/", "nav_label": "여행 계산기 4종",
        "title": "기내반입 계산기 — 보조배터리 Wh·액체 100ml·여권 만료·여행 경비 | TripGrid",
        "description": "보조배터리 mAh를 Wh로 바꿔 100Wh·160Wh 기준으로 판정, 액체 100ml 용기·1L 지퍼백 체크, 여권 만료일 6개월·3개월 판정, 여행 경비·환율 계산기. 숫자만 넣으면 즉시 통과/주의/반입불가 판정과 해야 할 일, 결과 복사까지.",
        "eyebrow": "여행 도구 · 계산기 4종",
        "h1": "여행 계산기 4종 — 숫자만 넣으면 바로 판정",
        "lede": "보조배터리 mAh를 Wh로 바꿔 100Wh·160Wh 기준으로 판정하고, 액체 100ml 용기·1L 지퍼백, 여권 만료일 6개월·3개월 기준, 여행 경비·환율까지 — 로그인 없이 브라우저에서 바로 계산하고 결과를 복사하세요. 환율은 실시간이 아니라 직접 입력한 값으로만 계산합니다.",
        "reading_min": 4,
        "hero_facts": [
            {"k": "계산기", "v": "4종 (보조배터리·액체·여권·경비)"},
            {"k": "로그인", "v": "불필요 · 브라우저에서 바로"},
            {"k": "환율", "v": "사용자가 직접 입력 (실시간 아님)"},
            {"k": "기준", "v": "인천공항·항공사 일반 기준"},
        ],
        "hero_facts_title": "계산기 4종 한눈에",
        "section_label": "여행 도구 — 기내반입·여권·경비 계산기",
        "about_name": "여행 준비 계산기",
        "updated": tools_as_of,
        "crumbs": cr_tool("여행 계산기 4종"),
        "jump_links": [
            {"label": "보조배터리 Wh", "href": "#calc-power"},
            {"label": "액체 100ml", "href": "#calc-liquid"},
            {"label": "여권 만료일", "href": "#calc-passport"},
            {"label": "경비·환율", "href": "#calc-budget"},
        ],
        "sections": [
            {"t": "qa", "title": "한 줄 결론", "x": "보조배터리는 공칭 전압 3.7V 기준 **20,000mAh = 74Wh**로 100Wh 이하(기내 반입 가능)입니다. **27,000mAh(약 100Wh)**가 100Wh 이하 상한이고, **100~160Wh는 항공사 승인**이 필요하며 160Wh 초과는 반입 금지입니다. 액체는 **용기당 100ml 이하 · 1인 1L 지퍼백 1개**입니다."},
            {"t": "h2", "id": "calc", "x": "계산기 4종"},
            {"t": "calculators"},
            {"t": "h2", "id": "rules", "x": "판정 기준"},
            {"t": "ul", "items": [
                "**보조배터리** — 100Wh 이하: 기내 반입 가능(위탁 불가) · 100~160Wh: 항공사 승인 시 최대 2개 · 160Wh 초과: 반입 금지. 2025-03-01부터 국내 항공사는 단자 절연과 좌석 위 선반 보관 금지(좌석 앞 포켓·몸에 지참)를 적용합니다.",
                "**액체** — 용기당 100ml 이하, 투명 1L 지퍼백 1인 1개. 용기 자체 용량 기준이라 반만 채운 150ml 용기도 반입 불가입니다.",
                "**여권** — 출국일 기준 6개월 이상 잔여를 권장합니다. 솅겐 등 일부 국가는 3개월 기준에 발급 10년 이내 조건이 붙습니다.",
                "**경비·환율** — 직접 입력한 환율로만 계산하는 참고용 도구입니다. 실제 카드 환율·수수료와 다를 수 있습니다.",
            ]},
            {"t": "callout", "tone": "info", "title": "실시간 환율·가격이 아닙니다", "x": "환율은 사용자가 직접 입력하고, 계산 결과는 입력값 기준 참고용입니다. 예약 가격·잔여 객실은 예약처 사이트에서 확인하세요."},
            {"t": "h2", "id": "sources", "x": "공식 출처"},
            {"t": "sources", "items": [
                {"label": "인천국제공항 — 여객 안내(기내 반입 제한 품목·보안검색)", "url": "https://www.airport.kr/", "note": "액체류 100ml 용기·1L 지퍼백 1개, 보조배터리 기내 반입 일반 안내."},
                {"label": "국토교통부 — 항공 보안·위험물 안내", "url": "https://www.molit.go.kr/", "note": "리튬이온 보조배터리(100Wh·160Wh) 등 위험물 반입 기준."},
                {"label": "외교부 해외안전여행 — 여권 유효기간·입국 규정", "url": "https://www.0404.go.kr/", "note": "여권 잔여 유효기간(6개월·3개월)과 국가별 입국 요건."},
                {"label": "대한항공 — 수하물 안내", "url": "https://www.koreanair.com/", "note": "보조배터리 단자 절연·보관 위치 등 항공사별 기내 규정은 탑승 전 공지 확인."},
            ]},
            {"t": "h2", "id": "book", "x": "제휴 예약처 7곳 교차 비교"},
            {"t": "crossbook", "query": "해외여행 항공 숙소", "title": "항공·숙소를 예약처 7곳에서 교차 비교", "x": "LinkPrice 6곳(아고다·익스피디아·야놀자·마이리얼트립·클룩·KKday)과 쿠팡 트래블에서 바로 확인합니다.", "partners": ALL6},
            shared_xbox("이어서 보기", "여행 준비 도구와 주말", "계산기에서 비교표·체크리스트·주말로 이어집니다.", [
                {"k": "3초 비교표", "t": "16개국 전압·콘센트·입국허가", "note": "한국 2구 그대로? 사전 전자입국? 수돗물?", "url": "/ko/tools/atlas/"},
                {"k": "체크리스트", "t": "일본·유럽·동남아·국내 겨울", "note": "체크하면 자동 저장 · 미완료만 보기", "url": "/ko/tools/packing/"},
                {"k": "OFF DAY. 주말어때", "t": "주말어때 픽", "note": "이번 주말 나들이 5개 바로가기", "url": "/weekend/"},
                {"k": "국내 겨울", "t": "온천·호캉스·스키 허브", "note": "가이드 5편 + 숙소 카드 8곳", "url": "/ko/korea/"},
                {"k": "도쿄 가이드", "t": "도쿄 여행 가이드", "note": "숙소·교통·투어·eSIM·일정", "url": "/ko/tokyo/"},
                {"k": "도구 허브", "t": "여행 도구 3종", "note": "비교표·계산기·체크리스트", "url": "/ko/tools/"},
            ]),
        ],
        "faq": [
            {"q": "보조배터리 20,000mAh는 몇 Wh인가요?", "a": "공칭 전압 3.7V 기준 20,000 × 3.7 ÷ 1,000 = 74Wh로 100Wh 이하입니다. 기내 반입은 가능하지만 위탁수하물에는 넣을 수 없습니다."},
            {"q": "100Wh를 넘으면 반입이 안 되나요?", "a": "100~160Wh는 항공사 승인을 받으면 최대 2개까지 기내 반입이 가능합니다. 160Wh를 넘으면 반입이 금지됩니다."},
            {"q": "액체 100ml는 용기 기준인가요, 내용물 기준인가요?", "a": "용기 자체 용량 기준입니다. 150ml 용기에 반만 담아도 반입이 불가합니다. 투명 1L 지퍼백 1인 1개에 담아야 합니다."},
            {"q": "환율은 실시간인가요?", "a": "아니요. 환율은 사용자가 직접 입력한 값으로만 계산합니다. 실제 카드사 환율·수수료와 다를 수 있어요."},
        ],
    }
    out.append(calc)

    # ---------------- packing ----------------
    pack = {
        "kind": "tool", "lang": "ko", "url": "/ko/tools/packing/", "nav_label": "짐 싸기 체크리스트",
        "title": "짐 싸기 체크리스트 — 일본·유럽·동남아·국내 겨울 (자동 저장) | TripGrid",
        "description": "일본·유럽·동남아·국내 겨울 4개 테마 짐 싸기 체크리스트 53개 항목. 체크하면 브라우저에 자동 저장되고 새로고침해도 유지, 미완료만 보기·진행률 바·규정 항목 공식 출처 패널 포함.",
        "eyebrow": "여행 도구 · 짐 싸기 체크리스트",
        "h1": "짐 싸기 체크리스트 4종 — 체크하면 자동 저장",
        "lede": "일본·유럽·동남아·국내 겨울 4개 테마. 체크한 내용은 이 브라우저(localStorage)에 자동 저장돼 새로고침해도 그대로 남습니다. 미완료만 보기와 진행률 바, 규정 항목의 공식 출처 패널까지 들어 있습니다.",
        "reading_min": 4,
        "hero_facts": [
            {"k": "테마", "v": "4종 (일본·유럽·동남아·국내 겨울)"},
            {"k": "항목", "v": "53개 체크 항목"},
            {"k": "저장", "v": "브라우저 localStorage 자동 저장"},
            {"k": "규정 출처", "v": "인천공항·외교부·국토부·관세청·항공사"},
        ],
        "hero_facts_title": "체크리스트 한눈에",
        "section_label": "여행 도구 — 짐 싸기 체크리스트",
        "about_name": "여행 짐 싸기 체크리스트",
        "updated": tools_as_of,
        "crumbs": cr_tool("짐 싸기 체크리스트"),
        "jump_links": [
            {"label": "일본\u00b7유럽\u00b7동남아\u00b7국내 겨울 체크리스트", "href": "#packing"},
            {"label": "규정 항목 공식 출처", "href": "#sources"},
        ],
        "sections": [
            {"t": "qa", "title": "한 줄 결론", "x": "체크리스트는 테마별로 따로 저장됩니다. **'미완료만 보기'**를 켜면 남은 항목만 보이고, 규정 항목에는 인천공항·외교부·국토교통부·관세청·항공사 공식 출처가 붙어 있습니다."},
            {"t": "h2", "id": "packing", "x": "테마별 짐 싸기 체크리스트"},
            {"t": "packing"},
            {"t": "h2", "id": "sources", "x": "규정 항목 공식 출처"},
            {"t": "sources", "items": TOOLS["packing"]["sources"]},
            {"t": "callout", "tone": "warn", "title": "항공사별 기내 규정이 다릅니다", "x": "보조배터리·액체 규정은 항공사와 공항에서 바뀔 수 있습니다. 탑승 전 항공사 공지와 인천공항 안내를 다시 확인하세요."},
            {"t": "h2", "id": "book", "x": "제휴 예약처 7곳 교차 비교"},
            {"t": "crossbook", "query": "해외여행 준비물", "title": "숙소·투어를 예약처 7곳에서 교차 비교", "x": "LinkPrice 6곳(아고다·익스피디아·야놀자·마이리얼트립·클룩·KKday)과 쿠팡 트래블에서 바로 확인합니다.", "partners": ALL6},
            shared_xbox("이어서 보기", "여행 준비 도구와 주말", "체크리스트에서 계산기·비교표·주말로 이어집니다.", [
                {"k": "계산기 4종", "t": "보조배터리 Wh·액체·여권·경비", "note": "즉시 판정 + 해야 할 일 + 결과 복사", "url": "/ko/tools/calculators/"},
                {"k": "3초 비교표", "t": "16개국 전압·콘센트·입국허가", "note": "한국 2구 그대로? 사전 전자입국? 수돗물?", "url": "/ko/tools/atlas/"},
                {"k": "OFF DAY. 주말어때", "t": "주말어때 픽", "note": "이번 주말 나들이 5개 바로가기", "url": "/weekend/"},
                {"k": "국내 겨울", "t": "온천·호캉스·스키 허브", "note": "가이드 5편 + 숙소 카드 8곳", "url": "/ko/korea/"},
                {"k": "도쿄 가이드", "t": "도쿄 여행 가이드", "note": "숙소·교통·투어·eSIM·일정", "url": "/ko/tokyo/"},
                {"k": "도구 허브", "t": "여행 도구 3종", "note": "비교표·계산기·체크리스트", "url": "/ko/tools/"},
            ]),
        ],
        "faq": [
            {"q": "체크한 내용이 저장되나요?", "a": "네. 이 브라우저의 localStorage에 테마별로 자동 저장돼 새로고침해도 유지됩니다. 다른 기기와는 동기화되지 않습니다."},
            {"q": "'미완료만 보기'는 어떻게 쓰나요?", "a": "테마별 '미완료만 보기'를 켜면 이미 체크한 항목을 숨기고 남은 항목만 보여줍니다. 진행률 바와 개수도 같이 줄어듭니다."},
            {"q": "규정 항목의 출처는 어디인가요?", "a": "인천국제공항, 외교부 해외안전여행, 국토교통부, 관세청, 대한항공 공식 안내를 기준으로 적었습니다. 항공사별 세부 규정은 탑승 전 공지를 확인하세요."},
            {"q": "체크리스트를 초기화하려면?", "a": "테마별 '이 테마 초기화' 버튼을 누르면 그 테마의 체크만 지워집니다."},
        ],
    }
    out.append(pack)
    return out


def official_photocards_block() -> list[dict]:
    """8 official hotel photo cards for the Korean hubs (/ko/, /ko/korea/)."""
    items = []
    for s in V2_STAYS:
        items.append({
            "img": STAY_IMAGES[s["slug"]],
            "k": f'{s["region"]} · {s["type"]}',
            "t": s["name"],
            "x": stay_price_short(s),
            "url": f'/stays/{s["slug"]}/',
            "cta": "숙소 카드 보기",
        })
    return items


def build_v2_pages(cities: dict) -> list[dict]:
    out: list[dict] = []

    # language hubs
    ko = dict(V2_PAGES["ko_hub"])
    ko.update({"kind": "lang_hub", "lang": "ko", "updated": AS_OF, "crumbs": [("홈", "/"), ("한국어", None)],
               "item_list": [("국내 겨울·온천·호캉스", "/ko/korea/"), ("도쿄 여행 가이드", "/ko/tokyo/"),
                             ("가격 레이더", "/price-radar/"), ("일정 캘린더", "/calendar/"), ("주말 추천", "/weekend/")],
               "item_list_name": "TripGrid 한국어 허브 페이지"})
    ko["hero_compact"] = True
    ko["sections"] = [{"t": "h2", "id": "official-stays", "x": "공식 사진으로 먼저 보기 — 국내 숙소 8곳"},
                      {"t": "photocards", "items": official_photocards_block()}] + list(ko["sections"])
    out.append(ko)
    en = dict(V2_PAGES["en_hub"])
    en.update({"kind": "lang_hub", "lang": "en", "updated": AS_OF, "crumbs": [("Home", "/"), ("English", None)],
               "item_list": [("Seoul travel guide", "/en/seoul/"), ("Korea winter stays", "/ko/korea/"),
                             ("Price radar", "/price-radar/"), ("Calendar", "/calendar/"), ("Weekend picks", "/weekend/")],
               "item_list_name": "TripGrid English hub pages"})
    out.append(en)

    # korea hub
    kh = dict(V2_PAGES["korea_hub"])
    kh.update({"kind": "korea_hub", "lang": "ko", "updated": AS_OF, "crumbs": CR_KO + [("국내 겨울 여행", None)],
               "item_list": [("국내 겨울·온천·호캉스 허브", "/ko/korea/"), ("숙소 비교 카드", "/stays/")]
                            + [(g["nav_label"], g["url"]) for g in V2_GUIDES]
                            + [(s["name"], f"/stays/{s['slug']}/") for s in V2_STAYS],
               "item_list_name": "국내 겨울 여행 가이드·숙소"})
    kh["hero_compact"] = True
    kh["sections"] = [
        {"t": "h2", "id": "official-stays", "x": "공식 사진으로 먼저 보기 — 국내 겨울 숙소 8곳"},
        {"t": "photocards", "items": official_photocards_block()},
    ] + list(kh["sections"])
    out.append(kh)

    # guides
    for g in V2_GUIDES:
        pg = dict(g)
        pg.update({"kind": "korea_guide", "lang": "ko", "updated": AS_OF,
                   "crumbs": CR_KOREA + [(g["nav_label"], None)]})
        out.append(pg)

    # stays index
    si = dict(V2_PAGES["stays_index"])
    si.update({"kind": "stay_index", "lang": "ko", "updated": AS_OF,
               "crumbs": CR_KOREA + [("숙소 비교 카드", None)],
               "item_list": [(s["name"], f"/stays/{s['slug']}/") for s in V2_STAYS],
               "item_list_name": "국내 겨울 숙소 비교 카드 8곳"})
    si["hero_compact"] = True
    sec = list(si["sections"])
    _i = next(j for j, b in enumerate(sec) if b.get("t") == "staycards")
    _h2 = sec[_i - 1] if _i > 0 and sec[_i - 1].get("t") == "h2" else None
    _rest = [b for j, b in enumerate(sec) if j != _i and not (_h2 is not None and j == _i - 1)]
    si["sections"] = ([_h2] if _h2 else []) + [sec[_i]] + _rest
    out.append(si)

    # stays
    for st in V2_STAYS:
        out.append(build_stay_page(st))

    # tools (radar / calendar / weekend)
    for key, cr_label in (("radar_page", "가격 레이더"), ("calendar_page", "일정 캘린더"), ("weekend_page", "OFF DAY. 주말어때 픽")):
        pg = dict(V2_PAGES[key])
        pg.update({"kind": "tool", "lang": "ko", "updated": AS_OF,
                   "crumbs": CR_KOREA + [(cr_label, None)]})
        if key == "weekend_page":
            pg["hero_badge"] = TOOLS["offday"]["badge"]
            pg["hero_compact"] = True
            pg["hero_quick"] = TOOLS["offday"]["quick"]
            pg["sections"] = [{"t": "offday_hub"}] + list(pg["sections"])
        out.append(pg)
    # v3 tools: /ko/tools/ hub + atlas + calculators + packing
    out.extend(build_tools_pages())
    return out


def build():
    pages, cities, areas_by_city, root, policies = load_data()

    # root + policy pseudo pages
    root_page = {"kind": "root", "lang": "ko", "url": "/", "title": root["title"], "description": root["description"],
                 "updated": LAST_UPDATED, "h1": root["h1"], "faq": root.get("faq", []), "crumbs": [], "nav_label": "홈"}
    policy_pages = []
    for p in policies["pages"]:
        pg = dict(p)
        pg.setdefault("kind", "policy")
        pg.setdefault("lang", "en")
        pg.setdefault("updated", LAST_UPDATED)
        policy_pages.append(pg)

    # v2 Korean domestic pages
    v2_pages = build_v2_pages(cities)

    # crumbs (v1 pages)
    for p in pages + policy_pages:
        p["crumbs"] = build_crumbs(p, cities)

    all_pages = [root_page] + pages + policy_pages + v2_pages
    for p in all_pages:
        if p.get("url") in HUB_IMAGES:
            p["hero_image"] = HUB_IMAGES[p["url"]]
        elif p.get("url") in GUIDE_IMAGES:
            p["hero_image"] = GUIDE_IMAGES[p["url"]]

    # clean dist
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    for p in all_pages:
        html_out = render_root(root, cities) if p["kind"] == "root" else render_content_page(p, cities)
        out = out_path_for(p["url"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html_out, encoding="utf-8")

    # 404
    (DIST / "404.html").write_text(render_404(cities), encoding="utf-8")

    # infra
    urls = [p["url"] for p in all_pages]
    (DIST / "sitemap.xml").write_text(sitemap_xml(all_pages, urls), encoding="utf-8")
    (DIST / "robots.txt").write_text(robots_txt(), encoding="utf-8")
    (DIST / "llms.txt").write_text(llms_txt(cities, policy_pages, v2_pages), encoding="utf-8")
    (DIST / "rss.xml").write_text(rss_xml(all_pages), encoding="utf-8")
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
    print(f"[build]   policies: {len(policy_pages)} | root: 1 | v2 Korean pages: {len(v2_pages)}")
    print(f"[build]   llms.txt, robots.txt, sitemap.xml, rss.xml, _headers, _redirects")


# --------------------------------------------------------------------------
# site_architecture.md (internal-link web, generated from the real build)
# --------------------------------------------------------------------------

ARTICLE_RE = re.compile(r"<article class=\"article prose\">(.*?)</article>", re.S)
HREF_RE = re.compile(r'href="(/[^"#]*)(?:#[^"]*)?"')


def architecture_md(all_pages: list[dict], cities: dict) -> str:
    lines: list[str] = []
    total = len([p for p in all_pages if p["url"] != "/404.html"])
    v2 = [p for p in all_pages if p["kind"] in V2_ARTICLE_KINDS]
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
        "/ko/                           한국어 허브 (국내 + 도쿄)",
        "/en/                           English hub (Seoul + Korea inbound preview)",
        "/ko/korea/                     국내 겨울·온천·호캉스 허브",
        "/ko/korea/{onsen,winter-ski,hotelcation,family,sunrise}/   테마 가이드 5편",
        "/stays/ + /stays/{slug}/      숙소 비교 카드 8곳",
        "/price-radar/                 주중 vs 주말 가격 레이더 (2027-01-06 vs 01-09)",
        "/calendar/                    2026-12 ~ 2027-05 일정·예약 D-day 캘린더",
        "/weekend/                     이번 주말·다음 주말 추천",
        "/about/ /disclosure/ /terms/ /privacy/   정책 4페이지 (/affiliate-disclosure/ → /disclosure/ 301)",
        "/404.html                      Not found (noindex, excluded from sitemap)",
        "/sitemap.xml · /robots.txt · /llms.txt · /rss.xml · /_headers · /_redirects",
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
    lines.append(f"| Root + policies |  |  | `/`, `/about/`, `/disclosure/`, `/terms/`, `/privacy/` |  | 5 |")
    lines.append(f"| v2 Korean domestic (korea hub, 5 guides, stays index, 8 stays, radar, calendar, weekend, /ko/, /en/) |  |  |  |  | **{len(v2)}** |")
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

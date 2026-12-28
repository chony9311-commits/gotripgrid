#!/usr/bin/env python3
"""TripGrid v3 — real photo fetcher / optimizer.

Downloads the Pexels photos listed in MANIFEST (Pexels License — free for
commercial use, no attribution required, no AI-generated images), centre-crops
them to the slot ratio, resizes, and writes WebP files into assets/images/
together with assets/images/sources.json (source URL, author, license, alt).

Usage:
    python3 fetch_images.py            # downloads from images.pexels.com, then writes assets/images/
    python3 fetch_images.py --local    # reuse raw downloads already in ../_tg_img/
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "assets" / "images"
CACHE = ROOT.parent / "_tg_img"
UA = {"User-Agent": "Mozilla/5.0 (TripGrid image fetch)"}
FETCHED_ON = "2026-12-28"
LICENSE = "Pexels License"
LICENSE_URL = "https://www.pexels.com/license/"

# id, pexels photo id, output w x h, webp quality, crop focus (0 top .. 1 bottom), alt, subject, author, page, illustrative
MANIFEST = [
    # ---- hero banners (1400px class) ----
    dict(id="hero-home", px=41206344, w=1400, h=788, q=80, focus=0.5,
         alt="서울 한강과 롯데월드타워 야경", subject="Seoul skyline and Lotte World Tower at night",
         author="MH Jeong", page="https://www.pexels.com/photo/seoul-skyline-and-lotte-world-tower-at-night-41206344/", alt_en="Seoul Han River and Lotte World Tower skyline at night"),
    dict(id="hero-seoul", px=38073501, w=1400, h=788, q=80, focus=0.55,
         alt="푸른 하늘 아래 경복궁 근정전", subject="Gyeongbokgung Palace in Seoul",
         author="vignesh srivatsav", page="https://www.pexels.com/photo/gyeongbokgung-palace-in-seoul-south-korea-38073501/", alt_en="Gyeongbokgung Palace under a blue sky, Seoul"),
    dict(id="hero-tokyo", px=37849754, w=1400, h=788, q=80, focus=0.5,
         alt="노을 진 도쿄 타워와 도심", subject="Tokyo Tower skyline at sunset",
         author="Iban Lopez Luna", page="https://www.pexels.com/photo/stunning-tokyo-skyline-at-sunset-37849754/", alt_en="Tokyo Tower and the city skyline at sunset"),
    dict(id="hero-korea", px=35351491, w=1400, h=788, q=80, focus=0.55,
         alt="강원도 겨울 설경", subject="Serene winter landscape in Gangwon-do, Korea",
         author="Christopher Hiew", page="https://www.pexels.com/photo/serene-winter-landscape-in-gangwon-do-korea-35351491/", alt_en="Snow-covered winter forest in Gangwon-do, Korea"),
    dict(id="hero-ko", px=31046939, w=1400, h=700, q=80, focus=0.5,
         alt="눈 내린 온천 마을", subject="Historic Japanese onsen town in winter",
         author="家豪 陳", page="https://www.pexels.com/photo/historic-japanese-onsen-town-in-winter-wonderland-31046939/", alt_en="Snowy historic onsen town"),
    dict(id="hero-en", px=18495179, w=1400, h=700, q=80, focus=0.5,
         alt="서울 도심 야경", subject="Seoul at night",
         author="Gije Cho", page="https://www.pexels.com/photo/seoul-at-night-18495179/", alt_en="Seoul city skyline at night"),
    dict(id="hero-atlas", px=7009479, w=1400, h=788, q=80, focus=0.5,
         alt="세계 지도와 여권, 동전", subject="World map, passport and coins flat lay",
         author="Tima Miroshnichenko", page="https://www.pexels.com/photo/coins-on-a-map-with-passport-7009479/", alt_en="World map, passport and coins flat lay"),
    dict(id="hero-calculators", px=16827968, w=1400, h=788, q=80, focus=0.5,
         alt="여행 경비를 계산하는 계산기와 지폐", subject="Calculator and banknotes for trip cost",
         author="Саша Алалыкин", page="https://www.pexels.com/photo/car-keys-and-canculator-on-the-photo-of-money-calculate-the-cost-of-a-car-trip-16827968/", alt_en="Calculator and banknotes for travel budget"),
    dict(id="hero-packing", px=8212231, w=1400, h=788, q=80, focus=0.5,
         alt="짐을 싼 캐리어와 여행용품", subject="Packed suitcase top view",
         author="Kindel Media", page="https://www.pexels.com/photo/photo-of-a-packed-suitcase-8212231/", alt_en="Packed suitcase with travel essentials"),
    dict(id="hero-weekend", px=35171803, w=1400, h=700, q=80, focus=0.5,
         alt="설악산 겨울 능선", subject="Seoraksan mountains in winter",
         author="정규송 Nui MALAMA", page="https://www.pexels.com/photo/serene-winter-landscape-of-seoraksan-mountains-35171803/", alt_en="Seoraksan mountain ridge in winter"),
    dict(id="hero-stays", px=15443936, w=1400, h=700, q=80, focus=0.5,
         alt="겨울 산과 소나무", subject="Winter mountain and pine trees",
         author="정규송 Nui MALAMA", page="https://www.pexels.com/photo/trees-on-mountain-in-winter-15443936/", alt_en="Winter mountain and pine trees"),
    dict(id="hero-calendar", px=29090209, w=1400, h=700, q=80, focus=0.5,
         alt="서해 바다의 해돋이", subject="Sunrise over the sea in Hwaseong, Korea",
         author="YEON JUNG", page="https://www.pexels.com/photo/pokojny-vychod-slnka-pri-mori-v-meste-hwaseong-29090209/", alt_en="Sunrise over the sea in Korea"),
    dict(id="hero-radar", px=35724758, w=1400, h=700, q=80, focus=0.5,
         alt="눈 덮인 스키장 슬로프", subject="Snowy ski resort slope",
         author="Scott Fenwick", page="https://www.pexels.com/photo/scenic-winter-mountain-ski-resort-view-35724758/", alt_en="Snowy ski resort slope"),

    # ---- guide cards (800x500) ----
    dict(id="guide-onsen", px=35300820, w=800, h=500, q=78, focus=0.45,
         alt="야외 온천 욕조에서 쉬는 모습 (분위기 예시)", subject="Outdoor hot spring tub",
         author="光术 山影", page="https://www.pexels.com/photo/woman-relaxing-in-outdoor-japanese-onsen-tub-35300820/", illustrative=True),
    dict(id="guide-winter-ski", px=10889281, w=800, h=500, q=78, focus=0.45,
         alt="눈 덮인 산의 스키 리조트 (분위기 예시)", subject="Ski resort on a snow-covered mountain",
         author="Kaan Durmuş", page="https://www.pexels.com/photo/ski-resort-on-a-snow-covered-mountain-10889281/", illustrative=True),
    dict(id="guide-hotelcation", px=40454345, w=800, h=500, q=78, focus=0.5,
         alt="바다가 보이는 루프탑 수영장 (분위기 예시)", subject="Rooftop infinity pool overlooking the ocean",
         author="erik debarre", page="https://www.pexels.com/photo/rooftop-infinity-pool-overlooking-pacific-ocean-in-lima-40454345/", illustrative=True),
    dict(id="guide-family", px=1620932, w=800, h=500, q=78, focus=0.45,
         alt="눈밭에서 눈사람을 만드는 가족 (분위기 예시)", subject="Family playing in the snow",
         author="Vika Glitter", page="https://www.pexels.com/photo/four-persons-playing-on-snow-1620932/", illustrative=True),
    dict(id="guide-sunrise", px=35372808, w=800, h=500, q=78, focus=0.5,
         alt="동해 바다 해돋이를 찍는 사람 (분위기 예시)", subject="Photographer capturing sunrise over the ocean in Korea",
         author="Myoungho Shin", page="https://www.pexels.com/photo/photographer-capturing-sunrise-over-ocean-horizon-35372808/", illustrative=True),

    # ---- stay comparison cards (800x560, illustrative atmosphere photos) ----
    dict(id="stay-punggi-onsen", px=41732529, w=800, h=560, q=78, focus=0.5,
         alt="소백산 겨울 설경 (분위기 예시)", subject="Sobaeksan National Park in winter",
         author="Rest Notes", page="https://www.pexels.com/photo/stunning-winter-landscape-of-sobaeksan-national-park-41732529/", illustrative=True),
    dict(id="stay-yongam-onsen", px=31046945, w=800, h=560, q=78, focus=0.5,
         alt="눈 내린 전통 온천 거리 (분위기 예시)", subject="Traditional onsen in winter snow",
         author="家豪 陳", page="https://www.pexels.com/photo/traditional-japanese-onsen-in-winter-snow-31046945/", illustrative=True),
    dict(id="stay-deokgu-onsen", px=39443115, w=800, h=560, q=78, focus=0.5,
         alt="바닷가 노천 온수 욕조 (분위기 예시)", subject="Natural hot tub by the sea at sunset",
         author="CDesign Studios", page="https://www.pexels.com/ko-kr/photo/39443115/", illustrative=True),
    dict(id="stay-bugok-royal", px=32426753, w=800, h=560, q=78, focus=0.5,
         alt="정원이 있는 돌 욕조 (분위기 예시)", subject="Stone bath in a garden",
         author="Little forest 작은 숲", page="https://www.pexels.com/photo/32426753/", illustrative=True),
    dict(id="stay-suanbo-park", px=31416883, w=800, h=560, q=78, focus=0.5,
         alt="김 서린 겨울 온천 지대 (분위기 예시)", subject="Winter hot springs with rising steam",
         author="zhen ciang huang", page="https://www.pexels.com/photo/winter-landscape-of-hokkaido-s-hot-springs-31416883/", illustrative=True),
    dict(id="stay-kensington-gyeongju", px=35325546, w=800, h=560, q=78, focus=0.5,
         alt="경주 동궁과 월지 야경 (분위기 예시)", subject="Gyeongju Donggung Palace night reflections",
         author="정규송 Nui MALAMA", page="https://www.pexels.com/photo/night-view-of-gyeongju-donggung-palace-reflections-35325546/", illustrative=True),
    dict(id="stay-phoenix-pyeongchang", px=35724758, w=800, h=560, q=78, focus=0.5,
         alt="눈 덮인 스키장 슬로프 (분위기 예시)", subject="Snowy ski resort slope",
         author="Scott Fenwick", page="https://www.pexels.com/photo/scenic-winter-mountain-ski-resort-view-35724758/", illustrative=True),
    dict(id="stay-l7-haeundae", px=37419718, w=800, h=560, q=78, focus=0.45,
         alt="해운대 해변과 도시 스카이라인 (분위기 예시)", subject="Sunset at Haeundae Beach with urban skyline",
         author="Artem Korolev", page="https://www.pexels.com/photo/sunset-at-haeundae-beach-with-urban-skyline-37419718/", illustrative=True),

    # ---- home destination photo cards (800x560) ----
    dict(id="card-seoul", px=37436288, w=800, h=560, q=78, focus=0.45,
         alt="경복궁 근정전 정면", subject="Majestic Gyeongbokgung Palace in Seoul",
         author="Henry Acevedo", page="https://www.pexels.com/photo/majestic-gyeongbokgung-palace-in-seoul-korea-37436288/", alt_en="Gyeongbokgung Palace, Seoul"),
    dict(id="card-tokyo", px=17844153, w=800, h=560, q=78, focus=0.5,
         alt="센소지로 이어지는 나카미세 상점가", subject="Crowd near Senso-ji Temple in Tokyo",
         author="Tokuo Nobuhiro", page="https://www.pexels.com/photo/crowd-near-senso-ji-temple-in-japan-17844153/", alt_en="Nakamise street leading to Senso-ji Temple, Tokyo"),
    dict(id="card-korea", px=39600203, w=800, h=560, q=78, focus=0.5,
         alt="눈 덮인 한국의 겨울 산", subject="Snow-covered mountain in South Korea",
         author="Cotton116", page="https://www.pexels.com/photo/snow-covered-mountain-in-south-korea-s-winter-landscape-39600203/", alt_en="Snow-covered mountain in South Korea"),
    dict(id="card-weekend", px=35803004, w=800, h=560, q=78, focus=0.45,
         alt="겨울 스키 리조트를 찾은 사람들", subject="Winter ski resort with snowy mountains",
         author="Ruby Ruby", page="https://www.pexels.com/photo/winter-ski-resort-with-snowy-mountains-35803004/", alt_en="Ski resort with snowy mountains in winter"),
]


def fetch_raw(px: int, local: bool) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    fp = CACHE / f"{px}.jpg"
    if fp.exists() and fp.stat().st_size > 20_000:
        return fp
    if local:
        raise SystemExit(f"[fetch_images] missing local raw file {fp} (run without --local)")
    url = f"https://images.pexels.com/photos/{px}/pexels-photo-{px}.jpeg?auto=compress&cs=tinysrgb&w=1400"
    data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40).read()
    fp.write_bytes(data)
    time.sleep(0.25)
    return fp


def crop_to(im: Image.Image, tw: int, th: int, focus: float) -> Image.Image:
    sw, sh = im.size
    target = tw / th
    cur = sw / sh
    if cur > target:  # too wide -> crop width
        nw = int(round(sh * target))
        x = (sw - nw) // 2
        box = (x, 0, x + nw, sh)
    else:  # too tall -> crop height
        nh = int(round(sw / target))
        y = int(round((sh - nh) * focus))
        y = max(0, min(sh - nh, y))
        box = (0, y, sw, y + nh)
    im = im.crop(box)
    return im.resize((tw, th), Image.LANCZOS)


def main() -> int:
    local = "--local" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    records = []
    total = 0
    for m in MANIFEST:
        raw = fetch_raw(m["px"], local)
        im = Image.open(raw).convert("RGB")
        out = crop_to(im, m["w"], m["h"], m.get("focus", 0.5))
        fn = f'{m["id"]}.webp'
        out.save(OUT / fn, "WEBP", quality=m["q"], method=6)
        size = (OUT / fn).stat().st_size
        total += size
        records.append({
            "id": m["id"],
            "file": fn,
            "width": m["w"],
            "height": m["h"],
            "bytes": size,
            "source": "Pexels",
            "source_id": str(m["px"]),
            "source_page": m["page"],
            "download_url": f'https://images.pexels.com/photos/{m["px"]}/pexels-photo-{m["px"]}.jpeg',
            "author": m["author"],
            "license": LICENSE,
            "license_url": LICENSE_URL,
            "alt": m["alt"],
            "alt_en": m.get("alt_en", m["alt"]),
            "subject_en": m["subject"],
            "illustrative": bool(m.get("illustrative", False)),
            "fetched_on": FETCHED_ON,
        })
        print(f'[img] {fn:28s} {m["w"]}x{m["h"]}  {size/1024:6.1f} KB  <- pexels {m["px"]}')
    meta = {
        "generated_on": FETCHED_ON,
        "note": "All photos are real photographs downloaded from Pexels (Pexels License: free to use, no attribution required). No AI-generated images, no watermarks or text added to the images. Slots marked illustrative=true are atmosphere photos, NOT photos of the specific property/facility — the UI labels them '분위기 예시 · 실제 숙소 사진 아님'.",
        "license_url": LICENSE_URL,
        "count": len(records),
        "total_bytes": total,
        "images": records,
    }
    (OUT / "sources.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[fetch_images] wrote {len(records)} webp files ({total/1024/1024:.2f} MB) + sources.json -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

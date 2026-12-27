# TripGrid v2 — 한/영 여행 제휴 비교 웹사이트 (2026-12-27 업그레이드)

`@mato_kor` 방식(8개 영역 내부링크 거미줄)과 `hotdealbox.kr` SEO 교훈(메인 정적 HTML · 서브도메인 통합 · Bing · `llms.txt` · `robots.txt` · `sitemap.xml` · Schema.org)을 반영한 **단일 루트 도메인 한/영 여행 제휴 비교 사이트**입니다.
Python 표준 라이브러리만으로 `dist/` 정적 HTML을 생성하며, `dist/` 폴더를 그대로 Cloudflare Pages에 올리면 바로 라이브 됩니다. **글자·표·링크·FAQ 아코디언(`<details>`) 모두 JS 없이 동작**하고, 모션은 `assets/motion.css` + `assets/motion.js`(defer, 약 5KB 바닐라)의 **점진적 향상**으로만 얹습니다. JS가 꺼져 있으면 모든 블록이 `opacity: 1`로 그대로 보입니다. `prefers-reduced-motion: reduce`에서는 모션이 전부 꺼집니다.


> **v2 업그레이드 (2026-12-27)** — `work/travel-affiliate-web-v2/` (v1 `work/travel-affiliate-web/`는 그대로 보존)
> - **총 73 sitemap 페이지 + 404.html** (v1 52 → v2 73) · `verify.py` PASS
> - **한/영 이중 언어 통합**: `/ko/`(국내 겨울·온천·호캉스 + 도쿄) · `/en/`(서울 + 한국 인바운드 예고) · 기존 `/en/seoul/` 24p · `/ko/tokyo/` 24p 유지
> - **신규**: `/ko/korea/` 허브 + 테마 가이드 5편(`onsen`·`winter-ski`·`hotelcation`·`family`·`sunrise`) + `/stays/` 숙소 비교 카드 8곳(개별 `/stays/{slug}/`) + `/price-radar/`(주중 vs 주말 가격 레이더) + `/calendar/`(2026-12~2027-05 D-day 캘린더) + `/weekend/`(주말 추천) + `/disclosure/`·`/terms/` (`/affiliate-disclosure/` → `/disclosure/` 301) + `/rss.xml`
> - **10초 비교 매트릭스**(부모님 온천 · 아이 동반 · 커플 프라이빗 · 가성비 10만 원대 · 역세권·뚜벅이)를 홈·`/ko/korea/`·`/ko/`·`/en/` 상단에 배치
> - **다중 예약처 교차 버튼**: 링크프라이스 6곳 + **쿠팡 트래블 슬롯(준비 중, 비활성)** — 실측 결과는 `config/affiliates.json`의 `coupang_partners`에 기록
> - **매일 유입 운영**: `DAILY_TRAFFIC_PLAN.md` (일일 가이드 1편 템플릿 + 주간 갱신 + 채널 훅 샘플 3종)
> - **가짜 가격 0 · 허위 방문 후기 0**: 공개 확인된 값만 숫자로, 나머지는 `가격 확인 전 · 예약처 확인`

## 3줄 요약 (도메인 · 배포 · 제휴 ID)

1. **도메인**: `config/site.json`의 `site_url` 한 줄만 실제 도메인으로 바꾸고 `python3 build.py` → canonical·og:url·sitemap·llms·robots가 전부 자동 갱신됩니다. (인증 코드 3종도 같은 파일의 `verification`에 넣습니다.)
2. **Cloudflare Pages**: `npx wrangler pages deploy dist --project-name tripgrid` 로 배포하거나 Pages 프로젝트의 빌드 명령 `python3 build.py` / 출력 디렉터리 `dist`를 지정합니다. `_headers`(보안·캐시)·`_redirects`(301)·`404.html`이 `dist/`에 포함돼 있습니다.
3. **제휴 ID**: `config/affiliates.json` 한 곳에서 관리합니다. 현재 **링크프라이스 계정 `A100709656`**으로 실측 302 통과한 6개 머천트(`agoda`, `klook`, `myrealtrip`, `expedia`, `kkday`, `yanolja`)가 실제 버튼으로 작동하고, 미승인·직제휴 후보(`trip`, `viator`, `getyourguide`, `airalo`, `booking`, `hotels`, `yeogi`)는 `enabled:false` placeholder라 버튼이 렌더되지 않습니다. 직제휴 승인 후 `enabled:true` + 실제 ID를 넣으면 `python3 build.py`로 전 페이지 링크가 교체됩니다.

## 폴더 구조

```
travel-affiliate-web-v2/
├── build.py                 # 정적 사이트 생성기 (stdlib only) → dist/, site_architecture.md
├── verify.py                # QA 게이트 → verify_report.txt (exit 0/1)
├── qa_screenshots.py        # 로컬 서버 + Playwright 스크린샷 → previews/
├── make_og.py               # assets/og-cover.png (1200×630) 생성 (Pillow)
├── config/
│   ├── site.json            # SITE_URL 단일 상수 · 브랜드 · 인증 placeholder
│   └── affiliates.json      # LinkPrice A100709656 + 6개 승인 머천트 · disabled placeholder
├── data/                    # v1 콘텐츠 JSON 18개 + korea.json (v2 국내 허브·숙소 8·가이드 5·레이더·캘린더·주말)
├── assets/                  # styles.css · motion.css · motion.js · favicon.svg · og-cover.png
├── dist/                    # 빌드 결과 (Cloudflare Pages 업로드 대상, 74 HTML + rss.xml)
├── previews/                # v2 스크린샷(v2_home_desktop/mobile·v2_calendar·v2_radar 등) + full · screenshot_report.json
├── DAILY_TRAFFIC_PLAN.md    # 매일 유입 운영 플랜 (일일 1편 템플릿 + 훅 샘플 3종)
├── site_architecture.md     # 8개 영역 × 전체 페이지 노드 · 내부링크 매트릭스 (자동 생성)
└── verify_report.txt        # 최신 QA 결과
```

## 빌드 · 검수

```bash
cd work/travel-affiliate-web-v2
python3 build.py          # → dist/ (73 sitemap 페이지 + 404.html + rss.xml) / site_architecture.md
python3 verify.py         # 깨진 링크·JSON-LD·canonical·sitemap·제휴 버튼 검증 (PASS면 exit 0)
python3 qa_screenshots.py # previews/v2_home_desktop.png 등 v2 스크린샷 + full 캡처
```

`qa_screenshots.py`는 `/workspace/.browserdeps`의 Chromium 의존성과 로컬 Chromium을 자동으로 찾습니다(다른 환경에서는 일반 Playwright 설치로 동작).

## 페이지 구성 (총 73 sitemap 페이지 + 404 · v2)

| 도시(언어) | 01 개요 | 02 숙소 | 03 호텔 | 04 교통 | 05 투어 | 06 eSIM·머니 | 07 일정 | 08 출발 전 | 합계 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Seoul (English) `/en/seoul/` | 1 | 5 | 4 | 3 | 5 | 2 | 3 | 1 | **24** |
| Tokyo (한국어) `/ko/tokyo/` | 1 | 5 | 4 | 3 | 5 | 2 | 3 | 1 | **24** |
| 루트 + 정책 (`/` · `/about/` · `/disclosure/` · `/terms/` · `/privacy/`) | | | | | | | | | **5** |
| v2 국내(한국어): `/ko/`·`/en/`·`/ko/korea/`·가이드 5·`/stays/`·숙소 8·`/price-radar/`·`/calendar/`·`/weekend/` | | | | | | | | | **20** |

## 제휴 링크 구조 (LinkPrice `A100709656`)

모든 제휴 버튼은 아래 형태로 생성됩니다.

```
https://click.linkprice.com/click.php?m={merchant_code}&a=A100709656&l=9999&l_cd1=3&l_cd2=0&tu={encoded_target_url}
```

| 상태 | 머천트 코드 | 표시 이름 | 대상 URL 템플릿 | 비고 |
| --- | --- | --- | --- | --- |
| ✅ 승인·302 확인 | `agoda` | Agoda | `agoda.com/search?text={query}` | 호텔·숙소 |
| ✅ 승인·302 확인 | `klook` | Klook | `klook.com/search/result/?query={query}` | 투어·패스·공항교통·eSIM |
| ✅ 승인·302 확인 | `myrealtrip` | MyRealTrip | `myrealtrip.com/search?query={query}` | 한국어 투어·숙소·티켓 |
| ✅ 승인·302 확인 | `expedia` | Expedia | `expedia.co.kr/Hotel-Search?destination={query}` | 호텔·항공권 |
| ✅ 승인·302 확인 | `kkday` | KKday | `kkday.com/zh-tw/search?keyword={query}` | 투어·입장권 |
| ✅ 승인·302 확인 | `yanolja` | Yanolja | `yanolja.com/search?keyword={query}` | 국내 숙소·레저 (대안) |
| ⛔ `enabled:false` | `trip` | Trip.com | 직제휴 템플릿 (YOUR_TRIP_ALLIANCE_ID/SID) | 링크프라이스 코드 `trip` 미승인 → 직제휴 후보 |
| ⛔ `enabled:false` | `viator` | Viator | 직제휴 템플릿 (YOUR_VIATOR_PID/MCID) | 직제휴 후보 |
| ⛔ `enabled:false` | `getyourguide` | GetYourGuide | 직제휴 템플릿 (YOUR_GYG_PARTNER_ID) | 직제휴 후보 |
| ⛔ `enabled:false` | `airalo` | Airalo | 직제휴 템플릿 (YOUR_AIRALO_REFERRAL) | 직제휴 후보 |
| ⛔ `enabled:false` | `booking` / `hotels` / `yeogi` | — | placeholder | 링크프라이스 미승인·코드 불일치 |

- 모든 제휴 버튼: `target="_blank" rel="sponsored nofollow noopener"` + 버튼마다 `광고/제휴 링크` 라벨(`.ad-tag`) + 박스 하단 고지.
- `verify.py`가 ① sponsored 링크 전수의 rel/target, ② `click.linkprice.com/click.php` + `a=A100709656` + 승인 6개 `m=` 코드, ③ 링크 주변 `광고/제휴 링크` 문구, ④ 6개 머천트 전부 사용 여부를 검증합니다.

### 머천트 추가·교체 방법

1. 링크프라이스에서 새 머천트 승인을 받으면 `config/affiliates.json`의 `partners`에 `enabled:true`, `network:"linkprice"`, `merchant_code`, `target` 템플릿을 추가합니다.
2. 페이지 데이터(`data/*.json`)의 `affbox`/`aff` 블록에서 `partner` 키만 바꾸고 `python3 build.py` → `python3 verify.py`.
3. 직제휴(Trip.com·Viator·GetYourGuide·Airalo 등)는 `enabled:true`로 바꾸고 `ids`의 `YOUR_*`를 실제 ID로 교체합니다. `network:"direct"`면 `templates.search`로 링크가 생성됩니다.

## SEO · AI 인용 인프라

- `dist/robots.txt`: `OAI-SearchBot`, `ChatGPT-User`, `PerplexityBot`, `Perplexity-User`, `ClaudeBot`, `Claude-SearchBot`, `Googlebot`, `Google-Extended`, `Bingbot`, `Applebot`, `*` 허용 + `Sitemap:`
- `dist/llms.txt`: 영/국문 도시 허브·전체 가이드·데이터 원칙을 AI가 인용하기 좋게 정리한 마크다운 지도
- `dist/sitemap.xml`: 52 URL + `lastmod`
- `dist/404.html`, `dist/_headers`(CSP·HSTS·X-Frame-Options·캐시), `dist/_redirects`(301) 
- JSON-LD: `Organization`, `WebSite`, `BreadcrumbList`, `Article`, `FAQPage`(모든 페이지의 `<details>` FAQ와 1:1), 허브 `ItemList`. **`aggregateRating`·`Review` 는 전혀 없음**
- `<head>`: Google/Naver/Bing 인증 메타 placeholder, OG/Twitter 카드, canonical, `og:image`(`/assets/og-cover.png`, 1200×630)
- 내부링크: 8개 영역 칩 내비 + 브레드크럼 + 사이드바 TOC/"같은 영역 더 보기" + 자동 "Keep planning" 교차 전환 박스(숙소→eSIM·공항철도·투어) + 푸터 전체 영역 링크. 상세 매트릭스는 `site_architecture.md`.

## 도메인 연결 & Cloudflare Pages 배포

1. 도메인 구매(예: Cloudflare Registrar) 후 DNS를 Cloudflare에 연결.
2. `config/site.json`의 `site_url`을 `https://your-domain.com`으로 변경 → `python3 build.py && python3 verify.py`.
3. Cloudflare 대시보드 → Workers & Pages → Create → Pages → Upload assets로 `dist/` 업로드, 또는 CLI:
   ```bash
   npx wrangler pages deploy dist --project-name tripgrid
   ```
4. Custom domains에서 구매한 도메인 연결(루트 도메인 그대로 — 서브도메인 분리 없음).
5. Google Search Console · Naver Search Advisor · Bing Webmaster Tools에 도메인 등록:
   - 인증 코드는 `config/site.json`의 `verification.google/naver/bing`에 넣고 재빌드.
   - 사이트맵 `https://your-domain.com/sitemap.xml` 제출, Bing Webmaster Tools에 `llms.txt` 제출.
6. 배포 후 확인: `/robots.txt`, `/llms.txt`, `/sitemap.xml`, `/404.html`, 아무 페이지 URL의 `canonical`.

> 참고: 현재 `dist/`의 canonical·sitemap·llms는 모두 `https://example-travel.com` 기준입니다. 실도메인으로 `site_url`을 바꾼 뒤 재빌드하지 않고 그대로 배포하면 안 됩니다.

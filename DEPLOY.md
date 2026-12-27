# TripGrid 배포 가이드 — gotripgrid.com (GitHub + Cloudflare Pages)

기준일 2026-12-27 (v2) · 로컬 저장소 `work/travel-affiliate-web-v2/` · branch `main` (v1 폴더 `work/travel-affiliate-web/`는 건드리지 않음)

> **v2 바뀐 점**: `dist/`가 52 → **73 sitemap 페이지(+404)** 로 늘었고 `rss.xml`이 추가됐습니다.
> `/en/`·`/ko/`가 실제 허브 페이지가 되며(리다이렉트 제거), `/affiliate-disclosure/`는 `/disclosure/`로 301, `/terms/`·`/rss.xml`이 새로 생겼습니다.
> 업로드 전 `python3 build.py && python3 verify.py` → **FAILURES 0** 확인. `dist/` 통째로 올리면 됩니다.
> GitHub·Cloudflare 연결은 v1 때와 동일한 저장소 `chony9311-commits/gotripgrid`를 쓸 수 있지만, **이 작업에서는 push·배포하지 않았습니다.**

| 항목 | 값 |
| --- | --- |
| 사이트 | https://gotripgrid.com (루트 도메인 하나, 서브도메인 없음) |
| 빌드 산출물 | `dist/` — **73** sitemap 페이지 + `404.html` + `assets/`(3) + `robots.txt`·`sitemap.xml`·`llms.txt`·`rss.xml`·`_headers`·`_redirects` = **83파일** |
| 용량 | dist 약 1.4MB (압축 zip **0.43MB**) |
| Direct Upload용 zip | `work/gotripgrid-dist-20261225.zip` (dist 내용물만, 루트에 `index.html`) |
| 원격 저장소 | `origin` = https://github.com/chony9311-commits/gotripgrid.git (아직 push 안 함) |

`canonical`·`og:url`·`sitemap.xml`·`robots.txt`·`llms.txt`는 모두 `config/site.json`의 `site_url`(= `https://gotripgrid.com`) 기준으로 이미 빌드돼 있습니다. **빌드 없이 `dist/`를 그대로 올리면 됩니다.**

이미 준비된 것: `git init -b main` · 로컬 user `TripGrid <jaehwan8897@gmail.com>` · 초기 커밋 · `origin` 등록 · `.gitignore`(`previews/`, `__pycache__/`, `*.pyc`, `.DS_Store`, `node_modules/` 제외 / `dist/`는 포함) · Dist zip.

---

## ① GitHub 저장소 생성 → push (1줄)

1. GitHub에서 `chony9311-commits/gotripgrid` 저장소를 새로 만든다. **README·.gitignore·License는 추가하지 말 것(빈 저장소)** — 추가하면 push가 non-fast-forward로 거절된다.
2. 터미널에서 이 한 줄:

```bash
cd work/travel-affiliate-web-v2 && git push -u origin main
```

- 인증 창이 뜨면 GitHub 로그인(브라우저 창) 또는 PAT로 인증한다. GitHub는 비밀번호 직접 입력을 막아 두었다.
- push 후 GitHub 저장소에 `.gitignore`·`build.py`·`config/`·`data/`와 함께 **`dist/index.html`이 커밋된 상태**인지 확인한다. (`previews/`는 없어야 정상)

---

## ② Cloudflare Pages 연결 설정값

배포 방법은 두 가지입니다. **자동 재배포를 원하면 A(Git 연동)**, 지금 zip으로 바로 올리려면 B(Direct Upload).

### A. Git 연동 (권장 — push하면 자동 재배포)

Cloudflare 대시보드 → **Workers & Pages → Create application → Pages → Connect to Git** → GitHub 저장소 `chony9311-commits/gotripgrid` 선택 → **Begin setup**

| 설정 | 값 |
| --- | --- |
| Project name | `gotripgrid` → `https://gotripgrid.pages.dev` |
| Production branch | `main` |
| Framework preset | **None** |
| Build command | **비워 둠 (빈칸)** |
| Build output directory | `dist` |
| Root directory | 비워 둠 (기본값) |
| Environment variables | 없음 |

- 저장소 목록에 `gotripgrid`가 안 보이면 Cloudflare GitHub App 권한에서 **Repository access → Only select repositories → gotripgrid**를 허용한다.
- **Save and Deploy** → 첫 배포 후 `https://gotripgrid.pages.dev` 확인. 이후 `main`에 push할 때마다 자동 재배포, 다른 브랜치는 preview 배포.

### B. Direct Upload (드래그 앤 드롭, zip)

Cloudflare 대시보드 → **Workers & Pages → Create application → Pages → Upload assets (Drag and drop your files)**

1. Project name: `gotripgrid`
2. `work/gotripgrid-dist-20261225.zip`을 업로드 영역에 드래그 → **Deploy site**
   - zip은 **`dist/` 내용물만** 들어 있어 루트에 `index.html`이 있다. zip 안에 `dist/` 폴더가 한 겹 더 있으면 `/`가 404가 되니 주의.
   - 같은 화면에서 zip 대신 `work/travel-affiliate-web/dist` **폴더 자체**를 드래그해도 된다.
   - 한도: 드래그 앤 드롭 1,000파일 / 25MiB (현재 61파일 / 0.43MB).
3. ⚠️ Direct Upload로 만든 프로젝트는 나중에 Git 연동으로 바꿀 수 없다. 콘텐츠를 고칠 때마다 다시 빌드 → zip 재생성 → **Create a new deployment**로 새 배포.
4. CLI로 올리려면(Wrangler는 zip 불가, 폴더만): `cd work/travel-affiliate-web && npx wrangler pages deploy dist --project-name gotripgrid`

zip을 다시 만들 때(의존성 없는 Python만 사용):

```bash
cd work && python3 - <<'EOF'
import os, zipfile
src = 'travel-affiliate-web/dist'
with zipfile.ZipFile('gotripgrid-dist-20261225.zip', 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for root, dirs, names in os.walk(src):
        dirs.sort()
        for n in sorted(names):
            p = os.path.join(root, n)
            z.write(p, os.path.relpath(p, src).replace(os.sep, '/'))
print('zipped', len(zipfile.ZipFile('gotripgrid-dist-20261225.zip').namelist()), 'files')
EOF
```

---

## ③ Cloudflare Registrar `gotripgrid.com` 연결

1. **도메인 구입**: Cloudflare 대시보드 → Domain Registration → Register Domains → `gotripgrid` 검색 → `.com` 구매. 같은 계정의 zone으로 자동 등록되고 네임서버도 Cloudflare로 잡힌다.
   - 다른 등록기관에서 이미 샀다면: 대시보드 → Add a site → `gotripgrid.com` → 안내된 Cloudflare 네임서버 2개를 등록기관에서 교체 → zone이 **Active**가 될 때까지 대기.
2. **Pages에 도메인 붙이기**: Pages 프로젝트 `gotripgrid` → **Custom domains → Set up a custom domain** → `gotripgrid.com` → Continue. zone이 같은 계정에 있으면 Cloudflare가 DNS 레코드(CNAME)를 자동 생성한다. 상태가 **Active**가 되면 HTTPS 인증서도 자동 발급된다(보통 수 분).
   - CNAME을 Pages 연결 전에 수동으로 먼저 만들면 522가 나니, 반드시 위 순서(Custom domains 먼저)를 지킬 것.
3. **www**(선택): canonical은 apex 기준이므로 `www.gotripgrid.com`은 안 만들어도 된다. 만들려면 Custom domains에 `www.gotripgrid.com`을 추가하고, Cloudflare 문서 *Redirect www to domain apex* 방식으로 **Bulk Redirects**(`www.gotripgrid.com` → `https://gotripgrid.com`, 301, Preserve path suffix) + DNS에 `www` **A `192.0.2.1` (Proxied)** 레코드를 넣어 apex로 보낸다.
4. **확인**: `curl -I https://gotripgrid.com/` → `200`, `/robots.txt`·`/llms.txt`·`/sitemap.xml` → `200`, `https://gotripgrid.com/en` → `/en/seoul/`로 `301`.

---

## ④ 검색 인증 코드 넣는 위치 (Google Search Console · Naver · Bing)

**넣는 곳은 한 군데: `config/site.json`의 `verification` 3개 키.** `build.py`가 모든 페이지 `<head>`에 아래 meta 태그로 렌더링한다(build.py 954–956행).

```json
"verification": {
  "google": "YOUR_GOOGLE_SITE_VERIFICATION",
  "naver": "YOUR_NAVER_SITE_VERIFICATION",
  "bing": "YOUR_BING_MSVALIDATE"
}
```

| 서비스 | 발급 화면 | meta 태그 | `config/site.json` 키 |
| --- | --- | --- | --- |
| Google Search Console | 속성 추가 → **URL 접두사** `https://gotripgrid.com` → HTML 태그 | `<meta name="google-site-verification" content="…">` | `verification.google` |
| Naver Search Advisor | 사이트 등록 → 소유확인 → HTML 태그 | `<meta name="naver-site-verification" content="…">` | `verification.naver` |
| Bing Webmaster Tools | Add site → HTML Meta Tag | `<meta name="msvalidate.01" content="…">` | `verification.bing` |

- 각 화면에서 `content="…"` **안쪽 값만** 복사해 `YOUR_*` 자리표시자를 교체한다.
- Google **도메인 속성**은 DNS TXT 인증만 된다: Cloudflare DNS에 `google-site-verification=…` TXT 레코드를 추가하면 meta 없이도 인증된다.
- Bing은 Google Search Console 인증 후 **Import from Google Search Console**로 한 번에 가져와도 된다.

적용 순서:

```bash
cd work/travel-affiliate-web
# config/site.json verification 값 3개 교체 후
python3 build.py && python3 verify.py
grep -rl "YOUR_" dist | wc -l          # 0 이면 실제 코드로 반영됨
git add -A && git commit -m "Add search verification meta codes" && git push
```

- Git 연동(A)이면 push 시 자동 재배포. Direct Upload(B)이면 위 zip을 다시 만들어 새 배포.
- `verify.py`는 meta 태그 **존재 여부만** 보고 placeholder는 걸러내지 않는다. 그래서 `YOUR_` 0건 확인이 필요하다.
- 배포 후 사이트맵 제출: GSC `https://gotripgrid.com/sitemap.xml` · Naver `sitemap.xml` · Bing `https://gotripgrid.com/sitemap.xml`, Bing에는 `https://gotripgrid.com/llms.txt`도 제출.

---

## 배포 후 체크리스트

- [ ] `https://gotripgrid.com/` 200 · 루트 홈 표시
- [ ] `https://gotripgrid.com/en/seoul/` · `https://gotripgrid.com/ko/tokyo/` 표시
- [ ] `/robots.txt` · `/llms.txt` · `/sitemap.xml` 200, canonical이 `https://gotripgrid.com/…`
- [ ] `/en` → `/en/seoul/`, `/seoul` → `/en/seoul/` 301 (`_redirects`)
- [ ] 없는 주소 → `404.html`
- [ ] 제휴 버튼 클릭 → `click.linkprice.com` 경유 리다이렉트 정상
- [ ] `curl -I https://gotripgrid.com/`에 CSP·HSTS·X-Frame-Options 헤더 적용(`_headers`)
- [ ] 소스 보기에서 인증 meta 3종에 실제 코드, `YOUR_` 0건

## 콘텐츠 수정 후 재배포

```bash
cd work/travel-affiliate-web
python3 build.py && python3 verify.py   # PASS(exit 0) 확인
git add -A && git commit -m "Update content" && git push   # Git 연동이면 자동 재배포
```

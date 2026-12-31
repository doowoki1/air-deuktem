# ✈️ 에어득템 (air-deuktem) v1

**🔗 라이브 사이트:** [https://doowoki1.github.io/air-deuktem/](https://doowoki1.github.io/air-deuktem/)

> **땡처리·특가 항공권 한눈에** — 득템(deuk-tem.co.kr)의 여행 버전.
> 한국(인천·부산·청주·대구·제주) 출발 특가 항공권을 지역·출발월·가격·연차 조건으로 좁혀 보고,
> 같은 날짜 호텔·현지 투어로 이어지는 정적 사이트입니다. (GitHub Pages 무료 배포 기준)

- 현재 상태: **v1 완성(로컬)** — 화면의 44개 항공권은 모두 **`예시 데이터`**(실제 운임 아님, UI에 배지·배너로 명시).
- 실제 수집은 공식 제휴 API(마이리얼트립 파트너)와 robots.txt를 허용하는 공개 피드 슬롯만 열어 두었습니다.
- 벤치마크 근거는 [`BENCHMARK.md`](BENCHMARK.md) 참고.

---

## 1. 폴더 구조

```
air-deuktem/
├─ index.html            ← 빌드 산출물 (커밋 대상, GitHub Pages 첫 화면)
├─ privacy.html / terms.html / sitemap.xml / robots.txt   ← 빌드 산출물
├─ data/
│  ├─ flights.json       시드(예시) 특가 44건 — 손으로 고친 뒤 build_site.py 재실행
│  ├─ deals.json         빌드 산출물(계산된 할인율·연차·딥링크 포함)
│  ├─ holidays_2027.json 2027년 관공서 공휴일(월력요항) — 연차 계산용
│  └─ collected.json     수집기 산출물(.gitignore 대상, 있을 때만 병합)
├─ config/
│  ├─ affiliates.json    제휴 슬롯·딥링크 템플릿 (ID는 비워 둠, 환경변수로 주입)
│  └─ collectors.json    수집 어댑터 설정 (기본은 꺼짐/미설정 → 건너뜀)
├─ scripts/
│  ├─ build_site.py      정적 사이트 빌드 (+ --check)
│  ├─ collect_flights.py 수집기 뼈대 (MyRealTripPartnerAdapter, PublicFeedAdapter)
│  ├─ deeplinks.py       딥링크 빌더 (naver_flight_url · trip_search_url · mrt_search_url …)
│  └─ make_previews.py   저용량 미리보기 JPEG 캡처 (로컬 전용, Playwright 필요)
├─ templates/            index.html · privacy.html · terms.html 템플릿
├─ assets/               style.css · app.js · favicon.svg · og-card.png · apple-touch-icon.png
├─ tests/
│  ├─ test_site.py       표준 라이브러리만으로 도는 테스트 47개 (CI에서 실행)
│  └─ test_ui.py         Playwright 브라우저 동작 테스트 19개 (로컬 전용, 없으면 건너뜀)
├─ workflow-update.yml   GitHub Actions에 붙여넣을 워크플로 (→ .github/workflows/update.yml)
├─ BENCHMARK.md          조회수 높은 여행 사이트 구조 벤치마크 노트
└─ .nojekyll / .gitignore
```

## 2. 로컬에서 보기·검증하기

```bash
cd work/air-deuktem
python3 scripts/build_site.py                       # index.html 등 6개 파일 생성
python3 -m unittest tests.test_site -v              # 데이터·딥링크·SEO·비밀값 점검 (47개)
python3 -m unittest tests.test_ui -v                # 필터·정렬·링크 브라우저 동작 (19개, Playwright)
python3 scripts/collect_flights.py --dry-run        # 수집기 상태 확인 (키 없으면 전부 skipped)
python3 -m http.server 8000                         # http://127.0.0.1:8000/ 로 미리보기
```

미리보기 이미지(저용량 JPEG 800px): `../../downloads/air-deuktem-preview-mobile.jpg`, `../../downloads/air-deuktem-preview-desktop.jpg`

## 3. GitHub에 올리는 순서 (쉘든님 직접 하는 단계)

1. **빈 저장소 만들기** — <https://github.com/new> → Repository name `air-deuktem` → README·.gitignore 체크 **안 함** → Create repository.
   - GitHub Pages 무료 배포는 **Public** 저장소에서 동작합니다.
2. **로컬에서 첫 푸시** (아래 명령은 도우미가 실행해도 됩니다):
   ```bash
   cd work/air-deuktem
   git init -b main
   git config user.name "doowoki1"
   git config user.email "359757770+doowoki1@users.noreply.github.com"
   git add .
   git commit -m "feat: 에어득템 v1 — 땡처리·특가 항공권 모음 (예시 데이터)"
   git remote add origin https://github.com/doowoki1/air-deuktem.git
   git push -u origin main
   ```
3. **워크플로 파일 올리기** — GitHub 웹에서 `Add file → Create new file` → 파일 경로 `.github/workflows/update.yml` → 이 저장소의 `workflow-update.yml` 내용을 그대로 붙여넣고 Commit.
   - (Pickle의 GitHub 앱 권한으로는 `.github/workflows/*` 푸시가 403으로 막혀 있어, 이 파일만 웹에서 올립니다.)
4. **Pages 켜기** — 저장소 `Settings → Pages → Build and deployment → Source: GitHub Actions`.
5. 워크플로를 한 번 수동 실행(`Actions → 특가 갱신 및 배포 → Run workflow`)하거나 main 푸시를 기다리면
   `https://doowoki1.github.io/air-deuktem/` 에 배포됩니다.

## 4. 자동 갱신 (하루 4회)

`workflow-update.yml`의 크론 시각:

| KST | UTC |
| --- | --- |
| 07:00 | 22:00 |
| 12:00 | 03:00 |
| 18:00 | 09:00 |
| 22:00 | 13:00 |

흐름: 테스트 → `collect_flights.py`(키 없으면 건너뜀, 0건이면 기존 데이터 유지) → `build_site.py` → 변경분 커밋·푸시(noreply 이메일) → `_site`만 Pages에 배포.

## 5. 실제 데이터 연결하기 (나중에)

### 5-1. 제휴 ID·키는 Secrets로만

`config/affiliates.json`의 ID 칸은 **비워 둔 상태**이며, `build_site.py`·`collect_flights.py`가 환경변수로 덮어씁니다.
저장소 Secrets(`Settings → Secrets and variables → Actions`)에 등록:

| Secret / 환경변수 | 용도 | 동작 |
| --- | --- | --- |
| `MRT_API_KEY` | 마이리얼트립 파트너 API 키 | 있으면 `MyRealTripPartnerAdapter` 호출 |
| `TRIPCOM_ALLIANCE_ID`, `TRIPCOM_SID` | 트립닷컴 어필리에이트 | 둘 다 있으면 대표 항공 CTA + 호텔·투어 링크에 `allianceid`·`sid`·`trip_sub1=air-deuktem` 추적 부착, `rel="noopener sponsored"` |
| `MRT_AFFILIATE_ID` (+ `MRT_AFFILIATE_PARAM`) | 마이리얼트립 마이링크 | 파라미터 이름이 확인되면 `MRT_AFFILIATE_PARAM`도 함께 등록 |
| `AIR_DEUKTEM_BASE_URL` | 커스텀 도메인 | 예: `https://air.deuk-tem.co.kr/` (canonical·OG·sitemap에 반영) |

대표 `항공권 확인하기` 버튼 우선순위: **트립닷컴(추적 설정 시) → 마이리얼트립(추적 설정 시) → 네이버 항공권 검색(키 불필요 폴백)**.
제휴가 하나도 없어도 모든 버튼은 정상 동작하며, 이때는 `sponsored` 표시가 붙지 않습니다.

### 5-2. 수집기 채우기

`config/collectors.json`:
- `adapters.myrealtrip`: 파트너 계약서를 받은 뒤 `api_base`·`search_path`·`routes`를 채웁니다. 지금은 키·엔드포인트가 없어 **건너뜀**.
- `adapters.public_feeds`: robots.txt가 허용하는 공개 JSON 피드(`{"deals":[…]}`)만 등록. `robots_allowed()`가 막으면 **blocked**로 건너뜀.
- 수집 0건이면 `data/collected.json`을 덮어쓰지 않으므로, 사이트는 예시 데이터 상태를 유지합니다.
- 수집 데이터가 1건이라도 병합되면 상단 배너·카드 배지가 자동으로 `mixed`/`live` 문구로 바뀝니다(`예시 데이터` 배지는 예시 카드에만 남음).

### 5-3. 수집하지 않는 것 (원칙)

- 봇 차단·약관 제한 사이트(모두투어·하나투어·노랑풍선·땡처리닷컴 등)와 소규모 애그리게이터(airmoa 등)의 데이터는 **긁지 않습니다**. 우회·위장 UA도 쓰지 않습니다.
- 모든 카드에 **출처 배지 + 갱신 시각**을 표시하고, 제휴 여부는 정렬·순위에 쓰지 않습니다.

## 6. 데이터·화면 규칙

- **가격 기준**: 성인 1인 왕복 · 세금 포함. `avg_price_krw`(최근 30일 평균)와 비교해 `평균 대비 -N%` 배지(5% 이상 쌀 때).
- **연차 계산**: 출발~귀국 중 주말·공휴일이 아닌 날 수(주 5일 근무). 2027년은 월력요항 기준 — 설 연휴 2/6~2/9(연차 0일 3박 4일 가능), 3/1 삼일절 등.
- **정렬**: 최저가순(기본) / 할인율순 / 출발 임박순.
- **TOP 특가**: 점수 = |할인율| + 연차 0일 12·1일 8·2일 4 + 직항 4 + 주말 3 + 출발 30일 내 5. 지역별 1곳씩 4건.
- **필터**: 출발지(전체/인천/부산/청주/대구/제주), 지역(일본/동남아/중국/유럽·미주·대양주), 출발월, 최대 가격(30/50/80/120만 이하), 토글(주말 낀 일정·연차 0일·직항만), 검색(도시·국가·항공사), 프리셋 7종(건수 표시).
- 12건씩 표시 + “더 보기”. JS 없이도 전체 44건이 HTML에 있고 `noscript`로 펼쳐 보입니다(SEO 대응).
- 필터링은 전부 브라우저에서만 처리, 서버·쿠키 없음. 방문 통계 도구도 아직 넣지 않았습니다.

## 7. 도메인을 붙일 때

1. `config/affiliates.json`의 `site.base_url`을 새 주소(예: `https://air.deuk-tem.co.kr/`)로 바꾸거나 Secrets에 `AIR_DEUKTEM_BASE_URL` 등록.
2. `python3 scripts/build_site.py` 재실행 → canonical·OG·sitemap 갱신 커밋.
3. GitHub Pages `Custom domain` 설정 + DNS(CNAME) 연결. 저장소 루트에 `CNAME` 파일이 생깁니다.
4. 도메인 확정 후 네이버 서치어드바이저·구글 서치콘솔에 `sitemap.xml` 제출.

## 8. v2 후보 (v1에서 일부러 뺀 것)

- 같은 도시 여러 일정 묶음 카드(“이 도시 N건 더 보기”)와 30일 가격 추이 그래프(이력 데이터가 쌓인 뒤)
- 찜한 특가 브라우저 저장·조건 알림
- 실제 수집 어댑터 계약 반영(마이리얼트립 파트너 API 스키마 확정 후)
- GA4 등 방문 통계(도입 시 개인정보처리방침 선고지)

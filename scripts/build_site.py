#!/usr/bin/env python3
"""에어득템 정적 사이트 빌더.

입력
  data/flights.json          — 시드/예시 특가 (data_mode: demo)
  data/collected.json        — 수집기가 만든 실제 특가 (없어도 됨)
  data/holidays_2027.json    — 연차 계산용 관공서 공휴일
  config/affiliates.json     — 제휴 슬롯·딥링크 템플릿 (비밀 값 금지, 환경변수로 덮어씀)
  templates/*.html           — HTML 템플릿

출력
  index.html, privacy.html, terms.html, sitemap.xml, robots.txt, data/deals.json

사용법
  python3 scripts/build_site.py            # 빌드
  python3 scripts/build_site.py --check    # 저장된 산출물과 같은지 확인만 (다르면 exit 1)
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import re
import sys
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import deeplinks  # noqa: E402

KST = ZoneInfo("Asia/Seoul")
PAGE_SIZE = 12
TOP_PICK_COUNT = 3

REGIONS = {
    "japan": "일본",
    "southeast-asia": "동남아",
    "china": "중국",
    "longhaul": "유럽·미주·대양주",
}
ORIGINS = {
    "ICN": "인천",
    "PUS": "부산",
    "CJJ": "청주",
    "TAE": "대구",
    "CJU": "제주",
}
WEEKDAYS_KO = "월화수목금토일"
AIRLINE_COLORS = {
    "제주항공": "#FF6A00",
    "진에어": "#7DB928",
    "티웨이항공": "#E0362C",
    "에어부산": "#1D5BA8",
    "에어서울": "#00A5E3",
    "이스타항공": "#E6007E",
    "대한항공": "#0067A3",
    "아시아나항공": "#C8102E",
    "에어프랑스": "#0B2A7A",
    "터키항공": "#C8102E",
    "델타항공": "#1B3A6B",
    "젯스타": "#FF6A00",
    "스쿠트": "#F2B700",
    "비엣젯항공": "#E0231E",
    "에어차이나": "#B3202A",
    "중국동방항공": "#0B4EA2",
    "산동항공": "#1F4E9E",
}
DEFAULT_AIRLINE_COLOR = "#1B6BFF"

TITLE = "에어득템 — 땡처리·특가 항공권 한눈에 | 출발지·지역·연차별 최저가"
OG_TITLE = "에어득템 — 땡처리·특가 항공권 한눈에"
DESC = (
    "땡처리·특가 항공권을 출발지·지역·출발월·가격·연차 조건으로 한눈에 비교하는 무료 항공권 특가 모음. "
    "인천·부산·청주·대구·제주 출발, 실제 수집 가격과 연차 일수까지 표시합니다."
)

FAQS = [
    {
        "q": "에어득템은 어떤 사이트인가요?",
        "a": "한국(인천·부산·청주·대구·제주)에서 출발하는 땡처리·특가 항공권을 지역·출발월·가격·연차 조건으로 모아 보여 주는 무료 사이트입니다. 회원가입이 필요 없고, 항공권을 직접 판매하지 않으며 예약·결제는 각 판매처에서 진행됩니다.",
    },
    {
        "q": "지금 보이는 가격은 실제 가격인가요?",
        "a": "네, 카드마다 출처와 갱신 시각이 표시된 실제 수집 가격입니다. 카드 조건이 붙은 가격은 출처에 조건을 함께 표시합니다. 어느 경우든 최종 금액은 판매처 예약 화면에서 확인하세요.",
    },
    {
        "q": "할인율은 왜 표시하지 않나요?",
        "a": "실제 수집 카드는 수집 시점의 가격만 보여 줍니다. 같은 노선의 <b>최근 30일 운임 이력</b>이 아직 쌓이지 않아, 근거 없는 ‘평소 평균’이나 할인율은 표시하지 않습니다. 이력이 쌓이면 그때 비교 값을 붙이겠습니다.",
    },
    {
        "q": "‘연차 N일’은 어떻게 계산하나요?",
        "a": "출발일부터 귀국일까지 중 주말과 공휴일이 아닌 날의 수입니다(주 5일 근무 기준, 2027년 관공서 공휴일 반영). 예를 들어 금요일 출발·일요일 귀국이면 연차 1일, 설 연휴(2027년 2월 6~9일)에 맞춘 토요일 출발·화요일 귀국이면 연차 0일입니다. 저녁 출발·아침 귀국편은 반차로 충분할 수 있으니 운항 시각도 확인하세요.",
    },
    {
        "q": "가격이 바뀌었거나 매진됐어요.",
        "a": "특가 좌석은 적은 수라서 다음 갱신 전에 팔리거나 값이 오를 수 있습니다. 카드의 갱신 시각을 확인하고, 예약 전 판매처 화면에서 최종 가격·위탁 수하물 포함 여부·환불 규정을 꼭 확인하세요.",
    },
    {
        "q": "제휴 링크인가요?",
        "a": "일부 링크는 제휴 링크이며, 그 링크를 통해 예약이 이루어지면 운영자가 판매처로부터 수수료를 받을 수 있습니다. 이용자가 지불하는 가격에는 영향이 없고, 제휴 여부는 정렬·순위에 사용하지 않습니다. 자세한 내용은 하단 ‘제휴 고지’와 이용약관을 확인하세요.",
    },
]


# ---------------------------------------------------------------------------
# 데이터 로딩·검증
# ---------------------------------------------------------------------------

def load_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def load_holidays(path: Path | None = None) -> set[dt.date]:
    path = path or (BASE_DIR / "data" / "holidays_2027.json")
    raw = load_json(path)
    days: set[dt.date] = set()
    for dates in raw.get("years", {}).values():
        for s in dates:
            days.add(dt.date.fromisoformat(s))
    return days


def parse_dt(iso: str) -> dt.datetime:
    d = dt.datetime.fromisoformat(iso)
    if d.tzinfo is None:
        d = d.replace(tzinfo=KST)
    return d.astimezone(KST)


def discount_pct(price: int, avg: int) -> int:
    """(지금 가격 - 평소 가격) / 평소 가격 * 100, 소수점 버림(0 방향). JS/파이썬 동일 규칙."""
    if avg <= 0:
        raise ValueError("평균 가격은 0보다 커야 합니다")
    d = (Decimal(price - avg) * Decimal(100) / Decimal(avg)).to_integral_value(rounding=ROUND_DOWN)
    return int(d)


def count_leave_days(dep: dt.date, ret: dt.date, holidays: set[dt.date]) -> int:
    n, cur = 0, dep
    while cur <= ret:
        if cur.weekday() < 5 and cur not in holidays:
            n += 1
        cur += dt.timedelta(days=1)
    return n


def includes_weekend(dep: dt.date, ret: dt.date) -> bool:
    cur = dep
    while cur <= ret:
        if cur.weekday() >= 5:
            return True
        cur += dt.timedelta(days=1)
    return False


def includes_holiday(dep: dt.date, ret: dt.date, holidays: set[dt.date]) -> bool:
    cur = dep
    while cur <= ret:
        if cur in holidays:
            return True
        cur += dt.timedelta(days=1)
    return False


def md_weekday(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.month}/{d.day}({WEEKDAYS_KO[d.weekday()]})"


def md_short(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.month}/{d.day}"


def fmt_price(n: int) -> str:
    return f"{int(n):,}"


def fmt_updated(iso: str) -> str:
    return parse_dt(iso).strftime("%Y-%m-%d %H:%M")


def fmt_updated_short(iso: str) -> str:
    return parse_dt(iso).strftime("%m/%d %H:%M")


def validate_raw_deal(raw: dict) -> None:
    required = [
        "id", "origin", "destination_code", "destination", "destination_en", "country", "region",
        "airline", "airline_code", "depart_date", "return_date", "nights", "days",
        "price_krw", "avg_price_krw", "direct", "baggage_included", "source", "is_demo",
    ]
    missing = [k for k in required if k not in raw]
    if missing:
        raise ValueError(f"deal {raw.get('id')!r} 필수 필드 누락: {missing}")
    if raw["origin"] not in ORIGINS:
        raise ValueError(f"deal {raw['id']}: 알 수 없는 출발지 {raw['origin']!r}")
    if raw["region"] not in REGIONS:
        raise ValueError(f"deal {raw['id']}: 알 수 없는 지역 {raw['region']!r}")
    if not re.fullmatch(r"[A-Z]{3}", raw["origin"]) or not re.fullmatch(r"[A-Z]{3}", raw["destination_code"]):
        raise ValueError(f"deal {raw['id']}: 공항/도시 코드는 대문자 3글자여야 합니다")
    dep = dt.date.fromisoformat(raw["depart_date"])
    ret = dt.date.fromisoformat(raw["return_date"])
    if ret <= dep:
        raise ValueError(f"deal {raw['id']}: 귀국일이 출발일보다 뒤여야 합니다")
    if (ret - dep).days != raw["nights"] or raw["nights"] + 1 != raw["days"]:
        raise ValueError(f"deal {raw['id']}: nights/days가 날짜와 맞지 않습니다")
    if not isinstance(raw["price_krw"], int) or raw["price_krw"] <= 0:
        raise ValueError(f"deal {raw['id']}: price_krw는 양의 정수여야 합니다")
    if not isinstance(raw["avg_price_krw"], int) or raw["avg_price_krw"] <= 0:
        raise ValueError(f"deal {raw['id']}: avg_price_krw는 양의 정수여야 합니다")
    if raw["is_demo"] and raw["source"] != "예시 데이터":
        raise ValueError(f"deal {raw['id']}: 예시 데이터는 source가 '예시 데이터'여야 합니다")
    if not raw["is_demo"] and raw["source"] in ("", "예시 데이터"):
        raise ValueError(f"deal {raw['id']}: 실제 데이터에는 출처가 있어야 합니다")


def merge_sources(seed: dict, collected: dict | None) -> tuple[list[dict], str, str, list[str]]:
    """시드(예시)와 수집 데이터를 합친다. 같은 id는 수집 데이터가 이긴다.

    반환: (deals, data_mode, generated_at, sources)
    """
    # 예시(시드) 딜은 표시하지 않는다. 실제 수집 가격만 공개한다.
    generated_at = seed.get("generated_at")
    live = [dict(d) for d in (collected or {}).get("deals", []) if not d.get("is_demo")]
    for d in live:
        d.setdefault("collected_at", (collected or {}).get("generated_at") or (collected or {}).get("collected_at"))
        d["is_demo"] = False
        if not d.get("source"):
            raise ValueError(f"수집 데이터 {d.get('id')!r}에 source가 없습니다")
    if collected and (collected.get("generated_at") or collected.get("collected_at")):
        generated_at = collected.get("generated_at") or collected.get("collected_at")
    return live, "live", generated_at, ([d["source"] for d in live])



def dedupe_deals(raw_deals: list[dict]) -> list[dict]:
    """중복 제거 + 도시 다양성 정렬.

    - 같은 노선(출발-도착)은 대표 최대 2건: 최저가 + 다른 달·가격/날짜 차이 충분한 1건
    - 같은 목적지는 전체 최대 4건 (출발지 다양성 유지)
    - 정렬은 목적지별 라운드로빈이라 첫 화면에 여러 도시가 섞여 보인다.
    """
    by_route: dict[tuple, list[dict]] = {}
    for d in raw_deals:
        by_route.setdefault((d["origin"], d["destination_code"]), []).append(d)
    picked = []
    for route_deals in by_route.values():
        route_deals.sort(key=lambda d: (d["price_krw"], d["depart_date"]))
        chosen = [route_deals[0]]
        for d in route_deals[1:]:
            if len(chosen) >= 2:
                break
            first = chosen[0]
            if d["depart_date"][:7] == first["depart_date"][:7]:
                continue
            price_gap = abs(d["price_krw"] - first["price_krw"]) / first["price_krw"]
            day_gap = abs((dt.date.fromisoformat(d["depart_date"]) - dt.date.fromisoformat(first["depart_date"])).days)
            if price_gap >= 0.05 or day_gap >= 45:
                chosen.append(d)
        picked.extend(chosen)
    # 목적지 전체 상한 4건 (저렴한 순)
    by_dest: dict[str, list[dict]] = {}
    for d in sorted(picked, key=lambda d: d["price_krw"]):
        by_dest.setdefault(d["destination_code"], []).append(d)
    capped = [d for ds in by_dest.values() for d in ds[:4]]
    # 목적지 라운드로빈: 도시별 최저가 순으로 한 장씩 번갈아 배치
    groups: dict[str, list[dict]] = {}
    for d in sorted(capped, key=lambda d: d["price_krw"]):
        groups.setdefault(d["destination_code"], []).append(d)
    ordered_groups = sorted(groups.values(), key=lambda ds: ds[0]["price_krw"])
    out = []
    while any(ordered_groups):
        for g in ordered_groups:
            if g:
                out.append(g.pop(0))
    return out

def value_score(d: dict) -> float:
    """TOP 특가 참고 점수: (예시 카드만) 할인폭 + 연차 적음 + 직항 + 주말 + 출발 임박(30일 내)."""
    score = float(abs(min(d["discount_pct"] or 0, 0)))
    score += {0: 12, 1: 8, 2: 4}.get(d["leave_days"], 0)
    if d["direct"]:
        score += 4
    if d["weekend"]:
        score += 3
    if d["dday"] is not None and 0 <= d["dday"] <= 30:
        score += 5
    return round(score, 2)


# 노선 인기도 가중치: 한국 출발 수요가 큰 목적지일수록 높다(오사카·도쿄·후쿠오카·다낭 등).
ROUTE_POPULARITY = {"KIX": 10, "NRT": 10, "HND": 10, "FUK": 9, "DAD": 9, "BKK": 8,
                    "TPE": 8, "OKA": 7, "CEB": 7, "SGN": 6, "HAN": 6, "HKG": 6}

def top3_score(d: dict, route_median: float) -> tuple[float, str]:
    """실제 TOP 3 선정 점수와 근거 문구.

    기준: ① 같은 노선 수집 가격 평균 대비 할인폭(최대 30점)
          ② 실제 가격 자체가 낮을수록(25만 원 이하 15점 → 60만 원 이상 0점)
          ③ 노선 인기도(최대 10점) ④ 연차 적음·주말·직항(최대 15점)
    """
    below = max(0.0, (route_median - d["price_krw"]) / route_median * 100) if route_median else 0.0
    score = min(below, 30.0)
    score += max(0.0, min(15.0, (600000 - d["price_krw"]) / 350000 * 15))
    score += ROUTE_POPULARITY.get(d.get("destination_code", ""), 4)
    score += {0: 8, 1: 5, 2: 2}.get(d.get("leave_days", 3), 0)
    if d.get("weekend"): score += 4
    if d.get("direct"): score += 3
    reason = f"같은 노선 수집 평균 {fmt_price(int(route_median))}원보다 {below:.0f}% 저렴" if below >= 1 else "실제 가격·노선 인기도 기준"
    return round(score, 2), reason

def select_top_picks(deals: list[dict], n: int = TOP_PICK_COUNT, max_per_region: int = 1) -> list[dict]:
    """실제 수집 데이터에서만 TOP 3를 고른다. 목적지가 겹치지 않게 한다."""
    live = [d for d in deals if not d["is_demo"] and d.get("price_krw")]
    by_route: dict[tuple, list[int]] = {}
    for d in live:
        by_route.setdefault((d["origin"], d["destination_code"]), []).append(d["price_krw"])
    medians = {k: sum(prices) / len(prices) for k, prices in by_route.items()}
    for d in live:
        d["top_score"], d["top_reason"] = top3_score(d, medians[(d["origin"], d["destination_code"])])
    ordered = sorted(live, key=lambda d: (-d["top_score"], d["price_krw"], d["depart_date"], d["id"]))
    picked, seen_dest = [], set()
    for d in ordered:
        if d["destination_code"] in seen_dest: continue
        picked.append(d); seen_dest.add(d["destination_code"])
        if len(picked) >= n: break
    if len(picked) < n:  # 목적지가 부족하면 남은 실제 카드로 채운다
        for d in ordered:
            if d not in picked: picked.append(d)
            if len(picked) >= n: break
    return picked[:n]


def decorate(raw: dict, cfg: dict, holidays: set[dt.date], generated_at: str, today: dt.date) -> dict:
    validate_raw_deal(raw)
    dep = dt.date.fromisoformat(raw["depart_date"])
    ret = dt.date.fromisoformat(raw["return_date"])
    updated_iso = raw.get("collected_at") or generated_at
    d = dict(raw)
    d.update({
        "origin_name": ORIGINS[raw["origin"]],
        "region_name": REGIONS[raw["region"]],
        "month": raw["depart_date"][:7],
        # 실제 수집 카드의 avg_price_krw는 수집 가격들의 중앙값이라 30일 평균이 아니다.
        # 근거 없는 평균·할인율을 보이지 않도록 실제 카드에서는 비운다(예시 카드 내부 계산용으로만 유지).
        "discount_pct": discount_pct(raw["price_krw"], raw["avg_price_krw"]) if raw["is_demo"] else None,
        "weekend": includes_weekend(dep, ret),
        "holiday": includes_holiday(dep, ret, holidays),
        "leave_days": count_leave_days(dep, ret, holidays),
        "airline_color": AIRLINE_COLORS.get(raw["airline"], DEFAULT_AIRLINE_COLOR),
        "dday": (dep - today).days,
        "updated_iso": updated_iso,
        "updated_short": fmt_updated_short(updated_iso),
    })
    d.pop("collected_at", None)
    if not raw["is_demo"]:
        d["avg_price_krw"] = None
    deal_for_links = dict(d)
    deal_for_links["origin_ko"] = ORIGINS[raw["origin"]]
    links = deeplinks.build_links(deal_for_links, cfg)
    deeplinks.validate_links(links)
    d["links"] = links
    d["search"] = " ".join([
        d["origin_name"], raw["origin"], raw["destination"], raw["destination_en"], raw["destination_code"],
        raw["country"], d["region_name"], raw["airline"], raw["airline_code"], d["month"],
    ]).lower()
    d["score"] = value_score(d)
    return d


# ---------------------------------------------------------------------------
# HTML 조각 (assets/app.js의 cardHTML/pickHTML과 같은 구조를 유지할 것)
# ---------------------------------------------------------------------------

def _e(v) -> str:
    return html.escape(str(v), quote=True)


def _rel(link: dict) -> str:
    return "noopener sponsored" if link.get("affiliate") else "noopener"


def render_badges(d: dict) -> str:
    out = []
    if d["weekend"]:
        out.append('<span class="bd bd-weekend">☀️ 주말포함</span>')
    if d["holiday"]:
        out.append('<span class="bd bd-holiday">🎌 연휴포함</span>')
    if d["leave_days"] == 0:
        out.append('<span class="bd bd-leave0">🗓️ 연차 0일</span>')
    else:
        out.append(f'<span class="bd bd-leave">🗓️ 연차 {d["leave_days"]}일</span>')
    if d.get("is_new"):
        out.append('<span class="bd bd-new">🆕 신규</span>')
    ch=d.get("price_change_krw")
    if isinstance(ch,int) and ch<0:
        out.append(f'<span class="bd bd-drop">▼ {fmt_price(-ch)}원 하락</span>')
    elif isinstance(ch,int) and ch>0:
        out.append(f'<span class="bd bd-rise">▲ {fmt_price(ch)}원 상승</span>')
    if d["origin"]!="ICN":
        out.append('<span class="bd bd-local">지방 출발</span>')
    out.append('<span class="bd bd-direct">직항</span>' if d["direct"] else '<span class="bd bd-stop">경유</span>')
    out.append('<span class="bd bd-bag">수하물 포함</span>' if d["baggage_included"] else '<span class="bd bd-bag">수하물 별도</span>')
    return "".join(out)


def render_dday(d: dict) -> str:
    n = d["dday"]
    if n is None or n < 0:
        return '<span class="dday" hidden>마감</span>'
    soon = " is-soon" if n <= 14 else ""
    label = "D-DAY" if n == 0 else f"D-{n}"
    return f'<span class="dday{soon}">{label}</span>'


def render_card(d: dict, hidden: bool = False) -> str:
    L = d["links"]
    compare = "".join(
        f'<a href="{_e(c["href"])}" target="_blank" rel="{_rel(c)}" data-link="compare-{_e(c["provider"])}">{_e(c["name"])}</a>'
        for c in L.get("compare", [])
    )
    h = " hidden" if hidden else ""
    flight = L["flight"]
    hotel = L["hotel"]
    tour = L["tour"]
    return (
        f'<article class="card" data-id="{_e(d["id"])}" data-region="{_e(d["region"])}" data-origin="{_e(d["origin"])}" '
        f'data-month="{_e(d["month"])}" data-price="{0 if d["is_demo"] else d["price_krw"]}" data-discount="0" '
        f'data-depart="{_e(d["depart_date"])}" data-direct="{1 if d["direct"] else 0}" data-weekend="{1 if d["weekend"] else 0}" '
        f'data-holiday="{1 if d["holiday"] else 0}" data-leave="{d["leave_days"]}" data-nights="{d["nights"]}"{h}>'
        '<div class="card-top">'
        '<div class="route">'
        f'<span class="route-main"><span>{_e(d["origin_name"])}</span><span class="arrow" aria-hidden="true">→</span><span>{_e(d["destination"])}</span></span>'
        f'<span class="route-codes">{_e(d["origin"])} → {_e(d["destination_code"])} · {_e(d["country"])}</span>'
        '</div>'
        f'<span class="airline"><i class="al-dot" style="--airline:{_e(d["airline_color"])}"></i>{_e(d["airline"])}</span>'
        '</div>'
        f'<p class="card-dates"><b>{md_weekday(d["depart_date"])}</b><span aria-hidden="true">~</span><b>{md_weekday(d["return_date"])}</b>'
        f'<span class="nights">· {d["nights"]}박 {d["days"]}일</span>{render_dday(d)}</p>'
        f'<div class="badges">{render_badges(d)}</div>'
        '<div class="price-row">'
        + ('<div><p class="price"><b>가격 확인</b></p><p class="price-meta">예시 일정 · 실제 운임은 판매처에서 확인</p></div>'
           '<p class="avg"><span>실제 수집 전</span></p>' if d["is_demo"] else
           f'<div><p class="price"><b class="num">{fmt_price(d["price_krw"])}</b><span>원</span></p><p class="price-meta">성인 1인 왕복 · 세금 포함</p></div>')
        + '</div>'
        '<div class="card-meta">'
        f'<span class="src-badge {"demo" if d["is_demo"] else "live"}">{_e(d["source"])}</span>'
        f'<span>갱신 {_e(d["updated_short"])}</span>'
        '</div>'
        '<div class="card-cta">'
        f'<a class="btn primary" href="{_e(flight["href"])}" target="_blank" rel="{_rel(flight)}" data-link="flight">항공권 확인하기 <span class="arr" aria-hidden="true">→</span></a>'
        '<div class="cta-sub">'
        f'<a class="btn ghost" href="{_e(hotel["href"])}" target="_blank" rel="{_rel(hotel)}" data-link="hotel">🛏 같은 날짜 호텔</a>'
        f'<a class="btn ghost" href="{_e(tour["href"])}" target="_blank" rel="{_rel(tour)}" data-link="tour">🎫 현지 투어·티켓</a>'
        '</div>'
        f'<details class="compare"><summary>다른 곳에서도 비교</summary><div class="compare-links">{compare}</div></details>'
        '</div>'
        '</article>'
    )


def render_pick(d: dict, rank: int) -> str:
    flight = d["links"]["flight"]
    tags = []
    tags.append('<i>연차 0일</i>' if d["leave_days"] == 0 else f'<i>연차 {d["leave_days"]}일</i>')
    if d["weekend"]:
        tags.append("<i>주말</i>")
    if d["holiday"]:
        tags.append("<i>연휴</i>")
    tags.append("<i>직항</i>" if d["direct"] else "<i>경유</i>")
    pick_price = ('<span class="pick-price"><b>가격 확인</b></span>' if d["is_demo"]
                  else f'<span class="pick-price"><b>{fmt_price(d["price_krw"])}</b><span>원 · 1인 왕복</span></span>')
    return (
        f'<a class="pick" href="{_e(flight["href"])}" target="_blank" rel="{_rel(flight)}" data-id="{_e(d["id"])}" data-link="flight">'
        f'<span class="pick-rank">TOP {rank} · {_e(d["region_name"])}</span>'
        f'<span class="pick-disc">{_e(d.get("top_reason", "실제 수집"))}</span>'
        f'<span class="pick-route">{_e(d["origin_name"])} → {_e(d["destination"])}'
        f'<small>{_e(d["airline"])} · {d["nights"]}박 {d["days"]}일{" · 실제 운임은 판매처에서 확인" if d["is_demo"] else ""}</small></span>'
        f'<span class="pick-dates">{md_weekday(d["depart_date"])} ~ {md_weekday(d["return_date"])}</span>'
        f'<span class="pick-tags">{"".join(tags)}</span>'
        f'{pick_price}'
        f'<span class="pick-foot"><span>호텔·투어도 비교</span><span class="go">항공권 확인하기 →</span></span>'
        '</a>'
    )


def render_month_chips(deals: list[dict]) -> str:
    months = sorted({d["month"] for d in deals})
    years = {m[:4] for m in months}
    out = ['<button type="button" class="chip is-on" data-value="ALL" aria-pressed="true">전체</button>']
    for m in months:
        y, mo = m.split("-")
        label = f"{int(mo)}월" if len(years) == 1 else f"{y[2:]}.{int(mo)}월"
        out.append(f'<button type="button" class="chip" data-value="{m}" aria-pressed="false">{label}</button>')
    return "".join(out)


def render_faq() -> str:
    parts = []
    for i, f in enumerate(FAQS, 1):
        parts.append(
            f'<details{" open" if i == 1 else ""}><summary>{_e(f["q"])}</summary><p>{f["a"]}</p></details>'
        )
    return "".join(parts)


def build_jsonld(canonical: str) -> str:
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "name": "에어득템",
                "url": canonical,
                "inLanguage": "ko-KR",
                "description": DESC,
            },
            {
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": f["q"],
                        "acceptedAnswer": {
                            "@type": "Answer",
                            "text": re.sub(r"<[^>]+>", "", f["a"]).replace("‘", "'").replace("’", "'"),
                        },
                    }
                    for f in FAQS
                ],
            },
        ],
    }
    return json.dumps(graph, ensure_ascii=False, indent=1).replace("<", "\\u003c")


def json_script_safe(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def build_demo_banner(mode: str, live_n: int, demo_n: int) -> str:
    if mode == "live":
        return ""
    if mode == "mixed":
        msg = (
            f"<b>실제 수집 {live_n}건과 ‘예시 데이터’ {demo_n}건이 함께 있습니다.</b> "
            "‘예시 데이터’ 배지가 붙은 카드는 실제 운임이 아닌 미리보기 값입니다. 최종 가격은 판매처에서 확인하세요."
        )
    else:
        msg = (
            "<b>지금은 화면 미리보기용 ‘예시 데이터’입니다.</b> "
            "예시 가격은 숨겨 두었으며, 실제 운임은 판매처에서 확인하세요. 공식 제휴 API가 연결되면 실제 수집 가격으로 바뀝니다."
        )
    return (
        '<div class="demo-banner" role="note">'
        '<div class="wrap"><span class="ico" aria-hidden="true">🧪</span>'
        f'<span class="txt">{msg}</span></div></div>'
    )


# ---------------------------------------------------------------------------
# 빌드
# ---------------------------------------------------------------------------

def read_template(name: str) -> str:
    return (BASE_DIR / "templates" / name).read_text(encoding="utf-8")


def fill_template(tpl: str, values: dict[str, str]) -> str:
    out = tpl
    for k, v in values.items():
        out = out.replace(f"%%{k}%%", v)
    leftover = re.findall(r"%%[A-Z0-9_]+%%", out)
    if leftover:
        raise ValueError(f"치환되지 않은 템플릿 토큰: {sorted(set(leftover))}")
    return out


def build() -> dict[str, str]:
    """산출물 {상대경로: 내용} 을 만들어 돌려준다(파일 쓰기는 write_outputs에서)."""
    seed = load_json(BASE_DIR / "data" / "flights.json")
    collected_path = BASE_DIR / "data" / "collected.json"
    collected = load_json(collected_path) if collected_path.exists() else None
    if not (collected or {}).get("deals"):
        api_path = BASE_DIR / "data" / "api-flights.json"
        if api_path.exists():
            api = load_json(api_path)
            if api.get("deals"):
                collected = {"generated_at": api.get("collected_at"), "deals": api["deals"]}
    cfg_raw = load_json(BASE_DIR / "config" / "affiliates.json")
    cfg = deeplinks.apply_env_overrides(cfg_raw)
    holidays = load_holidays()

    deals_raw, mode, generated_at, _sources = merge_sources(seed, collected or {})
    if not deals_raw:
        raise ValueError("표시할 특가가 0건입니다. 빌드를 중단합니다.")
    today = parse_dt(generated_at).date()

    deals = [decorate(r, cfg, holidays, generated_at, today) for r in dedupe_deals(deals_raw)]
    ids = [d["id"] for d in deals]
    if len(ids) != len(set(ids)):
        raise ValueError("중복된 deal id가 있습니다")

    site = cfg["site"]
    base = site["base_url"] if site["base_url"].endswith("/") else site["base_url"] + "/"
    canonical = base
    og_image = base + "assets/og-card.png"
    updated_at = fmt_updated(generated_at)
    updated_iso = parse_dt(generated_at).isoformat()
    updated_date = today.isoformat()

    top = select_top_picks(deals)
    cards = "\n".join(render_card(d, hidden=(i >= PAGE_SIZE)) for i, d in enumerate(deals))
    picks = "\n".join(render_pick(d, i + 1) for i, d in enumerate(top))
    zero_leave = sum(1 for d in deals if d["leave_days"] == 0)

    live_n = sum(1 for d in deals if not d["is_demo"])
    demo_n = sum(1 for d in deals if d["is_demo"])

    payload_deals = []
    for d in deals:
        pd = dict(d)
        if pd["is_demo"]:
            pd["price_krw"] = None
            pd["avg_price_krw"] = None
            pd["discount_pct"] = None
        payload_deals.append(pd)
    payload = {
        "generated_at": generated_at,
        "data_mode": mode,
        "deals": payload_deals,
        "meta": {
            "page_size": PAGE_SIZE,
            "origin_names": ORIGINS,
            "region_names": REGIONS,
        },
    }

    data_basis = (
        "가격은 수집 시점의 성인 1인 왕복·세금 포함 운임입니다. 위탁 수하물·좌석 지정·기내식 등 부가 요금은 포함되지 않습니다. "
        "특가는 수시로 바뀌므로 결제 직전 판매처 화면의 최종 금액을 확인하세요. 최근 30일 운임 이력이 아직 없어 ‘평소 평균’·할인율은 표시하지 않습니다. "
        "좌석·연차 계산은 2027년 관공서 공휴일(월력요항) 기준입니다."
    )
    if mode == "demo":
        data_basis = "현재 모든 카드는 ‘예시 데이터’이며 실제 운임이 아닙니다. " + data_basis

    index_html = fill_template(read_template("index.html"), {
        "TITLE": _e(TITLE),
        "OG_TITLE": _e(OG_TITLE),
        "DESC": _e(DESC),
        "CANONICAL": _e(canonical),
        "OG_IMAGE": _e(og_image),
        "JSONLD": build_jsonld(canonical),
        "DATA_MODE": mode,
        "DEMO_BANNER": build_demo_banner(mode, live_n, demo_n),
        "UPDATED_AT": updated_at,
        "UPDATED_SHORT": fmt_updated_short(generated_at),
        "UPDATED_ISO": updated_iso,
        "SITE_NAME": "에어득템",
        "SISTER_URL": _e(site["sister_url"]),
        "CONTACT_EMAIL": _e(site["contact_email"]),
        "DISCLOSURE": _e(cfg["disclosure"]),
        "DATA_BASIS_NOTE": _e(data_basis),
        "STAT_COUNT": str(len(deals)),
        "STAT_LIVE_COUNT": str(live_n),
        "STAT_ZERO_LEAVE": str(zero_leave),
        "MONTH_CHIPS": render_month_chips(deals),
        "TOP_PICKS": picks,
        "CARDS": cards,
        "FAQ_HTML": render_faq(),
        "DEAL_JSON": json_script_safe(payload),
    })

    common_doc = {
        "CANONICAL": _e(base),
        "UPDATED_DATE": updated_date,
        "CONTACT_EMAIL": _e(site["contact_email"]),
        "DISCLOSURE": _e(cfg["disclosure"]),
    }
    privacy_html = fill_template(read_template("privacy.html"), common_doc)
    terms_html = fill_template(read_template("terms.html"), common_doc)

    urls = [canonical, canonical + "privacy.html", canonical + "terms.html"]
    priorities = ["1.0", "0.3", "0.3"]
    url_xml = "\n".join(
        f"  <url>\n    <loc>{html.escape(u)}</loc>\n    <lastmod>{updated_date}</lastmod>\n    <priority>{p}</priority>\n  </url>"
        for u, p in zip(urls, priorities)
    )
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{url_xml}\n</urlset>\n"
    )

    robots = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /scripts/\n"
        "Disallow: /templates/\n"
        "Disallow: /tests/\n"
        "Disallow: /config/\n"
        "Disallow: /data/\n"
        f"Sitemap: {base}sitemap.xml\n"
    )

    return {
        "index.html": index_html,
        "privacy.html": privacy_html,
        "terms.html": terms_html,
        "sitemap.xml": sitemap,
        "robots.txt": robots,
        "data/deals.json": json.dumps(payload, ensure_ascii=False, indent=1) + "\n",
    }


def write_outputs(outputs: dict[str, str]) -> list[str]:
    written = []
    for rel, content in outputs.items():
        path = BASE_DIR / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        written.append(rel)
    return written


def check_outputs(outputs: dict[str, str]) -> list[str]:
    diffs = []
    for rel, content in outputs.items():
        path = BASE_DIR / rel
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            diffs.append(rel)
    return diffs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="에어득템 정적 사이트 빌더")
    ap.add_argument("--check", action="store_true", help="산출물이 저장된 내용과 같은지 확인만 한다")
    args = ap.parse_args(argv)

    outputs = build()
    if args.check:
        diffs = check_outputs(outputs)
        if diffs:
            print("빌드 결과가 저장된 파일과 다릅니다: " + ", ".join(diffs), file=sys.stderr)
            return 1
        print("OK: 산출물이 최신입니다.")
        return 0
    written = write_outputs(outputs)
    print(f"빌드 완료: {len(written)}개 파일 — " + ", ".join(written))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

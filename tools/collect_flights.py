#!/usr/bin/env python3
"""에어득템 항공 운임 수집기 뼈대.

1순위: 마이리얼트립 마케팅 파트너 API (Bearer 키)
2순위: Travelpayouts Aviasales Data API (캐시 가격, 토큰)
키는 환경변수/GitHub Secrets에서만 읽는다. 코드에 키를 넣지 않는다.
키가 없으면 빈 결과와 사유를 JSON에 남기고 종료한다(예시 가격을 만들지 않는다).
"""
import json, os, sys, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta

ROUTES = json.load(open(os.path.join(os.path.dirname(__file__), "routes.json"), encoding="utf-8"))
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "api-flights.json")  # 기존 예시 시드(data/flights.json)를 덮지 않는다

def now_kst():
    return datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="minutes")

def fetch_myrealtrip(route, key):
    # TODO: 키 발급 후 docs.myrealtrip.com에서 정확한 경로/파라미터 확인.
    # 공개 문서 기준 후보: GET https://partner-ext-api.myrealtrip.com/v1/products/flight/calendar
    # 파라미터 주의: fromCityCode/toCityCode에는 도시코드가 아니라 공항코드(ICN 등)를 넣는다.
    params = urllib.parse.urlencode({
        "fromCityCode": route["from"], "toCityCode": route["to"],
    })
    req = urllib.request.Request(
        f"https://partner-ext-api.myrealtrip.com/v1/products/flight/calendar?{params}",
        headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))

def fetch_travelpayouts(route, token, marker):
    month = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m")
    params = urllib.parse.urlencode({
        "origin": route["from"], "destination": route["to"],
        "departure_at": month, "one_way": "false", "currency": "krw",
        "sorting": "price", "limit": 5,
    })
    req = urllib.request.Request(
        f"https://api.travelpayouts.com/aviasales/v3/prices_for_dates?{params}",
        headers={"X-Access-Token": token, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    deals = []
    for item in data.get("data", []):
        link = item.get("link", "")
        deals.append({
            "route": route["label"], "from": route["from"], "to": route["to"],
            "price_krw": item.get("price"), "airline": item.get("airline"),
            "departure_at": item.get("departure_at"), "return_at": item.get("return_at"),
            "trip_type": "왕복" if item.get("return_at") else "편도",
            "transfers": item.get("transfers"),
            "conditions": "캐시 가격(최근 48시간 검색 기준), 최종 가격은 링크에서 확인",
            "baggage": "미확인",
            "link": ("https://www.aviasales.com" + link + (f"&marker={marker}" if marker else "")) if link else None,
            "source": "travelpayouts", "collected_at": now_kst(),
        })
    return deals

def main():
    mrt_key = os.environ.get("MYREALTRIP_API_KEY", "")
    tp_token = os.environ.get("TRAVELPAYOUTS_TOKEN", "")
    tp_marker = os.environ.get("TRAVELPAYOUTS_MARKER", "")
    deals, errors = [], []
    if not mrt_key and not tp_token:
        errors.append("API 키 없음: GitHub Secrets에 MYREALTRIP_API_KEY 또는 TRAVELPAYOUTS_TOKEN 등록 필요")
    for route in ROUTES:
        try:
            if mrt_key:
                raw = fetch_myrealtrip(route, mrt_key)
                # TODO: 실제 응답 구조 확인 후 deals 변환 코드 작성. 원본을 그대로 노출하지 않는다.
                errors.append(f"{route['label']}: 마이리얼트립 응답 구조 확인 필요 (키 발급 후 1회 점검)")
                # 응답 원본은 로그에 남기지 않는다
            elif tp_token:
                deals.extend(fetch_travelpayouts(route, tp_token, tp_marker))
        except Exception as e:
            errors.append(f"{route['label']}: {type(e).__name__} {e}")
    out = {"collected_at": now_kst(), "deals": deals, "errors": errors}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"deals={len(deals)} errors={len(errors)}")

if __name__ == "__main__":
    main()

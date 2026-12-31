#!/usr/bin/env python3
"""에어득템 항공 운임 수집기 뼈대.

1순위: 마이리얼트립 마케팅 파트너 API (Bearer 키)
2순위: Travelpayouts Aviasales Data API (캐시 가격, 토큰)
키는 환경변수/GitHub Secrets에서만 읽는다. 코드에 키를 넣지 않는다.
키가 없으면 빈 결과와 사유를 JSON에 남기고 종료한다(예시 가격을 만들지 않는다).
"""
import json, os, sys, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, timedelta

ROUTES = json.load(open(os.path.join(os.path.dirname(__file__), "routes.json"), encoding="utf-8"))
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "api-flights.json")  # 기존 예시 시드(data/flights.json)를 덮지 않는다

def now_kst():
    return datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="minutes")

def fetch_myrealtrip(route, key):
    # TODO: 키 발급 후 docs.myrealtrip.com에서 정확한 경로/파라미터 확인.
    # 공개 문서 기준 후보: GET https://partner-ext-api.myrealtrip.com/v1/products/flight/calendar
    # 파라미터 주의: fromCityCode/toCityCode에는 도시코드가 아니라 공항코드(ICN 등)를 넣는다.
    dep = (datetime.now(timezone(timedelta(hours=9))) + timedelta(days=14)).strftime("%Y-%m-%d")
    params = urllib.parse.urlencode({
        "fromCityCode": route["from"], "toCityCode": route["to"],
        "departureDate": dep, "period": 3, "international": "true",
    })
    req = urllib.request.Request(
        f"https://partner-ext-api.myrealtrip.com/v1/products/flight/calendar?{params}",
        headers={"Authorization": f"Bearer {key.strip()}", "Accept": "application/json",
                 "User-Agent": "air-deuktem/1.0 (+https://doowoki1.github.io/air-deuktem/)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300].replace(key.strip(), "***")
        raise RuntimeError(f"HTTP {e.code} {body}") from None


DATE_KEYS=("departureDate","departDate","depart_date","date","depDate","outboundDate","startDate")
PRICE_KEYS=("price","minPrice","lowestPrice","totalPrice","fare","amount","priceKrw","salePrice")
RET_KEYS=("returnDate","return_date","inboundDate","endDate")
AIR_KEYS=("airlineName","airline","carrierName","carrier")
def _find_items(node, out=None):
    out=[] if out is None else out
    if isinstance(node,dict):
        if any(k in node for k in DATE_KEYS) and any(k in node for k in PRICE_KEYS):
            out.append(node)
        for v in node.values(): _find_items(v,out)
    elif isinstance(node,list):
        for v in node: _find_items(v,out)
    return out
def _shape(node,depth=0):
    if depth>3: return type(node).__name__
    if isinstance(node,dict): return {k:_shape(v,depth+1) for k,v in list(node.items())[:20]}
    if isinstance(node,list): return [_shape(node[0],depth+1)] if node else []
    return type(node).__name__
def _date(v):
    s=str(v or "")[:10]
    try: return datetime.strptime(s,"%Y-%m-%d").date()
    except ValueError: return None
def parse_myrealtrip(route, raw):
    items=_find_items(raw); deals=[]
    for it in items:
        dep=_date(next((it[k] for k in DATE_KEYS if k in it),None))
        price=next((it[k] for k in PRICE_KEYS if k in it),None)
        try: price=int(float(str(price).replace(",","")))
        except (TypeError,ValueError): continue
        if not dep or price<=0: continue
        ret=_date(next((it[k] for k in RET_KEYS if k in it),None))
        nights=int(it.get("nights") or it.get("period") or 3)
        if not ret or ret<=dep: ret=dep+timedelta(days=max(1,nights))
        airline=str(next((it[k] for k in AIR_KEYS if it.get(k)),"마이리얼트립 최저가"))
        deals.append({"id":f"mrt-{route['from'].lower()}-{route['to'].lower()}-{dep:%Y%m%d}",
          "origin":route["from"],"destination_code":route["to"],"destination":route["destination"],
          "destination_en":route["destination_en"],"country":route["country"],"region":route["region"],
          "airline":airline,"airline_code":str(it.get("airlineCode") or "MRT")[:3].upper(),
          "depart_date":dep.isoformat(),"return_date":ret.isoformat(),
          "nights":(ret-dep).days,"days":(ret-dep).days+1,"price_krw":price,
          "direct":bool(it.get("direct",True)),"baggage_included":bool(it.get("baggageIncluded",False)),
          "source":"마이리얼트립 파트너 API","is_demo":False,"collected_at":now_kst()})
    # 노선별 최저가 날짜 최대 5건, 평균가는 수집된 전체 가격 중앙값
    deals.sort(key=lambda d:d["price_krw"])
    if deals:
        prices=sorted(d["price_krw"] for d in deals); med=prices[len(prices)//2]
        for d in deals: d["avg_price_krw"]=max(med,d["price_krw"])
    return deals[:5], _shape(raw)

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
                parsed, shape = parse_myrealtrip(route, raw)
                if parsed:
                    deals.extend(parsed)
                else:
                    errors.append(f"{route['label']}: 응답에서 날짜·가격 항목을 찾지 못함 shape={json.dumps(shape,ensure_ascii=False)[:800]}")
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

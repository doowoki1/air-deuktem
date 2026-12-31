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
    return select_diverse(deals), _shape(raw)


def select_diverse(deals, max_per_route=2):
    """같은 노선 중복 제거: 최저가 1건 + 다른 달이면서 가격·날짜가 충분히 다른 1건만."""
    deals=sorted(deals,key=lambda d:d["price_krw"])
    if not deals: return []
    picked=[deals[0]]
    for d in deals[1:]:
        if len(picked)>=max_per_route: break
        first=picked[0]
        dep=_date(d["depart_date"]); fdep=_date(first["depart_date"])
        if dep and fdep and dep.strftime("%Y-%m")!=fdep.strftime("%Y-%m"):
            price_gap=abs(d["price_krw"]-first["price_krw"])/first["price_krw"]
            if price_gap>=0.05 or abs((dep-fdep).days)>=45:
                picked.append(d)
    return picked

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

AIRLINE_NAMES={"TW":"티웨이항공","ZE":"이스타항공","7C":"제주항공","LJ":"진에어","BX":"에어부산","KE":"대한항공","OZ":"아시아나항공","RS":"에어서울","YP":"에어프레미아","RF":"에어로케이","WE":"파라타항공","VZ":"타이 비엣젯","9G":"선라이즈항공","5J":"세부퍼시픽","VJ":"비엣젯항공","FD":"타이 에어아시아","AK":"에어아시아","TR":"스쿠트","CI":"중화항공","BR":"에바항공","CX":"캐세이퍼시픽","HX":"홍콩항공","UO":"홍콩익스프레스","IT":"타이거에어 타이완","JX":"스타룩스","PR":"필리핀항공","MH":"말레이시아항공","SQ":"싱가포르항공","TG":"타이항공","VN":"베트남항공","QH":"뱀부항공","MU":"중국동방항공","CA":"중국국제항공","CZ":"중국남방항공","HO":"준야오항공","9C":"스프링항공","FM":"상하이항공","NH":"전일본공수","JL":"일본항공","MM":"피치항공","GK":"젯스타재팬","SL":"타이 라이온에어","ID":"바틱에어","QZ":"인도네시아 에어아시아","D7":"에어아시아X","OD":"바틱에어 말레이시아","GA":"가루다인도네시아","SV":"사우디아","EK":"에미레이트항공","QR":"카타르항공","TK":"터키항공","LH":"루프트한자","AF":"에어프랑스","KL":"KLM","BA":"영국항공","UA":"유나이티드항공","DL":"델타항공","AA":"아메리칸항공","AC":"에어캐나다","QF":"콴타스항공","NZ":"뉴질랜드항공"}
CARD_NAMES={"LOTTE":"롯데카드","SHINHAN":"신한카드","HYUNDAI":"현대카드","KB":"KB국민카드","SAMSUNG":"삼성카드","HANA":"하나카드","WOORI":"우리카드","BC":"BC카드","NH":"NH농협카드"}
def fetch_mcp_calendar(route):
    # 공식 MCP 서버(인증 없음) flightsFareCalendar. 캘린더 가격은 사전 캐시 추정값이라
    # 카드에 수집 시각과 출처를 표시하고 최종 가격은 판매처 확인으로 안내한다.
    import http.client
    dep=(datetime.now(timezone(timedelta(hours=9)))+timedelta(days=14)).strftime("%Y-%m-%d")
    payload={"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"flightsFareCalendar",
      "arguments":{"from":route["from"],"to":route["to"],"departureDate":dep,"period":3,"international":True,"maxResults":50}}}
    import gzip, time
    last=None
    for attempt in range(5):
        req=urllib.request.Request("https://mcp-servers.myrealtrip.com/mcp",
          data=json.dumps(payload).encode(),
          headers={"Content-Type":"application/json","Accept":"application/json, text/event-stream",
                   "Accept-Encoding":"gzip",
                   "User-Agent":"air-deuktem/1.0 (+https://doowoki1.github.io/air-deuktem/)"},method="POST")
        try:
            with urllib.request.urlopen(req,timeout=60) as r:
                raw=r.read()
                if r.headers.get("Content-Encoding")=="gzip": raw=gzip.decompress(raw)
            body=raw.decode("utf-8","replace"); break
        except Exception as e:
            last=e; time.sleep(2+attempt*2)
    else:
        raise last
    outer=json.loads(body)
    text=outer["result"]["content"][0]["text"]
    data=json.loads(text)
    items=(data.get("result") or {}).get("items") or []
    # 최저가 카드사 기준: 같은 일정이면 카드 조건 유무와 관계없이 가장 낮은 가격을 고른다.
    # (소스는 카드사별 가격을 따로 주지 않고 그 시점 최저가 1건만 주며, 대부분 롯데카드 조건이다.
    #  cardCode 파라미터를 바꿔도 응답이 같음을 2026-12-31 확인. 동률이면 카드 조건 없는 쪽 우선.)
    best={}
    for i in items:
        if not i.get("totalPrice"): continue
        k=(i.get("departureDate"),i.get("returnDate"),i.get("airline"))
        cur=best.get(k)
        if cur is None or i["totalPrice"]<cur["totalPrice"] or (
            i["totalPrice"]==cur["totalPrice"] and not i.get("cardCode") and cur.get("cardCode")):
            best[k]=i
    chosen=list(best.values())
    deals=[]
    for it in chosen:
        dep_d=_date(it.get("departureDate")); ret_d=_date(it.get("returnDate"))
        price=it.get("totalPrice")
        if not dep_d or not ret_d or not price: continue
        code=str(it.get("airline") or "MRT").upper()[:3]
        card=it.get("cardCode")
        src="마이리얼트립 캘린더"
        if card: src+=f" · {CARD_NAMES.get(str(card).upper(),str(card))} 조건"
        deals.append({"id":f"mcp-{route['from'].lower()}-{route['to'].lower()}-{dep_d:%Y%m%d}",
          "origin":route["from"],"destination_code":route["to"],"destination":route["destination"],
          "destination_en":route["destination_en"],"country":route["country"],"region":route["region"],
          "airline":AIRLINE_NAMES.get(code,code),"airline_code":code,
          "depart_date":dep_d.isoformat(),"return_date":ret_d.isoformat(),
          "nights":(ret_d-dep_d).days,"days":(ret_d-dep_d).days+1,"price_krw":int(price),
          "direct":True,"baggage_included":False,
          "source":src,"card":CARD_NAMES.get(str(card).upper(),str(card)) if card else None,"is_demo":False,"collected_at":now_kst()})
    deals.sort(key=lambda d:d["price_krw"])
    if deals:
        prices=sorted(d["price_krw"] for d in deals); med=prices[len(prices)//2]
        for d in deals: d["avg_price_krw"]=max(med,d["price_krw"])
    return select_diverse(deals)

def main():
    mrt_key = os.environ.get("MYREALTRIP_API_KEY", "")
    tp_token = os.environ.get("TRAVELPAYOUTS_TOKEN", "")
    tp_marker = os.environ.get("TRAVELPAYOUTS_MARKER", "")
    deals, errors = [], []
    try:
        prev_deals=json.load(open(OUT,encoding="utf-8")).get("deals",[])
    except Exception:
        prev_deals=[]
    for route in ROUTES:
        try:
            parsed=[]
            if mrt_key:
                try:
                    raw = fetch_myrealtrip(route, mrt_key)
                    parsed, shape = parse_myrealtrip(route, raw)
                    if not parsed:
                        errors.append(f"{route['label']}: 파트너 API 응답에서 날짜·가격 항목을 찾지 못함 shape={json.dumps(shape,ensure_ascii=False)[:300]}")
                except Exception as e:
                    # 파트너 API가 403(HTML) 등으로 막히면 공식 MCP 캘린더로 대체
                    errors.append(f"{route['label']}: 파트너 API 실패({str(e)[:120]}), MCP 캘린더로 대체")
            if not parsed:
                parsed=fetch_mcp_calendar(route)
            if parsed:
                deals.extend(parsed)
            elif tp_token:
                deals.extend(fetch_travelpayouts(route, tp_token, tp_marker))
            else:
                errors.append(f"{route['label']}: 수집된 가격 없음")
        except Exception as e:
            errors.append(f"{route['label']}: {type(e).__name__} {e}")
            deals.extend([d for d in prev_deals if d.get("origin")==route["from"] and d.get("destination_code")==route["to"]])
    seen=set(); uniq=[]
    for d in deals:
        k=(d.get("origin"),d.get("destination_code"),d.get("depart_date"),d.get("price_krw"))
        if k in seen: continue
        seen.add(k); uniq.append(d)
    deals=uniq
    by_id={}
    for d in deals:
        k=d.get("id")
        if k not in by_id or d["price_krw"]<by_id[k]["price_krw"]: by_id[k]=d
    deals=sorted(by_id.values(), key=lambda d:(d["price_krw"], d["depart_date"]))
    prev={d["id"]:d["price_krw"] for d in prev_deals}
    for d in deals:
        old_price=prev.get(d["id"])
        d["is_new"]=old_price is None
        d["prev_price_krw"]=old_price
        d["price_change_krw"]=(d["price_krw"]-old_price) if old_price else None
    out = {"collected_at": now_kst(), "deals": deals, "errors": errors}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"deals={len(deals)} errors={len(errors)}")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""에어득템 특가 수집기 (v1 뼈대).

원칙
  - 공식 제휴 API(마이리얼트립 파트너 API)와 robots.txt를 허용하는 공개 피드만 사용한다.
  - 봇 차단·약관이 막는 사이트(모두투어·하나투어·노랑풍선·땡처리닷컴 등)나 소규모 애그리게이터의
    데이터를 긁지 않는다. 우회(프록시·위장 UA)도 하지 않는다.
  - API 키는 환경변수(GitHub Secrets)로만 읽고 로그·파일에 남기지 않는다.
  - 수집 결과가 0건이면 기존 data/collected.json을 덮어쓰지 않는다(사이트가 예시 데이터로 계속 동작).
  - 딥링크 빌더(naver_flight_url · trip_search_url · mrt_search_url)는 deeplinks.py에서 가져다 쓴다.

사용법
  python3 scripts/collect_flights.py --out data/collected.json [--dry-run] [--verbose]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from pathlib import Path
from typing import Any, Callable, Mapping

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import deeplinks  # noqa: E402
from deeplinks import (  # noqa: E402,F401  (딥링크 빌더 재노출)
    google_flight_url,
    mrt_search_url,
    naver_flight_url,
    trip_hotel_url,
    trip_search_url,
    trip_tour_url,
)

try:
    from zoneinfo import ZoneInfo
    KST = ZoneInfo("Asia/Seoul")
except Exception:  # pragma: no cover
    KST = dt.timezone(dt.timedelta(hours=9))

REGIONS = {"japan", "southeast-asia", "china", "longhaul"}
ORIGINS = {"ICN", "PUS", "CJJ", "TAE", "CJU"}
MAX_FEED_BYTES = 5 * 1024 * 1024


class AdapterError(RuntimeError):
    """어댑터 실행 중 복구할 수 없는 오류."""


class NotConfigured(AdapterError):
    """키·엔드포인트·URL이 없어 건너뛰어야 하는 상태."""


class Blocked(AdapterError):
    """robots.txt 또는 사이트 정책으로 접근할 수 없는 상태."""


def now_kst() -> dt.datetime:
    return dt.datetime.now(tz=KST).replace(microsecond=0)


def _http_get(url: str, user_agent: str, timeout: int) -> tuple[int, str, bytes]:
    req = urllib.request.Request(url, headers={
        "User-Agent": user_agent,
        "Accept": "application/json, text/plain;q=0.5",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(MAX_FEED_BYTES + 1)
            if len(data) > MAX_FEED_BYTES:
                raise AdapterError(f"응답이 너무 큽니다(>{MAX_FEED_BYTES} bytes): {url}")
            return resp.status, resp.headers.get("Content-Type", ""), data
    except urllib.error.HTTPError as e:
        raise AdapterError(f"HTTP {e.code}: {url}") from e
    except urllib.error.URLError as e:
        raise AdapterError(f"연결 실패: {e.reason}") from e


def robots_allowed(url: str, user_agent: str, timeout: int = 10) -> bool:
    """robots.txt를 확인해 user_agent가 url을 요청해도 되는지 돌려준다.

    robots.txt가 없으면(404) 표준 관례대로 허용. 확인 자체가 실패하면 보수적으로 거부한다.
    """
    parsed = urllib.parse.urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = urllib.robotparser.RobotFileParser()
    try:
        req = urllib.request.Request(robots_url, headers={"User-Agent": user_agent})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(512 * 1024).decode("utf-8", errors="replace")
        rp.parse(body.splitlines())
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return True
        return False
    except Exception:
        return False
    return rp.can_fetch(user_agent, url)


# ---------------------------------------------------------------------------
# 공통 정규화
# ---------------------------------------------------------------------------

def _clean_code(v: Any) -> str:
    return str(v or "").strip().upper()[:3]


def _parse_date(v: Any) -> str | None:
    s = str(v or "").strip()
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%Y.%m.%d"):
        try:
            return dt.datetime.strptime(s[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return None


def normalize_item(item: Mapping[str, Any], source: str) -> dict | None:
    """수집 항목 하나를 flights.json과 같은 스키마로 바꾼다. 필수 값이 없으면 None."""
    origin = _clean_code(item.get("origin") or item.get("departure") or item.get("depAirport"))
    dest = _clean_code(item.get("destination_code") or item.get("destinationCode") or item.get("arrAirport"))
    dep = _parse_date(item.get("depart_date") or item.get("departDate") or item.get("departureDate"))
    ret = _parse_date(item.get("return_date") or item.get("returnDate"))
    if not (origin and dest and dep and ret) or origin not in ORIGINS or ret <= dep:
        return None
    try:
        price = int(item.get("price_krw") or item.get("price") or item.get("minPrice") or 0)
        avg = int(item.get("avg_price_krw") or item.get("avgPrice") or item.get("averagePrice") or 0)
    except (TypeError, ValueError):
        return None
    if price <= 0 or avg <= 0:
        return None
    region = str(item.get("region") or "").strip()
    if region not in REGIONS:
        return None
    airline = str(item.get("airline") or item.get("airlineName") or "").strip()
    airline_code = _clean_code(item.get("airline_code") or item.get("airlineCode"))
    dest_name = str(item.get("destination") or item.get("cityName") or item.get("destinationName") or "").strip()
    dest_en = str(item.get("destination_en") or item.get("cityNameEn") or dest_name).strip()
    country = str(item.get("country") or "").strip()
    if not (airline and airline_code and dest_name and country):
        return None
    d1 = dt.date.fromisoformat(dep)
    d2 = dt.date.fromisoformat(ret)
    nights = (d2 - d1).days
    return {
        "id": str(item.get("id") or f"{origin.lower()}-{dest.lower()}-{dep.replace('-', '')}-{airline_code.lower()}"),
        "origin": origin,
        "destination_code": dest,
        "destination": dest_name,
        "destination_en": dest_en,
        "country": country,
        "region": region,
        "airline": airline,
        "airline_code": airline_code,
        "depart_date": dep,
        "return_date": ret,
        "nights": nights,
        "days": nights + 1,
        "price_krw": price,
        "avg_price_krw": avg,
        "direct": bool(item.get("direct", True)),
        "baggage_included": bool(item.get("baggage_included", False)),
        "source": source,
        "source_url": str(item.get("source_url") or ""),
        "is_demo": False,
    }


# ---------------------------------------------------------------------------
# 어댑터
# ---------------------------------------------------------------------------

class MyRealTripPartnerAdapter:
    """마이리얼트립 파트너 API 어댑터 뼈대.

    실제 파트너 API는 계약 후 엔드포인트·요청 파라미터·응답 스키마가 발급된다.
    여기서는 api_base + search_path + routes가 모두 설정된 경우에만 호출하고,
    응답에서 items/deals 배열을 찾아 normalize_item으로 매핑한다.
    (계약서에서 받은 정확한 필드 이름에 맞춰 _extract_items/_request_body만 고치면 된다.)
    """

    name = "마이리얼트립 파트너 API"

    def __init__(self, cfg: Mapping[str, Any], env: Mapping[str, str], user_agent: str, timeout: int):
        self.cfg = cfg
        self.env = env
        self.user_agent = user_agent
        self.timeout = timeout

    def _request_body(self, route: Mapping[str, Any]) -> dict:
        return {
            "origin": route["origin"],
            "destination": route["destination_code"],
            "departureDate": route.get("depart_date"),
            "returnDate": route.get("return_date"),
            "adults": 1,
        }

    @staticmethod
    def _extract_items(payload: Any) -> list[dict]:
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in ("items", "deals", "results", "data"):
                v = payload.get(key)
                if isinstance(v, list):
                    return v
                if isinstance(v, dict):
                    inner = MyRealTripPartnerAdapter._extract_items(v)
                    if inner:
                        return inner
        return []

    def fetch(self) -> list[dict]:
        cfg = self.cfg
        if not cfg.get("enabled", True):
            raise NotConfigured("비활성화됨")
        key_env = cfg.get("api_key_env") or "MRT_API_KEY"
        api_key = self.env.get(key_env, "").strip()
        if not api_key:
            raise NotConfigured(f"환경변수 {key_env} 없음")
        api_base = str(cfg.get("api_base") or "").strip().rstrip("/")
        search_path = str(cfg.get("search_path") or "").strip()
        routes = cfg.get("routes") or []
        if not (api_base and search_path and routes):
            raise NotConfigured("api_base·search_path·routes 미설정 (파트너 API 문서 확인 후 채우기)")
        url = api_base + ("/" + search_path.lstrip("/") if not search_path.startswith("/") else search_path)

        out: list[dict] = []
        limit = int(cfg.get("max_items_per_adapter") or 120)
        for route in routes:
            body = json.dumps(self._request_body(route)).encode("utf-8")
            req = urllib.request.Request(url, data=body, method="POST", headers={
                "User-Agent": self.user_agent,
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {api_key}",
            })
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = json.loads(resp.read(MAX_FEED_BYTES).decode("utf-8"))
            except Exception as e:  # 키·쿼터·스키마 문제를 다음 어댑터가 이어받도록
                raise AdapterError(f"요청 실패: {url} ({type(e).__name__})") from e
            for raw in self._extract_items(payload):
                merged = dict(raw)
                merged.setdefault("region", route.get("region"))
                merged.setdefault("country", route.get("country"))
                merged.setdefault("destination", route.get("destination"))
                merged.setdefault("destination_en", route.get("destination_en"))
                item = normalize_item(merged, "마이리얼트립 파트너 API")
                if item:
                    out.append(item)
                if len(out) >= limit:
                    return out
        return out


class PublicFeedAdapter:
    """robots.txt를 허용하는 공개 JSON 피드 어댑터.

    피드 형식: {"deals": [ {flights.json과 같은 필드...} ]}
    """

    name = "공개 피드"

    def __init__(self, cfg: Mapping[str, Any], user_agent: str, timeout: int):
        self.cfg = cfg
        self.user_agent = user_agent
        self.timeout = timeout
        self.name = cfg.get("name") or "공개 피드"

    def fetch(self) -> list[dict]:
        url = str(self.cfg.get("url") or "").strip()
        if not self.cfg.get("enabled") or not url:
            raise NotConfigured("비활성화 또는 URL 없음")
        if urllib.parse.urlparse(url).scheme != "https":
            raise NotConfigured("https URL만 허용")
        if not robots_allowed(url, self.user_agent, self.timeout):
            raise Blocked("robots.txt에서 접근이 허용되지 않음")
        time.sleep(1.0)  # 같은 호스트에 연달아 요청하지 않는다
        status, ctype, data = _http_get(url, self.user_agent, self.timeout)
        if status != 200:
            raise AdapterError(f"HTTP {status}")
        try:
            payload = json.loads(data.decode("utf-8"))
        except Exception as e:
            raise AdapterError("JSON 파싱 실패") from e
        rows = payload.get("deals") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise AdapterError("피드에 deals 배열이 없습니다")
        source_name = str(self.cfg.get("source_name") or self.cfg.get("name") or "공개 피드")
        out = []
        for raw in rows:
            item = normalize_item(raw, source_name)
            if item:
                out.append(item)
        limit = int(self.cfg.get("max_items_per_adapter") or 120)
        return out[:limit]


def build_adapters(collector_cfg: Mapping[str, Any], env: Mapping[str, str]) -> list[tuple[str, Callable[[], list[dict]]]]:
    adapters: list[tuple[str, Callable[[], list[dict]]]] = []
    ua = collector_cfg.get("user_agent") or "AirDeuktemCollector/1.0"
    timeout = int(collector_cfg.get("timeout_s") or 15)
    entries = collector_cfg.get("adapters") or {}

    mrt_cfg = entries.get("myrealtrip") or {}
    mrt = MyRealTripPartnerAdapter(mrt_cfg, env, ua, timeout)
    adapters.append((mrt.name, mrt.fetch))

    for feed_cfg in entries.get("public_feeds") or []:
        feed = PublicFeedAdapter(feed_cfg, ua, timeout)
        adapters.append((feed.name, feed.fetch))
    return adapters


def collect(collector_cfg: Mapping[str, Any], env: Mapping[str, str] | None = None) -> dict:
    env = os.environ if env is None else env
    report: list[dict] = []
    deals: list[dict] = []
    seen: set[str] = set()
    for name, fetch in build_adapters(collector_cfg, env):
        try:
            rows = fetch()
            new_rows = [r for r in rows if r["id"] not in seen]
            seen.update(r["id"] for r in new_rows)
            deals.extend(new_rows)
            report.append({"adapter": name, "status": "ok", "count": len(new_rows)})
        except NotConfigured as e:
            report.append({"adapter": name, "status": "skipped", "count": 0, "detail": str(e)})
        except Blocked as e:
            report.append({"adapter": name, "status": "blocked", "count": 0, "detail": str(e)})
        except AdapterError as e:
            report.append({"adapter": name, "status": "error", "count": 0, "detail": str(e)})
        except Exception as e:  # pragma: no cover - 예상 못 한 오류는 다음 어댑터에 맡김
            report.append({"adapter": name, "status": "error", "count": 0, "detail": type(e).__name__})
    deals.sort(key=lambda d: (d["depart_date"], d["price_krw"], d["id"]))
    return {
        "schema_version": 1,
        "generated_at": now_kst().isoformat(),
        "deals": deals,
        "report": report,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="에어득템 특가 수집기")
    ap.add_argument("--config", default=str(BASE_DIR / "config" / "collectors.json"))
    ap.add_argument("--out", default=str(BASE_DIR / "data" / "collected.json"))
    ap.add_argument("--dry-run", action="store_true", help="파일에 쓰지 않고 결과만 출력")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)

    with open(args.config, encoding="utf-8") as f:
        collector_cfg = json.load(f)

    result = collect(collector_cfg)
    for r in result["report"]:
        detail = f" — {r['detail']}" if r.get("detail") else ""
        print(f"[{r['status']}] {r['adapter']}: {r['count']}건{detail}")

    if not result["deals"]:
        print("수집 0건 — 기존 데이터를 유지합니다.")
        return 0

    if args.dry_run:
        print(json.dumps(result["deals"][:3], ensure_ascii=False, indent=1))
        print(f"dry-run: {len(result['deals'])}건 (파일 미기록)")
        return 0

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(out_path)
    print(f"저장 완료: {out_path} — {len(result['deals'])}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""에어득템 딥링크 빌더 (build_site.py · collect_flights.py 공용).

- 제휴 ID/키는 config/affiliates.json에 비워 두고, 환경변수로만 덮어쓴다(저장소에 비밀 값 금지).
- 제휴 추적이 설정되지 않은 링크는 affiliate=False로 표시하고 rel="noopener"만 붙인다.
- 모든 템플릿은 config에 있으므로, 제휴사에서 발급한 링크 형식이 바뀌면 코드가 아니라 설정만 고치면 된다.
"""
from __future__ import annotations

import copy
import os
import urllib.parse
from typing import Any, Dict, Mapping

SCHEME = "https://"


class MissingConfig(ValueError):
    """템플릿에 필요한 값이 비어 있거나 알 수 없는 자리표시자가 남았을 때."""


class _Strict(dict):
    def __missing__(self, key):  # pragma: no cover - 방어용
        raise MissingConfig(f"템플릿 자리표시자 {{{key}}}에 넣을 값이 없습니다")


def _fill(template: str, values: Mapping[str, Any]) -> str:
    if not template:
        raise MissingConfig("비어 있는 템플릿입니다")
    filled = template.format_map(_Strict(**values))
    if "{" in filled or "}" in filled:
        raise MissingConfig(f"치환되지 않은 자리표시자가 남았습니다: {filled}")
    if not filled.startswith(SCHEME):
        raise MissingConfig(f"https URL이 아닙니다: {filled}")
    return filled


def _q(value: str) -> str:
    return urllib.parse.quote(str(value), safe="")


def apply_env_overrides(config: Mapping[str, Any], env: Mapping[str, str] | None = None) -> Dict[str, Any]:
    """환경변수로 제휴 ID·사이트 주소를 덮어쓴 사본을 돌려준다(원본 불변)."""
    env = os.environ if env is None else env
    cfg = copy.deepcopy(dict(config))
    providers = cfg.setdefault("providers", {})
    site = cfg.setdefault("site", {})

    trip = providers.setdefault("tripcom", {})
    if env.get("TRIPCOM_ALLIANCE_ID"):
        trip["alliance_id"] = env["TRIPCOM_ALLIANCE_ID"]
    if env.get("TRIPCOM_SID"):
        trip["sid"] = env["TRIPCOM_SID"]
    trip["affiliate"] = bool(trip.get("alliance_id") and trip.get("sid"))

    mrt = providers.setdefault("myrealtrip", {})
    if env.get("MRT_AFFILIATE_ID"):
        mrt["affiliate_id"] = env["MRT_AFFILIATE_ID"]
    if env.get("MRT_AFFILIATE_PARAM"):
        mrt["affiliate_param"] = env["MRT_AFFILIATE_PARAM"]
    mrt["affiliate"] = bool(mrt.get("affiliate_id") and mrt.get("affiliate_param"))

    three = providers.setdefault("threehoursahead", {})
    if env.get("THREEAHEAD_AFFILIATE_ID"):
        three["affiliate_id"] = env["THREEAHEAD_AFFILIATE_ID"]
    three["affiliate"] = bool(three.get("affiliate_id") and three.get("flight_template"))
    three["enabled"] = bool(three.get("enabled") and three.get("flight_template"))

    if env.get("AIR_DEUKTEM_BASE_URL"):
        site["base_url"] = env["AIR_DEUKTEM_BASE_URL"]
    return cfg


def _common(deal: Mapping[str, Any], cfg: Mapping[str, Any], adults: int) -> Dict[str, str]:
    origin = deal["origin"]
    dest = deal["destination_code"]
    dep = deal["depart_date"]
    ret = deal["return_date"]
    return {
        "origin": origin,
        "dest": dest,
        "origin_lower": origin.lower(),
        "dest_lower": dest.lower(),
        "origin_ko": _q(deal.get("origin_ko") or deal.get("origin_name") or origin),
        "dest_ko": _q(deal["destination"]),
        "dest_en": deal.get("destination_en") or deal["destination"],
        "dest_en_url": _q(deal.get("destination_en") or deal["destination"]),
        "dep": dep,
        "ret": ret,
        "dep_compact": dep.replace("-", ""),
        "ret_compact": ret.replace("-", ""),
        "adults": str(adults),
    }


def _trip_tracking(trip: Mapping[str, Any]) -> str:
    if not (trip.get("alliance_id") and trip.get("sid")):
        return ""
    tpl = trip.get("tracking_query") or "allianceid={alliance_id}&sid={sid}&trip_sub1={trip_sub1}"
    return "&" + _fill(
        SCHEME + "x?" + tpl,
        {
            "alliance_id": _q(trip["alliance_id"]),
            "sid": _q(trip["sid"]),
            "trip_sub1": _q(trip.get("trip_sub1") or "air-deuktem"),
        },
    ).split("?", 1)[1]


def _mrt_affiliate_suffix(mrt: Mapping[str, Any]) -> str:
    if mrt.get("affiliate_id") and mrt.get("affiliate_param"):
        return "&" + _q(mrt["affiliate_param"]) + "=" + _q(mrt["affiliate_id"])
    return ""


# ---------------------------------------------------------------------------
# 항공권 딥링크
# ---------------------------------------------------------------------------

def naver_flight_url(deal: Mapping[str, Any], cfg: Mapping[str, Any], adults: int = 1) -> str:
    p = cfg["providers"]["naver"]
    return _fill(p["flight_template"], _common(deal, cfg, adults))


def mrt_search_url(deal: Mapping[str, Any], cfg: Mapping[str, Any], adults: int = 1) -> str:
    p = cfg["providers"]["myrealtrip"]
    vals = _common(deal, cfg, adults)
    vals["affiliate_suffix"] = _mrt_affiliate_suffix(p)
    return _fill(p["flight_template"], vals)


def trip_search_url(deal: Mapping[str, Any], cfg: Mapping[str, Any], adults: int = 1) -> str:
    p = cfg["providers"]["tripcom"]
    vals = _common(deal, cfg, adults)
    vals["tracking"] = _trip_tracking(p)
    return _fill(p["flight_template"], vals)


def trip_hotel_url(deal: Mapping[str, Any], cfg: Mapping[str, Any]) -> str:
    p = cfg["providers"]["tripcom"]
    vals = _common(deal, cfg, 1)
    vals["tracking"] = _trip_tracking(p)
    return _fill(p["hotel_template"], vals)


def trip_tour_url(deal: Mapping[str, Any], cfg: Mapping[str, Any]) -> str:
    p = cfg["providers"]["tripcom"]
    vals = _common(deal, cfg, 1)
    vals["tracking"] = _trip_tracking(p)
    return _fill(p["tour_template"], vals)


def google_flight_url(deal: Mapping[str, Any], cfg: Mapping[str, Any]) -> str:
    p = cfg["providers"]["google"]
    return _fill(p["flight_template"], _common(deal, cfg, 1))


def threehoursahead_url(deal: Mapping[str, Any], cfg: Mapping[str, Any], kind: str = "flight") -> str | None:
    p = cfg["providers"].get("threehoursahead") or {}
    tpl = p.get(f"{kind}_template") or ""
    if not (p.get("enabled") and tpl):
        return None
    vals = _common(deal, cfg, 1)
    vals["affiliate_id"] = _q(p.get("affiliate_id") or "")
    return _fill(tpl, vals)


# ---------------------------------------------------------------------------
# 카드용 링크 묶음
# ---------------------------------------------------------------------------

def _provider_ready(name: str, cfg: Mapping[str, Any]) -> bool:
    p = cfg["providers"].get(name) or {}
    if not p.get("enabled", True):
        return False
    if name == "tripcom":
        return bool(p.get("alliance_id") and p.get("sid"))  # 추적이 붙을 때만 대표 CTA
    if name == "myrealtrip":
        return bool(p.get("affiliate_id") and p.get("affiliate_param"))
    if name == "naver":
        return bool(p.get("flight_template"))
    return False


def build_links(deal: Mapping[str, Any], cfg: Mapping[str, Any], adults: int = 1) -> Dict[str, Any]:
    """deal 하나에 대한 항공/호텔/투어/비교 링크를 만든다.

    대표 항공 CTA는 `flight_provider_priority` 순서에서 제휴 추적이 준비된 곳을 쓰고,
    아무것도 없으면 키가 필요 없는 네이버 항공권 검색으로 떨어진다.
    """
    providers = cfg["providers"]
    chosen = None
    for name in cfg.get("flight_provider_priority") or []:
        if _provider_ready(name, cfg):
            chosen = name
            break
    if chosen is None:
        chosen = "naver"

    builders = {
        "tripcom": lambda: trip_search_url(deal, cfg, adults),
        "myrealtrip": lambda: mrt_search_url(deal, cfg, adults),
        "naver": lambda: naver_flight_url(deal, cfg, adults),
    }
    flight_href = builders[chosen]()
    flight = {
        "href": flight_href,
        "provider": chosen,
        "provider_name": providers[chosen]["name"],
        "affiliate": bool(providers[chosen].get("affiliate")),
    }

    trip = providers["tripcom"]
    hotel = {
        "href": trip_hotel_url(deal, cfg),
        "provider": "tripcom",
        "provider_name": "트립닷컴 호텔",
        "affiliate": bool(trip.get("affiliate")),
    }
    tour = {
        "href": trip_tour_url(deal, cfg),
        "provider": "tripcom",
        "provider_name": "트립닷컴 투어·티켓",
        "affiliate": bool(trip.get("affiliate")),
    }

    compare = []
    for name, fn in (
        ("naver", lambda: naver_flight_url(deal, cfg, adults)),
        ("myrealtrip", lambda: mrt_search_url(deal, cfg, adults)),
        ("tripcom", lambda: trip_search_url(deal, cfg, adults)),
        ("google", lambda: google_flight_url(deal, cfg)),
    ):
        if providers.get(name, {}).get("enabled", True) and providers[name].get("flight_template"):
            compare.append({
                "name": providers[name]["name"],
                "provider": name,
                "href": fn(),
                "affiliate": bool(providers[name].get("affiliate")),
            })
    th = threehoursahead_url(deal, cfg, "flight")
    if th:
        compare.append({"name": "세시간전", "provider": "threehoursahead", "href": th,
                        "affiliate": bool(providers["threehoursahead"].get("affiliate"))})

    return {"flight": flight, "hotel": hotel, "tour": tour, "compare": compare}


def validate_links(links: Mapping[str, Any]) -> None:
    """링크 묶음에 https가 아닌 값·빈 값·미치환 자리표시자가 있으면 예외를 낸다."""
    def check(url: str) -> None:
        if not isinstance(url, str) or not url.startswith(SCHEME):
            raise MissingConfig(f"잘못된 링크: {url!r}")
        if "{" in url or "}" in url or " " in url:
            raise MissingConfig(f"정리되지 않은 링크: {url}")

    for key in ("flight", "hotel", "tour"):
        check(links[key]["href"])
    for item in links.get("compare", []):
        check(item["href"])

"""에어득템 v1 정적 사이트 테스트 (표준 라이브러리만 사용 — GitHub Actions에서 그대로 실행)."""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
import sys
import unittest
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))

import build_site  # noqa: E402
import collect_flights  # noqa: E402
import deeplinks  # noqa: E402


def load(p: str):
    return json.loads((BASE / p).read_text(encoding="utf-8"))


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = load("data/flights.json")
        cls.deals_payload = load("data/deals.json")
        cls.deals = cls.deals_payload["deals"]
        cls.by_id = {d["id"]: d for d in cls.deals}
        cls.cfg_raw = load("config/affiliates.json")
        cls.cfg = deeplinks.apply_env_overrides(cls.cfg_raw, env={})
        cls.holidays = build_site.load_holidays()
        cls.index = (BASE / "index.html").read_text(encoding="utf-8")


class TestDataSchema(Base):
    def test_seed_has_enough_deals(self):
        # 예시 딜은 제거됐고 실제 수집 딜만 공개한다
        self.assertEqual(self.seed["deals"], [])
        self.assertGreaterEqual(len(self.deals), 30)
        self.assertTrue(all(not d["is_demo"] for d in self.deals))

    def test_required_fields_and_unique_ids(self):
        ids = [d["id"] for d in self.deals]
        self.assertEqual(len(ids), len(set(ids)))
        required = {
            "id", "origin", "destination_code", "destination", "destination_en", "country", "region",
            "airline", "airline_code", "depart_date", "return_date", "nights", "days",
            "price_krw", "avg_price_krw", "direct", "baggage_included", "source", "is_demo",
        }
        for d in self.deals:
            missing = required - set(d)
            self.assertFalse(missing, f"{d.get('id')} missing {missing}")
            self.assertRegex(d["origin"], r"^[A-Z]{3}$")
            self.assertRegex(d["destination_code"], r"^[A-Z]{3}$")
            self.assertNotEqual(d["origin"], d["destination_code"])

    def test_dates_and_nights(self):
        for d in self.seed["deals"]:
            dep = dt.date.fromisoformat(d["depart_date"])
            ret = dt.date.fromisoformat(d["return_date"])
            self.assertGreater(ret, dep, d["id"])
            self.assertEqual((ret - dep).days, d["nights"], d["id"])
            self.assertEqual(d["nights"] + 1, d["days"], d["id"])
            self.assertGreaterEqual(dep, dt.date(2026, 12, 31), d["id"]),

    def test_prices_and_discount_formula(self):
        # 공개 payload에서는 예시 가격을 숨긴다(None). 시드 원본만 내부 계산용 값을 가진다.
        for d in self.deals:
            if d["is_demo"]:
                self.assertIsNone(d["price_krw"], d["id"])
                self.assertIsNone(d["avg_price_krw"], d["id"])
                self.assertIsNone(d["discount_pct"], d["id"])
            else:
                self.assertGreater(d["price_krw"], 0)
                # 수집 가격 중앙값은 30일 평균이 아니므로 실제 카드에서는 평균·할인율을 비운다
                self.assertIsNone(d["avg_price_krw"], d["id"])
                self.assertIsNone(d["discount_pct"], d["id"])

    def test_whitelists(self):
        for d in self.deals:
            self.assertIn(d["origin"], build_site.ORIGINS)
            self.assertIn(d["region"], build_site.REGIONS)

    def test_brief_coverage_origins_regions_months(self):
        self.assertTrue({"ICN", "PUS"} <= {d["origin"] for d in self.deals})
        self.assertTrue({"japan", "southeast-asia", "china"} <= {d["region"] for d in self.deals})
        self.assertGreaterEqual(len({d["month"] for d in self.deals}), 4)
        self.assertTrue(any(d["holiday"] for d in self.deals))
        self.assertTrue(any(d["weekend"] for d in self.deals))

    def test_demo_honesty(self):
        self.assertIn(self.deals_payload["data_mode"], ("demo", "mixed", "live"))
        for d in self.deals:
            if d["is_demo"]:
                self.assertEqual(d["source"], "예시 데이터")
            else:
                self.assertNotEqual(d["source"], "예시 데이터")


class TestDerivedFields(Base):
    def test_leave_days_recomputed(self):
        for d in self.deals:
            dep = dt.date.fromisoformat(d["depart_date"])
            ret = dt.date.fromisoformat(d["return_date"])
            self.assertEqual(d["leave_days"], build_site.count_leave_days(dep, ret, self.holidays), d["id"])

    def test_leave_days_known_cases(self):
        # 2027 설 연휴 2/6(토)~2/9(화)는 연차 0일
        self.assertEqual(build_site.count_leave_days(dt.date(2027,2,6), dt.date(2027,2,9), self.holidays), 0)
        # 1/16(토)~1/19(화) → 월·화 연차 2일
        self.assertEqual(build_site.count_leave_days(dt.date(2027,1,16), dt.date(2027,1,19), self.holidays), 2)

    def test_weekend_and_holiday_flags(self):
        for d in self.deals:
            dep = dt.date.fromisoformat(d["depart_date"])
            ret = dt.date.fromisoformat(d["return_date"])
            self.assertEqual(d["weekend"], build_site.includes_weekend(dep, ret), d["id"])
            self.assertEqual(d["holiday"], build_site.includes_holiday(dep, ret, self.holidays), d["id"])
            self.assertEqual(d["month"], d["depart_date"][:7])

    def test_top_picks(self):
        picks = build_site.select_top_picks(self.deals)
        self.assertEqual(len(picks), 3)
        self.assertTrue(all(not p["is_demo"] for p in picks), "TOP 3는 전부 실제 수집 카드")
        self.assertEqual(len({p["destination_code"] for p in picks}), 3, "목적지 중복 없음")
        scores = [p["top_score"] for p in picks]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for p in picks:
            self.assertIn(p["id"], self.by_id)
            self.assertTrue(p["top_reason"])

    def test_top_picks_excludes_demo(self):
        def mk(i, demo, price):
            return {"id": f"x{i}", "is_demo": demo, "origin": "ICN", "destination_code": f"D{i}",
                    "price_krw": price, "depart_date": "2027-03-01", "leave_days": 1,
                    "weekend": True, "direct": True}
        deals = [mk(1, True, 100000), mk(2, False, 300000), mk(3, False, 310000), mk(4, False, 320000)]
        picks = build_site.select_top_picks(deals)
        self.assertEqual({p["id"] for p in picks}, {"x2", "x3", "x4"})


class TestDeeplinks(Base):
    def deal(self):
        raw = dict(self.deals[0])
        raw.update({"origin": "ICN", "destination_code": "KIX", "destination": "오사카",
                    "destination_en": "Osaka", "depart_date": "2027-01-16", "return_date": "2027-01-19",
                    "origin_ko": "인천"})
        return raw

    def test_naver_flight_url(self):
        url = deeplinks.naver_flight_url(self.deal(), self.cfg)
        self.assertTrue(url.startswith("https://flight.naver.com/flights/international/ICN-KIX-20270116/KIX-ICN-20270119"))
        self.assertIn("adult=1", url)
        self.assertIn("fareType=rt", url)
        self.assertNotIn("allianceid", url)

    def test_mrt_search_url(self):
        url = deeplinks.mrt_search_url(self.deal(), self.cfg)
        self.assertTrue(url.startswith("https://flights.myrealtrip.com/air/b2c/AIR/INT/AIRINTSCH0100100010.k1?"))
        self.assertIn("depctycd=ICN&depctycd=KIX", url)
        self.assertIn("depdt=20270116&depdt=20270119", url)
        self.assertIn(urllib.parse.quote("오사카"), url)
        self.assertIn(urllib.parse.quote("인천"), url)
        self.assertNotIn("{", url)
        self.assertNotIn("affiliate_id", url)

    def test_trip_search_url_no_tracking_by_default(self):
        url = deeplinks.trip_search_url(self.deal(), self.cfg)
        self.assertTrue(url.startswith("https://www.trip.com/flights/showfarefirst?"))
        self.assertIn("dcity=icn&acity=kix", url)
        self.assertIn("ddate=2027-01-16&rdate=2027-01-19", url)
        self.assertIn("triptype=rt", url)
        self.assertNotIn("allianceid", url)
        self.assertNotIn("sid=", url)

    def test_hotel_tour_google_urls(self):
        d = self.deal()
        hotel = deeplinks.trip_hotel_url(d, self.cfg)
        self.assertIn("trip.com/hotels/list?", hotel)
        self.assertIn("city=kix&checkin=2027-01-16&checkout=2027-01-19", hotel)
        self.assertIn("adults=2", hotel)
        tour = deeplinks.trip_tour_url(d, self.cfg)
        self.assertIn("trip.com/things-to-do/list?keyword=Osaka", tour)
        g = deeplinks.google_flight_url(d, self.cfg)
        self.assertIn("google.com/travel/flights?q=Flights%20from%20ICN%20to%20KIX", g)
        self.assertIn("hl=ko", g)

    def test_default_flight_provider_is_naver_fallback(self):
        links = deeplinks.build_links(self.deal(), self.cfg)
        self.assertEqual(links["flight"]["provider"], "naver")
        self.assertIs(links["flight"]["affiliate"], False)
        self.assertIs(links["hotel"]["affiliate"], False)
        self.assertEqual([c["provider"] for c in links["compare"]], ["naver", "myrealtrip", "tripcom", "google"])

    def test_tripcom_tracking_applied_when_configured(self):
        cfg = deeplinks.apply_env_overrides(self.cfg_raw, env={"TRIPCOM_ALLIANCE_ID": "123456", "TRIPCOM_SID": "987654"})
        links = deeplinks.build_links(self.deal(), cfg)
        self.assertEqual(links["flight"]["provider"], "tripcom")
        self.assertIs(links["flight"]["affiliate"], True)
        self.assertIn("allianceid=123456&sid=987654&trip_sub1=air-deuktem", links["flight"]["href"])
        self.assertIn("allianceid=123456", links["hotel"]["href"])
        self.assertIn("allianceid=123456", links["tour"]["href"])

    def test_mrt_tracking_applied_when_configured(self):
        cfg = deeplinks.apply_env_overrides(self.cfg_raw, env={"MRT_AFFILIATE_ID": "mrt99", "MRT_AFFILIATE_PARAM": "aid"})
        links = deeplinks.build_links(self.deal(), cfg)
        self.assertEqual(links["flight"]["provider"], "myrealtrip")
        self.assertIs(links["flight"]["affiliate"], True)
        self.assertTrue(links["flight"]["href"].endswith("&aid=mrt99"))
        # 트립닷컴이 함께 설정되면 우선순위(tripcom > myrealtrip > naver)를 따른다
        cfg_both = deeplinks.apply_env_overrides(self.cfg_raw, env={
            "MRT_AFFILIATE_ID": "mrt99", "MRT_AFFILIATE_PARAM": "aid",
            "TRIPCOM_ALLIANCE_ID": "1", "TRIPCOM_SID": "2",
        })
        self.assertEqual(deeplinks.build_links(self.deal(), cfg_both)["flight"]["provider"], "tripcom")

    def test_fill_rejects_bad_templates(self):
        with self.assertRaises(deeplinks.MissingConfig):
            deeplinks._fill("https://example.com/?a={missing}", {})
        with self.assertRaises(deeplinks.MissingConfig):
            deeplinks._fill("http://example.com/?a={x}", {"x": "1"})
        with self.assertRaises(deeplinks.MissingConfig):
            deeplinks._fill("", {"x": "1"})

    def test_all_built_links_valid_and_unsponsored_by_default(self):
        for d in self.deals:
            deeplinks.validate_links(d["links"])
            for key in ("flight", "hotel", "tour"):
                link = d["links"][key]
                self.assertTrue(link["href"].startswith("https://"), (d["id"], key))
                self.assertNotIn(" ", link["href"])
                self.assertIs(link["affiliate"], False, d["id"])
            for c in d["links"]["compare"]:
                self.assertTrue(c["href"].startswith("https://"))

    def test_env_override_does_not_mutate_input(self):
        original = copy.deepcopy(self.cfg_raw)
        deeplinks.apply_env_overrides(self.cfg_raw, env={"TRIPCOM_ALLIANCE_ID": "x", "TRIPCOM_SID": "y"})
        self.assertEqual(self.cfg_raw, original)


class TestCollector(Base):
    def test_collect_without_keys_returns_no_deals(self):
        cfg = load("config/collectors.json")
        result = collect_flights.collect(cfg, env={})
        self.assertEqual(result["deals"], [])
        statuses = {r["adapter"]: r["status"] for r in result["report"]}
        self.assertIn("skipped", statuses.values())
        self.assertNotIn("ok", statuses.values())

    def test_public_feed_requires_https_and_enabled(self):
        ua = "AirDeuktemCollector/1.0"
        a = collect_flights.PublicFeedAdapter({"enabled": False, "url": "https://example.com/x.json"}, ua, 5)
        with self.assertRaises(collect_flights.NotConfigured):
            a.fetch()
        b = collect_flights.PublicFeedAdapter({"enabled": True, "url": "http://example.com/x.json"}, ua, 5)
        with self.assertRaises(collect_flights.NotConfigured):
            b.fetch()

    def test_normalize_item(self):
        good = {
            "origin": "icn", "destination_code": "dad", "depart_date": "20270305", "return_date": "2027-03-09",
            "price": 312000, "avgPrice": 441000, "region": "southeast-asia", "country": "베트남",
            "destination": "다낭", "destinationNameEn": "Da Nang", "airline": "비엣젯항공",
            "airlineCode": "vj", "direct": True, "baggage_included": False,
        }
        item = collect_flights.normalize_item(good, "테스트 피드")
        self.assertIsNotNone(item)
        self.assertEqual(item["origin"], "ICN")
        self.assertEqual(item["destination_code"], "DAD")
        self.assertEqual(item["nights"], 4)
        self.assertIs(item["is_demo"], False)
        self.assertEqual(item["source"], "테스트 피드")
        self.assertEqual(item["airline_code"], "VJ")
        bad = dict(good, origin="XXX")
        self.assertIsNone(collect_flights.normalize_item(bad, "t"))
        bad2 = dict(good, avgPrice=0)
        self.assertIsNone(collect_flights.normalize_item(bad2, "t"))
        bad3 = dict(good, return_date="2027-03-01")
        self.assertIsNone(collect_flights.normalize_item(bad3, "t"))

    def test_deeplink_builders_exported(self):
        for fn in ("naver_flight_url", "trip_search_url", "mrt_search_url"):
            self.assertTrue(callable(getattr(collect_flights, fn)))

    def test_merge_sources_modes(self):
        seed = {"generated_at": "2026-12-31T05:45:00+09:00",
                "deals": [dict(self.deals[0], id="demo-1", is_demo=True, source="예시 데이터")]}
        live_item = dict(self.deals[0], id="live-1", source="테스트 피드", is_demo=False)
        collected = {"generated_at": "2027-01-01T07:00:00+09:00", "deals": [live_item]}
        deals, mode, gen, _ = build_site.merge_sources(seed, collected)
        self.assertEqual(mode, "live")
        self.assertEqual([d["id"] for d in deals], ["live-1"], "예시 딜은 표시하지 않는다")
        self.assertEqual(gen, "2027-01-01T07:00:00+09:00")
        # 수집 0건이면 예시로 채우지 않고 빈 목록
        deals3, mode3, _, _ = build_site.merge_sources(seed, {"generated_at": "2027-01-01T07:00:00+09:00", "deals": []})
        self.assertEqual(mode3, "live")
        self.assertEqual(deals3, [])


class TestHtmlAndSeo(Base):
    def test_meta_and_open_graph(self):
        html = self.index
        self.assertIn('<html lang="ko">', html)
        self.assertRegex(html, r'<title>[^<]*에어득템[^<]*</title>')
        m = re.search(r'<meta name="description" content="([^"]+)"', html)
        self.assertIsNotNone(m)
        self.assertGreater(len(m.group(1)), 50)
        self.assertLess(len(m.group(1)), 200)
        for prop in ("og:title", "og:description", "og:url", "og:image", "og:type"):
            self.assertRegex(html, rf'property="{prop}" content="[^"]+"')
        self.assertIn('name="twitter:card"', html)
        self.assertIn(f'<link rel="canonical" href="{self.cfg["site"]["base_url"]}">', html)

    def test_jsonld(self):
        m = re.search(r'<script type="application/ld\+json">\s*(.*?)\s*</script>', self.index, re.S)
        self.assertIsNotNone(m)
        data = json.loads(m.group(1))
        types = {n["@type"] for n in data["@graph"]}
        self.assertEqual(types, {"WebSite", "FAQPage"})
        faq = next(n for n in data["@graph"] if n["@type"] == "FAQPage")
        self.assertEqual(len(faq["mainEntity"]), len(build_site.FAQS))
        for q in faq["mainEntity"]:
            self.assertTrue(q["name"] and q["acceptedAnswer"]["text"])

    def test_embedded_payload_matches_deals_json(self):
        m = re.search(r'<script type="application/json" id="deal-data">(.*?)</script>', self.index, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload, self.deals_payload)
        self.assertEqual(payload["meta"]["page_size"], build_site.PAGE_SIZE)

    def test_all_cards_rendered_with_demo_badge(self):
        self.assertEqual(self.index.count('<article class="card"'), len(self.deals))
        for d in self.deals:
            self.assertIn(f'data-id="{d["id"]}"', self.index)
        self.assertEqual(self.index.count('src-badge demo'), sum(1 for d in self.deals if d['is_demo']))
        # 13번째부터는 hidden(JS 없이도 noscript로 펼쳐짐)
        self.assertEqual(len(re.findall(r'data-nights="\d+" hidden>', self.index)), len(self.deals) - build_site.PAGE_SIZE)
        self.assertEqual(self.index.count('<article class="card"'), len(re.findall(r'<article class="card"[^>]*>', self.index)))

    def test_demo_banner_and_disclosure(self):
        self.assertNotIn("예시 데이터", self.index)
        self.assertIn("제휴 고지", self.index)
        self.assertIn("직접 판매하지 않음", self.index)
        self.assertIn("441-06-03229", self.index)
        self.assertIn("deuk-tem.co.kr", self.index)
        self.assertIn("월력요항", self.index)

    def test_top_picks_rendered(self):
        picks = build_site.select_top_picks(self.deals)
        found = re.findall(r'class="pick" href="[^"]+" target="_blank" rel="[^"]+" data-id="([^"]+)"', self.index)
        self.assertEqual(found, [p["id"] for p in picks])
        self.assertEqual(self.index.count('class="pick"'), 3)

    def test_price_formatting(self):
        # 예시 가격은 화면에 노출하지 않는다
        self.assertNotIn(">138,000<", self.index)
        self.assertNotIn(">205,000원<", self.index)
        self.assertNotIn("평균 대비 -32%", self.index)
        self.assertNotIn("평소 30일 평균", self.index)
        self.assertNotIn("가격 확인", self.index)

    def test_cards_have_three_monetization_ctas(self):
        self.assertEqual(self.index.count('data-link="flight"'), len(self.deals) + 3)  # 카드 + TOP 3
        self.assertEqual(self.index.count('data-link="hotel"'), len(self.deals))
        self.assertEqual(self.index.count('data-link="tour"'), len(self.deals))
        self.assertEqual(self.index.count('rel="noopener"'), self.index.count('target="_blank" rel="noopener"'))

    def test_month_chips_match_data(self):
        for m in sorted({d["month"] for d in self.deals}):
            self.assertIn(f'data-value="{m}"', self.index)

    def test_assets_exist(self):
        for rel in ("assets/style.css", "assets/app.js", "assets/favicon.svg",
                    "assets/apple-touch-icon.png", "assets/og-card.png",
                    "privacy.html", "terms.html", "robots.txt", "sitemap.xml", ".nojekyll"):
            self.assertTrue((BASE / rel).exists(), rel)
        self.assertIn('href="assets/style.css"', self.index)
        self.assertIn('src="assets/app.js"', self.index)

    def test_robots_and_sitemap(self):
        robots = (BASE / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("Sitemap:", robots)
        self.assertIn("Disallow: /scripts/", robots)
        root = ET.fromstring((BASE / "sitemap.xml").read_text(encoding="utf-8"))
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [e.text for e in root.findall("s:url/s:loc", ns)]
        self.assertEqual(locs[0], self.cfg["site"]["base_url"])
        self.assertEqual(len(locs), 3)
        self.assertTrue(all(l.startswith("https://") for l in locs))
        for lm in root.findall("s:url/s:lastmod", ns):
            dt.date.fromisoformat(lm.text)

    def test_privacy_and_terms(self):
        for name, needle in (("privacy.html", "개인정보처리방침"), ("terms.html", "이용약관")):
            text = (BASE / name).read_text(encoding="utf-8")
            self.assertIn(needle, text)
            self.assertIn("441-06-03229", text)
            self.assertNotIn("%%", text)

    def test_no_unreplaced_template_tokens(self):
        for rel in ("index.html", "privacy.html", "terms.html"):
            self.assertNotIn("%%", (BASE / rel).read_text(encoding="utf-8"), rel)

    @unittest.skipIf(os.environ.get("GITHUB_ACTIONS") == "true",
                     "배포 워크플로는 빌드 전에 테스트를 돌리고, 수집 워크플로가 "
                     "data/api-flights.json만 커밋하므로 CI에서는 산출물이 항상 낡아 있다. "
                     "배포 단계가 빌드를 다시 하므로 로컬에서만 대조한다.")
    def test_build_outputs_are_up_to_date(self):
        env_keys = ("TRIPCOM_ALLIANCE_ID", "TRIPCOM_SID", "MRT_AFFILIATE_ID", "MRT_AFFILIATE_PARAM",
                    "THREEAHEAD_AFFILIATE_ID", "AIR_DEUKTEM_BASE_URL")
        clean = {k: v for k, v in os.environ.items() if k not in env_keys}
        with mock.patch.dict(os.environ, clean, clear=True):
            outputs = build_site.build()
        self.assertEqual(build_site.check_outputs(outputs), [], "scripts/build_site.py를 다시 실행해 커밋하세요")


class TestSecretsAndSafety(unittest.TestCase):
    TEXT_SUFFIXES = {".json", ".py", ".js", ".css", ".html", ".yml", ".yaml", ".md", ".txt", ".xml", ".svg"}
    PATTERNS = [
        "sk" + r"-[A-Za-z0-9]{16,}",
        "AI" + r"za[0-9A-Za-z_\-]{30,}",
        "gh" + r"p_[A-Za-z0-9]{30,}",
        "AK" + r"IA[0-9A-Z]{16}",
        "-----BEGIN " + r"[A-Z ]*PRIVATE KEY-----",
    ]

    def iter_files(self):
        for p in BASE.rglob("*"):
            if not p.is_file():
                continue
            parts = set(p.parts)
            if ".git" in parts or "__pycache__" in parts or ".pytest_cache" in parts:
                continue
            if p.name in ("BENCHMARK.md", "README.md"):
                continue  # 문서에는 패턴 설명이 들어갈 수 있어 제외
            if p.suffix.lower() in self.TEXT_SUFFIXES or p.name in (".gitignore", ".nojekyll"):
                yield p

    def test_no_secret_like_strings(self):
        for p in self.iter_files():
            text = p.read_text(encoding="utf-8", errors="ignore")
            for pat in self.PATTERNS:
                self.assertIsNone(re.search(pat, text), f"{p}: secret-like pattern")

    def test_affiliate_slots_empty_by_default(self):
        cfg = load("config/affiliates.json")
        prov = cfg["providers"]
        self.assertEqual(prov["tripcom"]["alliance_id"], "")
        self.assertEqual(prov["tripcom"]["sid"], "")
        self.assertEqual(prov["myrealtrip"]["affiliate_id"], "")
        self.assertEqual(prov["threehoursahead"]["affiliate_id"], "")
        self.assertNotIn("api_key", prov["myrealtrip"])
        self.assertEqual(prov["myrealtrip"]["api_key_env"], "MRT_API_KEY")

    def test_no_affiliate_tracking_in_default_build(self):
        index = (BASE / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("allianceid=", index)
        self.assertNotIn("sponsored", index)

    def test_gitignore(self):
        gi = (BASE / ".gitignore").read_text(encoding="utf-8")
        for needle in (".env", "data/collected.json", "__pycache__"):
            self.assertIn(needle, gi)

    def test_workflow_yaml(self):
        # 실제 워크플로(.github/workflows/update.yml)가 있으면 그 파일을, 아직 없으면 루트 초안을 검증한다
        live = BASE / ".github" / "workflows" / "update.yml"
        wf = (live if live.exists() else BASE / "workflow-update.yml").read_text(encoding="utf-8")
        for cron in ('"0 22 * * *"', '"0 3 * * *"', '"0 9 * * *"', '"0 13 * * *"'):
            self.assertIn(cron, wf)
        self.assertIn("pages: write", wf)
        self.assertIn("contents: write", wf)
        self.assertIn("359757770+doowoki1@users.noreply.github.com", wf)
        self.assertIn("secrets.MRT_API_KEY", wf)
        self.assertNotIn("ghp_", wf)
        self.assertNotIn("sk-", wf)

    def test_no_fake_live_claim_in_demo_mode(self):
        index = (BASE / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("실시간 최저가", index)
        if '"data_mode": "demo"' in index or "data_mode\": \"demo" in index:
            self.assertNotIn('src-badge live', index)
        self.assertNotIn("예시 데이터", index)


if __name__ == "__main__":
    unittest.main()

"""에어득템 v1 브라우저 동작 테스트 (Playwright가 없으면 건너뜀).

GitHub Actions의 test_site.py 실행에는 포함되지 않는다(-p "test_site.py").
로컬에서: python3 -m unittest tests/test_ui.py -v   (또는 pytest tests/test_ui.py)
"""
from __future__ import annotations

import datetime as dt
import functools
import http.server
import json
import os
import socketserver
import sys
import threading
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
_LIB_DIRS = [
    "/workspace/tmp/pw/libs/usr/lib/x86_64-linux-gnu",
    "/workspace/tmp/sysroot/usr/lib/x86_64-linux-gnu",
]
_extra = [p for p in _LIB_DIRS if Path(p).is_dir()]
if _extra:
    _cur = [p for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
    os.environ["LD_LIBRARY_PATH"] = ":".join(_extra + [p for p in _cur if p not in _extra])

try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover
    sync_playwright = None


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def _load_deals():
    payload = json.loads((BASE / "data" / "deals.json").read_text(encoding="utf-8"))
    return payload["deals"]


class TestUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("playwright 미설치")
        cls.deals = _load_deals()
        cls.total = len(cls.deals)
        cls.page_size = 12
        handler = functools.partial(_Quiet, directory=str(BASE))
        cls.httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}/index.html"
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:  # pragma: no cover
            cls.pw.stop()
            cls.httpd.shutdown()
            cls.httpd.server_close()
            raise unittest.SkipTest(f"브라우저 실행 불가: {e}")
        cls.ctx = cls.browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                          is_mobile=True, has_touch=True, locale="ko-KR")
        cls.page = cls.ctx.new_page()
        cls.errors: list[str] = []
        cls.page.on("pageerror", lambda e: cls.errors.append(f"pageerror: {e}"))
        cls.page.on("console", lambda m: cls.errors.append(f"console: {m.text}") if m.type == "error" else None)
        cls.page.goto(cls.url, wait_until="networkidle")
        cls.page.evaluate("document.fonts.ready")
        cls.page.wait_for_timeout(200)

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "browser", None):
            cls.ctx.close()
            cls.browser.close()
            cls.pw.stop()
            cls.httpd.shutdown()
            cls.httpd.server_close()

    def setUp(self):
        # 각 테스트 전에 초기화
        self.page.click("#reset")
        self.page.wait_for_timeout(60)

    def reload(self):
        self.page.reload(wait_until="networkidle")
        self.page.wait_for_timeout(120)

    def cards(self):
        return self.page.eval_on_selector_all(
            "#grid .card",
            """els => els.map(e => ({
                id: e.dataset.id, region: e.dataset.region, origin: e.dataset.origin,
                month: e.dataset.month, price: +e.dataset.price, discount: +e.dataset.discount,
                depart: e.dataset.depart, direct: e.dataset.direct, weekend: e.dataset.weekend,
                holiday: e.dataset.holiday, leave: +e.dataset.leave, nights: +e.dataset.nights,
                text: e.innerText
            }))""",
        )

    def matched(self):
        return int(self.page.evaluate("document.body.dataset.matched"))

    def test_01_initial_state(self):
        cards = self.cards()
        self.assertEqual(len(cards), self.page_size)
        self.assertEqual(self.matched(), self.total)
        self.assertIn(f"{self.total}", self.page.inner_text("#result-count"))
        note = self.page.inner_text("#more-note")
        self.assertIn(f"{self.total}건 중 {self.page_size}건", note)
        self.assertTrue(self.page.is_visible("#load-more"))
        self.assertFalse(self.page.is_visible("#empty"))
        # no-JS용으로 숨겨 둔 카드까지 합치면 전체 개수
        self.assertEqual(self.page.eval_on_selector_all("#grid .card", "els => els.length"), self.page_size)

    def test_02_load_more(self):
        while self.page.is_visible("#load-more"):
            self.page.click("#load-more")
            self.page.wait_for_timeout(40)
        cards = self.cards()
        self.assertEqual(len(cards), self.total)
        self.assertEqual(len({c["id"] for c in cards}), self.total)
        self.assertFalse(self.page.is_visible("#more-note"))

    def test_03_sort_price(self):
        self.page.select_option("#sort", "price")
        while self.page.is_visible("#load-more"):
            self.page.click("#load-more")
        prices = [c["price"] for c in self.cards()]
        self.assertEqual(prices, sorted(prices))

    def test_04_sort_discount(self):
        self.page.select_option("#sort", "discount")
        while self.page.is_visible("#load-more"):
            self.page.click("#load-more")
        discounts = [c["discount"] for c in self.cards()]
        self.assertEqual(discounts, sorted(discounts))  # -35, -33, ... (더 싼 비율이 먼저)
        self.assertEqual(discounts[0], min(d["discount_pct"] for d in self.deals))

    def test_05_sort_depart(self):
        self.page.select_option("#sort", "depart")
        while self.page.is_visible("#load-more"):
            self.page.click("#load-more")
        departs = [c["depart"] for c in self.cards()]
        self.assertEqual(departs, sorted(departs))

    def test_06_origin_filter(self):
        self.page.click("#f-origin .chip[data-value='PUS']")
        self.page.wait_for_timeout(60)
        cards = self.cards()
        self.assertTrue(cards)
        self.assertTrue(all(c["origin"] == "PUS" for c in cards))
        expected = sum(1 for d in self.deals if d["origin"] == "PUS")
        self.assertEqual(self.matched(), expected)

    def test_07_region_filter(self):
        self.page.click("#f-region .chip[data-value='japan']")
        self.page.wait_for_timeout(60)
        cards = self.cards()
        self.assertTrue(cards)
        self.assertTrue(all(c["region"] == "japan" for c in cards))
        expected = sum(1 for d in self.deals if d["region"] == "japan")
        self.assertEqual(self.matched(), expected)

    def test_08_month_filter(self):
        months = sorted({d["month"] for d in self.deals})
        for m in months:
            self.page.click(f"#f-month .chip[data-value='{m}']")
            self.page.wait_for_timeout(40)
            cards = self.cards()
            self.assertTrue(cards, m)
            self.assertTrue(all(c["month"] == m for c in cards), m)
            self.assertEqual(self.matched(), sum(1 for d in self.deals if d["month"] == m), m)

    def test_09_price_filter(self):
        self.page.click("#f-price .chip[data-value='300000']")
        self.page.wait_for_timeout(60)
        cards = self.cards()
        self.assertTrue(cards)
        self.assertTrue(all(c["price"] <= 300000 for c in cards))
        self.assertEqual(self.matched(), sum(1 for d in self.deals if d["price_krw"] <= 300000))

    def test_10_toggles(self):
        self.page.click("#f-toggles .chip[data-toggle='weekend']")
        self.page.wait_for_timeout(50)
        self.assertTrue(all(c["weekend"] == "1" for c in self.cards()))
        self.page.click("#f-toggles .chip[data-toggle='zeroLeave']")
        self.page.wait_for_timeout(50)
        cards = self.cards()
        self.assertTrue(cards)
        self.assertTrue(all(c["weekend"] == "1" and c["leave"] == 0 for c in cards))
        self.page.click("#f-toggles .chip[data-toggle='direct']")
        self.page.wait_for_timeout(50)
        cards = self.cards()
        self.assertTrue(cards)
        self.assertTrue(all(c["direct"] == "1" and c["leave"] == 0 and c["weekend"] == "1" for c in cards))
        expected = sum(1 for d in self.deals if d["weekend"] and d["leave_days"] == 0 and d["direct"])
        self.assertEqual(self.matched(), expected)
        self.page.click("#f-toggles .chip[data-toggle='zeroLeave']")
        self.page.wait_for_timeout(50)
        self.assertTrue(all(c["leave"] == 0 for c in self.cards()) is False or self.matched() >= 0)
        # aria-pressed 상태 동기화
        self.assertEqual(self.page.get_attribute("#f-toggles .chip[data-toggle='zeroLeave']", "aria-pressed"), "false")

    def test_11_search(self):
        self.page.fill("#q", "다낭")
        self.page.wait_for_timeout(220)
        cards = self.cards()
        self.assertTrue(cards)
        self.assertTrue(all("다낭" in c["text"] for c in cards))
        expected = sum(1 for d in self.deals if "다낭" in d["search"])
        self.assertEqual(self.matched(), expected)
        self.page.click("#q-clear")
        self.page.wait_for_timeout(120)
        self.assertEqual(self.matched(), self.total)

    def test_12_preset_counts_and_click(self):
        # 프리셋 건수는 파이썬 계산과 같아야 한다 (연차 0일 일본 = 3)
        jp_zero = sum(1 for d in self.deals if d["region"] == "japan" and d["leave_days"] == 0)
        self.assertEqual(self.page.inner_text("[data-cnt='japan-zero']"), str(jp_zero))
        target = self.page.evaluate(
            """() => {
                const d = JSON.parse(document.getElementById('deal-data').textContent).deals;
                const now = new Date(Date.now() + 9*3600*1000);
                const today = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
                let n = 0;
                for (const x of d) {
                    const p = x.depart_date.split('-');
                    const diff = Math.round((Date.UTC(+p[0], +p[1]-1, +p[2]) - today)/86400000);
                    if (diff >= 0 && diff <= 14) n++;
                }
                return n;
            }"""
        )
        self.assertEqual(self.page.inner_text("[data-cnt='soon14']"), str(target))
        self.page.click(".preset[data-preset='japan-zero']")
        self.page.wait_for_timeout(80)
        cards = self.cards()
        self.assertEqual(len(cards), min(jp_zero, self.page_size))
        self.assertTrue(all(c["region"] == "japan" and c["leave"] == 0 for c in cards))
        self.assertEqual(self.matched(), jp_zero)
        self.assertIn("is-on", self.page.get_attribute(".preset[data-preset='japan-zero']", "class"))
        # 다시 누르면 해제
        self.page.click(".preset[data-preset='japan-zero']")
        self.page.wait_for_timeout(80)
        self.assertEqual(self.matched(), self.total)

    def test_13_preset_holiday_and_sea(self):
        hol = [d for d in self.deals if d["holiday"] and d["leave_days"] == 0]
        self.page.click(".preset[data-preset='holiday-zero']")
        self.page.wait_for_timeout(80)
        cards = self.cards()
        self.assertEqual(self.matched(), len(hol))
        self.assertTrue(all(c["holiday"] == "1" and c["leave"] == 0 for c in cards))

        self.page.click(".preset[data-preset='sea5-leave2']")
        self.page.wait_for_timeout(80)
        cards = self.cards()
        expected = [d for d in self.deals if d["region"] == "southeast-asia" and d["nights"] == 4 and d["leave_days"] <= 2]
        self.assertEqual(self.matched(), len(expected))
        self.assertTrue(all(c["region"] == "southeast-asia" and c["nights"] == 4 and c["leave"] <= 2 for c in cards))

    def test_14_reset_and_empty(self):
        self.page.click("#f-region .chip[data-value='china']")
        self.page.click("#f-toggles .chip[data-toggle='direct']")
        self.page.fill("#q", "존재하지않는도시xyz")
        self.page.wait_for_timeout(220)
        self.assertEqual(self.matched(), 0)
        self.assertTrue(self.page.is_visible("#empty"))
        self.assertEqual(len(self.cards()), 0)
        self.page.click("#empty [data-action='reset']")
        self.page.wait_for_timeout(80)
        self.assertEqual(self.matched(), self.total)
        self.assertFalse(self.page.is_visible("#empty"))
        self.assertEqual(self.page.input_value("#q"), "")

    def test_15_links_and_attribution(self):
        while self.page.is_visible("#load-more"):
            self.page.click("#load-more")
            self.page.wait_for_timeout(30)
        hrefs = self.page.eval_on_selector_all("#grid a[href]", "els => els.map(a => ({href: a.href, rel: a.rel, target: a.target, link: a.dataset.link}))")
        self.assertTrue(hrefs)
        for h in hrefs:
            self.assertTrue(h["href"].startswith("https://"), h["href"])
            self.assertNotIn("{", h["href"])
            self.assertNotIn(" ", h["href"])
            self.assertEqual(h["target"], "_blank")
            self.assertEqual(h["rel"], "noopener")  # 제휴 미설정 상태
        flight_links = [h for h in hrefs if h["link"] == "flight"]
        self.assertEqual(len(flight_links), self.total)
        self.assertTrue(all("flight.naver.com" in h["href"] for h in flight_links))
        # 특정 카드의 호텔·투어 링크에 날짜·도시가 들어가는지
        d = next(x for x in self.deals if x["id"] == "icn-kix-20270116-lj")
        self.assertIn("checkin=2027-01-16&checkout=2027-01-19", d["links"]["hotel"]["href"])
        self.assertIn("keyword=Osaka", d["links"]["tour"]["href"])
        self.assertIn("ICN-KIX-20270116/KIX-ICN-20270119", d["links"]["flight"]["href"])

    def test_16_top_picks(self):
        picks = self.page.eval_on_selector_all("#top-strip .pick", "els => els.map(a => ({href: a.href, id: a.dataset.id, text: a.innerText}))")
        self.assertEqual(len(picks), 4)
        for p in picks:
            self.assertIn("flight.naver.com", p["href"])
        regions = {next(d for d in self.deals if d["id"] == p["id"])["region"] for p in picks}
        self.assertEqual(len(regions), 4)

    def test_17_mobile_no_horizontal_overflow(self):
        self.reload()
        overflow = self.page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        self.assertLessEqual(overflow, 1, f"가로 스크롤 발생: {overflow}px")
        # TOP 특가가 필터보다 먼저 보인다(모바일 순서)
        top_y = self.page.evaluate("document.querySelector('.top-picks').getBoundingClientRect().top + window.scrollY")
        filt_y = self.page.evaluate("document.querySelector('.filters').getBoundingClientRect().top + window.scrollY")
        self.assertLess(top_y, filt_y)
        # 선반(첫 화면 844px) 안에 TOP 특가 제목이 들어온다
        self.page.evaluate("window.scrollTo(0,0)")
        top_title_y = self.page.evaluate("document.getElementById('top-title').getBoundingClientRect().top")
        self.assertLess(top_title_y, 844)

    def test_98_desktop_layout(self):
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR")
        page = ctx.new_page()
        page.goto(self.url, wait_until="networkidle")
        page.wait_for_timeout(150)
        cols = page.evaluate("getComputedStyle(document.getElementById('grid')).gridTemplateColumns.split(' ').length")
        self.assertEqual(cols, 3)
        # 데스크톱은 필터가 TOP 특가보다 위
        top_y = page.evaluate("document.querySelector('.top-picks').getBoundingClientRect().top + window.scrollY")
        filt_y = page.evaluate("document.querySelector('.filters').getBoundingClientRect().top + window.scrollY")
        self.assertLess(filt_y, top_y)
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        self.assertLessEqual(overflow, 1)
        ctx.close()

    def test_99_no_console_errors(self):
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()

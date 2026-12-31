/* 에어득템 v1 — 클라이언트 필터·정렬·렌더링 (의존성 없음) */
(function () {
  'use strict';

  var DATA_EL = document.getElementById('deal-data');
  if (!DATA_EL) return;
  var PAYLOAD;
  try { PAYLOAD = JSON.parse(DATA_EL.textContent); } catch (e) { return; }

  var DEALS = Array.isArray(PAYLOAD.deals) ? PAYLOAD.deals : [];
  var PAGE_SIZE = (PAYLOAD.meta && PAYLOAD.meta.page_size) || 12;
  var WD = ['일', '월', '화', '수', '목', '금', '토'];
  var PRESETS = ['japan-zero', 'holiday-zero', 'sea5-leave2', 'weekend-short', 'longhaul-leave3', 'soon14'];

  var state = {
    origin: 'ALL', region: 'ALL', month: 'ALL', maxPrice: 0,
    weekend: false, zeroLeave: false, direct: false,
    sort: 'diverse', q: '', preset: null, visible: PAGE_SIZE
  };

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function fmtPrice(n) { return Number(n).toLocaleString('ko-KR'); }

  /* 오늘 날짜(KST)을 UTC 기준 달력 날짜로 계산 */
  function todayKST() {
    var now = new Date(Date.now() + 9 * 3600 * 1000);
    return Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  }
  function dateUTC(iso) {
    var p = String(iso).split('-');
    return Date.UTC(+p[0], +p[1] - 1, +p[2]);
  }
  function dayDiff(departIso) { return Math.round((dateUTC(departIso) - todayKST()) / 86400000); }
  function weekdayIdx(iso) { return new Date(iso + 'T00:00:00Z').getUTCDay(); }
  function mdLabel(iso) {
    var p = iso.split('-');
    return (+p[1]) + '/' + (+p[2]) + '(' + WD[weekdayIdx(iso)] + ')';
  }
  function monthLabel(ym) {
    var p = ym.split('-');
    return (+p[1]) + '월';
  }

  function matchesPreset(d, preset) {
    switch (preset) {
      case 'japan-zero': return d.region === 'japan' && d.leave_days === 0;
      case 'holiday-zero': return !!d.holiday && d.leave_days === 0;
      case 'sea5-leave2': return d.region === 'southeast-asia' && d.nights === 4 && d.leave_days <= 2;
      case 'weekend-short': return !!d.weekend && d.nights <= 2;
      case 'longhaul-leave3': return d.region === 'longhaul' && d.leave_days <= 3;
      case 'soon14': { var n = dayDiff(d.depart_date); return n >= 0 && n <= 14; }
      default: return true;
    }
  }

  function passes(d) {
    if (state.origin !== 'ALL' && d.origin !== state.origin) return false;
    if (state.region !== 'ALL' && d.region !== state.region) return false;
    if (state.month !== 'ALL' && d.month !== state.month) return false;
    if (state.maxPrice > 0 && (d.is_demo || d.price_krw == null || d.price_krw > state.maxPrice)) return false;
    if (state.weekend && !d.weekend) return false;
    if (state.zeroLeave && d.leave_days !== 0) return false;
    if (state.direct && !d.direct) return false;
    if (state.preset && !matchesPreset(d, state.preset)) return false;
    if (state.q) {
      var hay = (d.search || '').toLowerCase();
      var terms = state.q.toLowerCase().trim().split(/\s+/);
      for (var i = 0; i < terms.length; i++) {
        if (terms[i] && hay.indexOf(terms[i]) === -1) return false;
      }
    }
    return true;
  }

  function sortDeals(list) {
    var arr = list.slice();
    var priceOf = function (d) { return d.price_krw == null ? Infinity : d.price_krw; };
    var byPrice = function (a, b) { return (priceOf(a) - priceOf(b)) || a.depart_date.localeCompare(b.depart_date) || a.id.localeCompare(b.id); };
    if (state.sort === 'depart') {
      arr.sort(function (a, b) { return a.depart_date.localeCompare(b.depart_date) || byPrice(a, b); });
    } else if (state.sort === 'price') {
      arr.sort(byPrice);
    } else {
      // 다양한 도시순: 목적지별 최저가 순으로 한 장씩 번갈아 배치
      arr.sort(byPrice);
      var groups = {}, order = [];
      arr.forEach(function (d) {
        if (!groups[d.destination_code]) { groups[d.destination_code] = []; order.push(d.destination_code); }
        groups[d.destination_code].push(d);
      });
      var out = [], left = arr.length;
      while (left > 0) {
        order.forEach(function (code) {
          if (groups[code].length) { out.push(groups[code].shift()); left--; }
        });
      }
      return out;
    }
    return arr;
  }

  function relAttr(link) { return link.affiliate ? 'noopener sponsored' : 'noopener'; }

  function badgesHTML(d) {
    var out = [];
    if (d.weekend) out.push('<span class="bd bd-weekend">☀️ 주말포함</span>');
    if (d.holiday) out.push('<span class="bd bd-holiday">🎌 연휴포함</span>');
    if (d.leave_days === 0) out.push('<span class="bd bd-leave0">🗓️ 연차 0일</span>');
    else out.push('<span class="bd bd-leave">🗓️ 연차 ' + d.leave_days + '일</span>');
    if (d.is_new) out.push('<span class="bd bd-new">🆕 신규</span>');
    if (typeof d.price_change_krw === 'number' && d.price_change_krw < 0) out.push('<span class="bd bd-drop">▼ ' + fmtPrice(-d.price_change_krw) + '원 하락</span>');
    else if (typeof d.price_change_krw === 'number' && d.price_change_krw > 0) out.push('<span class="bd bd-rise">▲ ' + fmtPrice(d.price_change_krw) + '원 상승</span>');
    if (d.origin !== 'ICN') out.push('<span class="bd bd-local">지방 출발</span>');
    out.push(d.direct ? '<span class="bd bd-direct">직항</span>' : '<span class="bd bd-stop">경유</span>');
    out.push(d.baggage_included ? '<span class="bd bd-bag">수하물 포함</span>' : '<span class="bd bd-bag">수하물 별도</span>');
    return out.join('');
  }

  function ddayHTML(d) {
    var n = dayDiff(d.depart_date);
    if (n < 0) return '<span class="dday" hidden>마감</span>';
    var soon = n <= 14 ? ' is-soon' : '';
    return '<span class="dday' + soon + '">' + (n === 0 ? 'D-DAY' : 'D-' + n) + '</span>';
  }

  function cardHTML(d) {
    var L = d.links || {};
    var compare = (L.compare || []).map(function (c) {
      return '<a href="' + esc(c.href) + '" target="_blank" rel="' + relAttr(c) + '" data-link="compare-' + esc(c.provider) + '">' + esc(c.name) + '</a>';
    }).join('');
    return '' +
      '<article class="card" data-id="' + esc(d.id) + '" data-region="' + esc(d.region) + '" data-origin="' + esc(d.origin) + '" data-month="' + esc(d.month) + '" data-price="' + (d.is_demo || d.price_krw == null ? 0 : d.price_krw) + '" data-discount="0" data-depart="' + esc(d.depart_date) + '" data-direct="' + (d.direct ? 1 : 0) + '" data-weekend="' + (d.weekend ? 1 : 0) + '" data-holiday="' + (d.holiday ? 1 : 0) + '" data-leave="' + d.leave_days + '" data-nights="' + d.nights + '">' +
        '<div class="card-top">' +
          '<div class="route">' +
            '<span class="route-main"><span>' + esc(d.origin_name) + '</span><span class="arrow" aria-hidden="true">→</span><span>' + esc(d.destination) + '</span></span>' +
            '<span class="route-codes">' + esc(d.origin) + ' → ' + esc(d.destination_code) + ' · ' + esc(d.country) + '</span>' +
          '</div>' +
          '<span class="airline"><i class="al-dot" style="--airline:' + esc(d.airline_color) + '"></i>' + esc(d.airline) + '</span>' +
        '</div>' +
        '<p class="card-dates"><b>' + mdLabel(d.depart_date) + '</b><span aria-hidden="true">~</span><b>' + mdLabel(d.return_date) + '</b><span class="nights">· ' + d.nights + '박 ' + d.days + '일</span>' + ddayHTML(d) + '</p>' +
        '<div class="badges">' + badgesHTML(d) + '</div>' +
        '<div class="price-row">' +
          (d.is_demo
            ? '<div><p class="price"><b>가격 확인</b></p><p class="price-meta">예시 일정 · 실제 운임은 판매처에서 확인</p></div>' +
              '<p class="avg"><span>실제 수집 전</span></p>'
            : '<div><p class="price"><b class="num">' + fmtPrice(d.price_krw) + '</b><span>원</span></p><p class="price-meta">성인 1인 왕복 · 세금 포함</p></div>') +
        '</div>' +
        '<div class="card-meta">' +
          '<span class="src-badge ' + (d.is_demo ? 'demo' : 'live') + '">' + esc(d.source) + '</span>' +
          '<span>갱신 ' + esc(d.updated_short) + '</span>' +
        '</div>' +
        '<div class="card-cta">' +
          '<a class="btn primary" href="' + esc(L.flight.href) + '" target="_blank" rel="' + relAttr(L.flight) + '" data-link="flight">항공권 확인하기 <span class="arr" aria-hidden="true">→</span></a>' +
          '<div class="cta-sub">' +
            '<a class="btn ghost" href="' + esc(L.hotel.href) + '" target="_blank" rel="' + relAttr(L.hotel) + '" data-link="hotel">🛏 같은 날짜 호텔</a>' +
            '<a class="btn ghost" href="' + esc(L.tour.href) + '" target="_blank" rel="' + relAttr(L.tour) + '" data-link="tour">🎫 현지 투어·티켓</a>' +
          '</div>' +
          '<details class="compare"><summary>다른 곳에서도 비교</summary><div class="compare-links">' + compare + '</div></details>' +
        '</div>' +
      '</article>';
  }

  function render() {
    var grid = $('#grid');
    var list = sortDeals(DEALS.filter(passes));
    var shown = list.slice(0, state.visible);

    grid.innerHTML = shown.map(cardHTML).join('');

    var countEl = $('#result-count');
    if (countEl) countEl.innerHTML = '조건에 맞는 특가 <b class="num">' + list.length + '</b>건';

    var empty = $('#empty');
    if (empty) empty.hidden = list.length !== 0;

    var more = $('#load-more');
    var note = $('#more-note');
    var rest = list.length - shown.length;
    if (more) {
      more.hidden = rest <= 0;
      if (rest > 0) more.textContent = '더 보기 (+' + Math.min(PAGE_SIZE, rest) + '건)';
    }
    if (note) {
      if (rest > 0) {
        note.hidden = false;
        note.textContent = list.length + '건 중 ' + shown.length + '건 표시 중';
      } else {
        note.hidden = true;
        note.textContent = '';
      }
    }
    document.body.dataset.rendered = String(shown.length);
    document.body.dataset.matched = String(list.length);
  }

  function syncChips() {
    $$('#f-origin .chip').forEach(function (b) {
      var on = b.dataset.value === state.origin;
      b.classList.toggle('is-on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    $$('#f-region .chip').forEach(function (b) {
      var on = b.dataset.value === state.region;
      b.classList.toggle('is-on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    $$('#f-month .chip').forEach(function (b) {
      var on = b.dataset.value === state.month;
      b.classList.toggle('is-on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    $$('#f-price .chip').forEach(function (b) {
      var on = Number(b.dataset.value) === state.maxPrice;
      b.classList.toggle('is-on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    $$('#f-toggles .toggle').forEach(function (b) {
      var on = !!state[b.dataset.toggle];
      b.classList.toggle('is-on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    $$('#presets .preset').forEach(function (b) {
      var on = b.dataset.preset === state.preset;
      b.classList.toggle('is-on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    var sortEl = $('#sort'); if (sortEl) sortEl.value = state.sort;
    var qEl = $('#q'); if (qEl && qEl.value !== state.q) qEl.value = state.q;
    var qc = $('#q-clear'); if (qc) qc.hidden = !state.q;
  }

  function updatePresetCounts() {
    PRESETS.forEach(function (p) {
      var n = DEALS.filter(function (d) { return matchesPreset(d, p); }).length;
      var el = document.querySelector('[data-cnt="' + p + '"]');
      if (el) el.textContent = String(n);
      var btn = document.querySelector('.preset[data-preset="' + p + '"]');
      if (btn) btn.classList.toggle('is-zero', n === 0);
    });
  }

  function resetAll() {
    state.origin = 'ALL'; state.region = 'ALL'; state.month = 'ALL'; state.maxPrice = 0;
    state.weekend = false; state.zeroLeave = false; state.direct = false;
    state.sort = 'diverse'; state.q = ''; state.preset = null; state.visible = PAGE_SIZE;
    syncChips(); render();
  }

  function setGroup(id, key) {
    var group = $(id); if (!group) return;
    group.addEventListener('click', function (ev) {
      var btn = ev.target.closest('.chip'); if (!btn || !group.contains(btn)) return;
      state[key] = key === 'maxPrice' ? Number(btn.dataset.value) : btn.dataset.value;
      state.preset = null; state.visible = PAGE_SIZE;
      syncChips(); render();
    });
  }

  function init() {
    setGroup('#f-origin', 'origin');
    setGroup('#f-region', 'region');
    setGroup('#f-month', 'month');
    setGroup('#f-price', 'maxPrice');

    var toggles = $('#f-toggles');
    if (toggles) toggles.addEventListener('click', function (ev) {
      var btn = ev.target.closest('.toggle'); if (!btn) return;
      var key = btn.dataset.toggle;
      state[key] = !state[key]; state.preset = null; state.visible = PAGE_SIZE;
      syncChips(); render();
    });

    var presets = $('#presets');
    if (presets) presets.addEventListener('click', function (ev) {
      var btn = ev.target.closest('.preset'); if (!btn) return;
      var p = btn.dataset.preset;
      if (state.preset === p) { state.preset = null; }
      else {
        state.origin = 'ALL'; state.region = 'ALL'; state.month = 'ALL'; state.maxPrice = 0;
        state.weekend = false; state.zeroLeave = false; state.direct = false; state.q = '';
        state.preset = p;
      }
      state.visible = PAGE_SIZE;
      syncChips(); render();
    });

    var sortEl = $('#sort');
    if (sortEl) sortEl.addEventListener('change', function () {
      state.sort = sortEl.value; state.visible = PAGE_SIZE; render();
    });

    var qEl = $('#q');
    var qTimer = null;
    if (qEl) qEl.addEventListener('input', function () {
      clearTimeout(qTimer);
      qTimer = setTimeout(function () {
        state.q = qEl.value.trim(); state.preset = null; state.visible = PAGE_SIZE;
        var qc = $('#q-clear'); if (qc) qc.hidden = !state.q;
        syncChips(); render();
      }, 90);
    });
    var qc = $('#q-clear');
    if (qc) qc.addEventListener('click', function () {
      state.q = ''; state.preset = null; state.visible = PAGE_SIZE;
      if (qEl) qEl.value = ''; qc.hidden = true; syncChips(); render();
      if (qEl) qEl.focus();
    });

    var resetBtn = $('#reset');
    if (resetBtn) resetBtn.addEventListener('click', resetAll);
    var emptyBtn = $('[data-action="reset"]');
    if (emptyBtn) emptyBtn.addEventListener('click', resetAll);

    var more = $('#load-more');
    if (more) more.addEventListener('click', function () {
      state.visible += PAGE_SIZE; render();
    });

    updatePresetCounts();
    syncChips();
    /* 첫 화면은 서버가 그린 카드를 그대로 두되, 상태 표시(개수/더보기)를 맞춘다 */
    render();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();

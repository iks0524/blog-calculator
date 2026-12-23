/* 공통 유틸리티 · 기준 데이터 로딩 · 탭/서브탭/URL 파라미터 · 모듈 등록
   상한가와 무한루프 금융 계산기 (100% 클라이언트 계산, 개인정보·입력값 서버 전송 없음) */
(function(){
'use strict';

var App = window.App = window.App || {};
App.rates = {};
App.modules = {};
window.BlogCalc = window.BlogCalc || {};

/* =====================================================================
   기본 DOM·포맷 유틸
   ===================================================================== */
function $(id){ return document.getElementById(id); }
function esc(s){
  return String(s).replace(/[&<>"']/g, function(c){
    return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
  });
}
function parseMoney(text){
  if (text === null || text === undefined) return NaN;
  var s = String(text).trim().replace(/[,_\s]/g, '');
  if (!s) return NaN;
  if (s.slice(-1) === '원') s = s.slice(0, -1);
  var mult = 1;
  if (s.slice(-1) === '억') { mult = 1e8; s = s.slice(0, -1); }
  else if (s.slice(-1) === '만') { mult = 1e4; s = s.slice(0, -1); }
  if (!s) return NaN;
  var v = Number(s);
  return isFinite(v) ? v * mult : NaN;
}
function parseNum(text){
  if (text === null || text === undefined) return NaN;
  var s = String(text).trim().replace(/[,_\s%]/g, '');
  if (!s) return NaN;
  var v = Number(s);
  return isFinite(v) ? v : NaN;
}
function readNum(id, dflt){
  var el = $(id); if (!el) return dflt;
  var raw = String(el.value).trim();
  if (raw === '') return dflt;
  var v = parseNum(raw);
  return isFinite(v) ? v : NaN;
}
function readMoney(id, dflt){
  var el = $(id); if (!el) return dflt;
  var raw = String(el.value).trim();
  if (raw === '') return dflt;
  var v = parseMoney(raw);
  return isFinite(v) ? v : NaN;
}
function readOptNum(id){
  var el = $(id); if (!el) return null;
  var raw = String(el.value).trim();
  if (raw === '') return null;
  var v = parseNum(raw);
  return isFinite(v) ? v : NaN;
}
function readOptMoney(id){
  var el = $(id); if (!el) return null;
  var raw = String(el.value).trim();
  if (raw === '') return null;
  var v = parseMoney(raw);
  return isFinite(v) ? v : NaN;
}

function fmtNum(v, digits){
  digits = digits || 0;
  if (v === null || v === undefined || !isFinite(v)) return '–';
  var f = Math.pow(10, digits);
  var n = Math.round(v * f) / f;
  if (Object.is(n, -0)) n = 0;
  return n.toLocaleString('ko-KR', {minimumFractionDigits: digits, maximumFractionDigits: digits});
}
function fmtWon(v, digits){ return fmtNum(v, digits) + '원'; }
function fmtEok(value, digits){
  digits = (digits === undefined) ? 2 : digits;
  var v = Number(value);
  if (!isFinite(v)) return '–';
  var sign = v < 0 ? '-' : '';
  v = Math.abs(v);
  if (v >= 1e12){
    var jo = Math.floor(v / 1e12);
    var rest = v - jo * 1e12;
    if (rest >= 1e8) return sign + jo + '조 ' + fmtNum(rest / 1e8, 0) + '억원';
    if (rest >= 1e4) return sign + jo + '조 ' + fmtNum(rest / 1e4, 0) + '만원';
    return sign + jo + '조원';
  }
  if (v >= 1e8){
    var eok = Math.floor(v / 1e8);
    var r2 = Math.round(v - eok * 1e8);
    if (r2 >= 10000) return sign + eok + '억 ' + fmtNum(r2 / 1e4, 0) + '만원';
    if (r2 > 0) return sign + eok + '억 ' + fmtNum(r2, 0) + '원';
    return sign + eok + '억원';
  }
  if (v >= 1e4){
    return sign + fmtNum(v / 1e4, digits) + '만원';
  }
  return sign + fmtNum(Math.round(v), 0) + '원';
}
/* 한글 금액 표기 (예: 1,400만 원, 1억 2,345만 원) */
function fmtKorWon(value, digits){
  var v = Number(value);
  if (!isFinite(v)) return '–';
  var sign = v < 0 ? '-' : '';
  v = Math.abs(v);
  if (v < 10000) return sign + fmtNum(Math.round(v)) + '원';
  if (v < 1e8){
    var d = (digits === undefined) ? (Math.round(v / 1e4) === v / 1e4 ? 0 : 1) : digits;
    return sign + fmtNum(v / 1e4, d) + '만 원';
  }
  var eok = Math.floor(v / 1e8);
  var rest = Math.round(v - eok * 1e8);
  if (rest === 0) return sign + fmtNum(eok) + '억 원';
  if (rest >= 10000) return sign + fmtNum(eok) + '억 ' + fmtNum(rest / 1e4, Math.round(rest / 1e4) === rest / 1e4 ? 0 : 1) + '만 원';
  return sign + fmtNum(eok) + '억 ' + fmtNum(rest) + '원';
}
/* 원 단위 + 한글 금액 병행 표기 (예: 14,000,000원 (1,400만 원)) */
function fmtWonBoth(v, digits){
  if (v === null || v === undefined || !isFinite(v)) return '–';
  if (Math.abs(v) < 10000) return fmtWon(v, digits);
  return fmtWon(v, digits) + ' (' + fmtKorWon(v) + ')';
}
function pct(v, digits){ return fmtNum(v, digits === undefined ? 2 : digits) + '%'; }
function signedPct(v, digits){ return (v >= 0 ? '+' : '') + fmtNum(v, digits === undefined ? 2 : digits) + '%'; }
function signedPctPoint(v, digits){ return (v >= 0 ? '+' : '') + fmtNum(v, digits === undefined ? 2 : digits) + '%p'; }
function fmtRate(pctVal){
  var r = Math.round(pctVal * 10000) / 10000;
  if (Object.is(r, -0)) r = 0;
  return r + '%';
}
function fmtShares(v){
  return Math.abs(v - Math.round(v)) < 1e-9 ? fmtNum(v, 0) : fmtNum(v, 2);
}
function trimNum(v){
  return Number(v).toLocaleString('ko-KR', {maximumFractionDigits: 4});
}
function floor10(x){
  if (!isFinite(x)) return 0;
  return Math.floor((x + 1e-7) / 10) * 10;
}

/* =====================================================================
   HTML 조각
   ===================================================================== */
function cellHtml(c, i){
  var cls = i > 0 ? 'num' : '';
  if (c && typeof c === 'object'){
    if (c.cls) cls += ' ' + c.cls;
    return '<td class="' + cls.trim() + '">' + c.html + '</td>';
  }
  var text = (c === null || c === undefined) ? '' : String(c);
  if (i > 0 && text.length > 24) cls += ' wrap';
  return '<td class="' + cls.trim() + '">' + esc(text) + '</td>';
}
function table(headers, rows){
  var h = '<div class="tw"><table><thead><tr>';
  for (var i = 0; i < headers.length; i++) h += '<th>' + esc(headers[i]) + '</th>';
  h += '</tr></thead><tbody>';
  for (var r = 0; r < rows.length; r++){
    var row = rows[r];
    var hl = row && row.__hl;
    var cells = hl ? row.cells : row;
    h += '<tr' + (hl ? ' class="hl"' : '') + '>';
    for (var c = 0; c < cells.length; c++) h += cellHtml(cells[c], c);
    h += '</tr>';
  }
  return h + '</tbody></table></div>';
}
function kpis(items, cls){
  var h = '<div class="kpis' + (cls ? ' ' + cls : '') + '">';
  for (var i = 0; i < items.length; i++){
    var it = items[i];
    h += '<div class="kpi' + (it.tone ? ' ' + it.tone : '') + '">'
       + '<div class="k-label">' + esc(it.label) + '</div>'
       + '<div class="k-value">' + esc(it.value) + '</div>'
       + (it.sub ? '<div class="k-sub">' + esc(it.sub) + '</div>' : '')
       + '</div>';
  }
  return h + '</div>';
}
function sec(title, inner){
  return '<section class="res-sec">' + (title ? '<h3>' + esc(title) + '</h3>' : '') + inner + '</section>';
}
function sumList(items){
  var h = '<ul class="sumlist">';
  for (var i = 0; i < items.length; i++) h += '<li>' + items[i] + '</li>';
  return h + '</ul>';
}
function details(summary, inner, open){
  return '<details class="more"' + (open ? ' open' : '') + '><summary>' + esc(summary) + '</summary><div class="more-body">' + inner + '</div></details>';
}
function detailsK(key, summary, inner, open){
  return '<details class="more" data-k="' + esc(key) + '"' + (open ? ' open' : '') + '><summary>' + esc(summary) + '</summary><div class="more-body">' + inner + '</div></details>';
}
function captureOpen(outEl){
  var st = {};
  if (!outEl) return st;
  var ds = outEl.querySelectorAll('details[data-k]');
  for (var i = 0; i < ds.length; i++) st[ds[i].getAttribute('data-k')] = ds[i].open;
  return st;
}
function heroResult(status, label, value, subHtml){
  var st = status || 'ok';
  return '<div class="hero-result ' + st + '">'
    + '<div class="hr-label">' + esc(label) + '</div>'
    + '<div class="hr-value">' + esc(value) + '</div>'
    + (subHtml ? '<div class="hr-sub">' + subHtml + '</div>' : '')
    + '</div>';
}
function badge(text, tone){
  return '<span class="badge ' + (tone || 'accent') + '">' + esc(text) + '</span>';
}
function checklist(items){
  var h = '<ul class="checklist">';
  for (var i = 0; i < items.length; i++){
    var it = items[i];
    var tone = it.tone || (it.pass ? 'ok' : 'bad');
    var label = it.badge || ({ok: '충족', warn: '주의', bad: '미충족'}[tone] || '');
    h += '<li class="' + tone + '">' + badge(label, tone)
      + '<span class="cl-body"><span class="cl-name">' + esc(it.name) + '</span>'
      + '<span class="cl-detail">' + esc(it.detail) + '</span></span></li>';
  }
  return h + '</ul>';
}
function sourcesList(sources){
  if (!sources || !sources.length) return '';
  var h = '<ol class="sources">';
  for (var i = 0; i < sources.length; i++){
    var s = sources[i];
    h += '<li>' + (s.url ? '<a href="' + esc(s.url) + '" target="_blank" rel="noopener noreferrer">' + esc(s.label) + '</a>' : esc(s.label)) + '</li>';
  }
  return h + '</ol>';
}
function showError(errId, outId, msg){
  var e = $(errId); if (!e) return;
  e.textContent = msg; e.hidden = false;
  var o = $(outId); if (o) o.innerHTML = '';
}
function clearError(errId){ var e = $(errId); if (e){ e.hidden = true; e.textContent = ''; } }

/* =====================================================================
   기준 연도·연도별 JSON
   ===================================================================== */
function getYear(){
  var el = $('h-year');
  var y = el ? parseInt(el.value, 10) : 2026;
  if (y !== 2026 && y !== 2027) y = 2026;
  return y;
}
function yearRates(year){
  var y = year || getYear();
  return App.rates[y] || App.rates[2026] || null;
}
var STATUS_LABEL = {confirmed: '확정', decided: '의결(시행령 확인 필요)', unconfirmed: '미확정(현행 기준 가정)'};
var STATUS_TONE = {confirmed: 'ok', decided: 'warn', unconfirmed: 'warn'};
function statusPills(rates, section, keys){
  var sec = rates && rates[section];
  if (!sec || !sec.item_status) return '';
  var h = '<div class="status-pills">';
  var list = keys || Object.keys(sec.item_status);
  for (var i = 0; i < list.length; i++){
    var k = list[i];
    var it = sec.item_status[k];
    if (!it) continue;
    var tone = STATUS_TONE[it.status] || 'warn';
    h += '<span class="badge ' + tone + '" title="' + esc(it.basis || '') + '">' + esc(labelForItem(k, rates)) + ' · ' + esc(STATUS_LABEL[it.status] || it.status) + '</span>';
  }
  return h + '</div>';
}
var ITEM_LABEL = {
  health_rate_pct: '건강보험료율', ltc_rate_pct: '장기요양보험료율', ltc_ratio_pct: '장기요양 비율',
  point_value: '부과점수당 금액', min_premium: '지역 하한', max_premium: '지역 상한',
  income_floor_monthly: '소득월액 28만원 기준', property_deduction: '재산 기본공제',
  property_grades: '재산등급 점수표', rounding_unit: '10원 미만 절사',
  income_limit: '소득요건 2,000만원', income_limit_high_property: '고재산 소득 1,000만원',
  property_limit: '재산 5.4억원', property_limit_high: '재산 9억원', sibling_property_limit: '형제자매 재산 1.8억원',
  financial_threshold: '금융소득 1,000만원', business_exception_limit: '사업소득 500만원 예외',
  pension_credit: '연금 세액공제', stress_dsr_2026: '스트레스 DSR(2026)', stress_dsr_2027h1: '스트레스 DSR(2027 상반기)',
  acquisition_2026: '취득세(2026)', acquisition_2027: '취득세(2027)', dividend_tax_2026: '배당소득세', dividend_tax_2027: '배당소득세(2027)',
  distribution_tax_2026: '분배금 과세', distribution_tax_2027: '분배금 과세(2027)'
};
function labelForItem(k, rates){
  if (rates && rates.year === 2027 && (k === 'income_limit')) return '피부양자 소득·재산 기준';
  return ITEM_LABEL[k] || k;
}

async function loadRates(){
  var years = [2026, 2027];
  await Promise.all(years.map(function(y){
    return fetch('rates-' + y + '.json', {cache: 'no-store'}).then(function(r){
      if (!r.ok) throw new Error('rates-' + y + '.json 불러오기 실패 (HTTP ' + r.status + ')');
      return r.json();
    }).then(function(json){
      App.rates[y] = json;
    });
  }));
}

/* =====================================================================
   월간/연간 입력 토글
   ===================================================================== */
function unitOf(id){
  var box = document.querySelector('[data-unit-for="' + id + '"]');
  if (!box) return 'annual';
  var b = box.querySelector('.unit-btn.active');
  return b ? b.getAttribute('data-unit') : 'annual';
}
function setUnit(id, unit){
  var box = document.querySelector('[data-unit-for="' + id + '"]');
  if (!box) return;
  var btns = box.querySelectorAll('.unit-btn');
  for (var i = 0; i < btns.length; i++){
    btns[i].classList.toggle('active', btns[i].getAttribute('data-unit') === unit);
  }
}
/* 단위 전환 시 표시값 반올림(예: 연 10,000,001원 ÷ 12 → 월 833,333원)으로
   원본 연간 금액이 손실되지 않도록, 입력창별로 단위·표시값·원본 연간 금액을 함께 보관한다.
   사용자가 숫자 입력창을 직접 고치면(syncUnitInput) 그 값 기준으로 원본을 갱신한다. */
var unitState = {};
var unitSwitching = false;
function storedBaseOf(id, unit, displayValue){
  var st = unitState[id];
  if (st && st.unit === unit && st.display === String(displayValue)) return st.base;
  return null;
}
function annualBaseOf(id, unit, displayValue){
  var st = storedBaseOf(id, unit, displayValue);
  if (st !== null) return st;
  var raw = String(displayValue).trim();
  if (raw === '') return 0;
  var v = parseMoney(raw);
  if (!isFinite(v)) return null;
  return unit === 'monthly' ? v * 12 : v;
}
function syncUnitInput(id){
  var el = $(id);
  if (!el) return;
  var raw = String(el.value);
  if (raw.trim() === ''){ delete unitState[id]; return; }
  var v = parseMoney(raw);
  if (!isFinite(v)){ delete unitState[id]; return; }
  var unit = unitOf(id);
  unitState[id] = { unit: unit, display: raw, base: unit === 'monthly' ? v * 12 : v };
}
/* 단위 버튼 클릭 시 호출: 표시값만 환산하고 원본 연간 금액은 보존한다. */
function convertUnit(id, newUnit){
  if (newUnit !== 'monthly' && newUnit !== 'annual') return false;
  var curUnit = unitOf(id);
  if (curUnit === newUnit) return false;
  var el = $(id);
  if (el){
    var raw = String(el.value);
    var base = annualBaseOf(id, curUnit, raw);
    if (raw.trim() !== '' && base !== null && isFinite(base)){
      if (newUnit === 'monthly'){
        var m = base / 12;
        el.value = Math.abs(m - Math.round(m)) < 0.5 ? fmtNum(Math.round(m)) : fmtNum(m, 2);
        unitState[id] = { unit: 'monthly', display: String(el.value), base: base };
      } else {
        var disp = Math.abs(base - Math.round(base)) < 1e-9 ? fmtNum(Math.round(base)) : fmtNum(base, 2);
        el.value = disp;
        var exact = parseMoney(disp);
        unitState[id] = { unit: 'annual', display: disp, base: isFinite(exact) ? exact : base };
      }
    } else {
      delete unitState[id];
    }
  }
  setUnit(id, newUnit);
  return true;
}
/* 입력값을 연간 기준 금액으로 읽기 (월간 선택 시 ×12, 단 원본 연간 금액이 보존되어 있으면 그 값) */
function readAnnual(id, dflt){
  var v = readMoney(id, dflt);
  if (!isFinite(v)) return NaN;
  if (unitOf(id) !== 'monthly') return v;
  var el = $(id);
  if (el){
    var st = storedBaseOf(id, 'monthly', el.value);
    if (st !== null && isFinite(st)) return st;
  }
  return v * 12;
}
function updatePreviews(){
  var nodes = document.querySelectorAll('[data-unit-preview]');
  for (var i = 0; i < nodes.length; i++){
    var id = nodes[i].getAttribute('data-unit-preview');
    var el = $(id);
    if (!el) continue;
    var raw = String(el.value).trim();
    if (raw === ''){ nodes[i].textContent = ''; continue; }
    var v = parseMoney(raw);
    if (!isFinite(v)){ nodes[i].textContent = '숫자로 입력하세요 (예: 1200만원, 50만, 0)'; continue; }
    if (unitOf(id) === 'monthly'){
      var st = storedBaseOf(id, 'monthly', el.value);
      var annualBase = (st !== null && isFinite(st)) ? st : v * 12;
      if (Math.abs(annualBase - v * 12) > 1e-6){
        nodes[i].textContent = '월 ' + fmtWon(v) + ' 표시 · 연 ' + fmtWonBoth(annualBase) + ' 기준으로 계산 (연간 전환 시 복원)';
      } else {
        nodes[i].textContent = '월 ' + fmtWon(v) + ' × 12 = 연 ' + fmtWonBoth(v * 12);
      }
    } else {
      nodes[i].textContent = '연 ' + fmtWonBoth(v) + (v > 0 ? ' (월 ' + fmtWon(v / 12) + ')' : '');
    }
  }
}

/* =====================================================================
   모듈 등록·렌더·탭
   ===================================================================== */
function register(name, mod){
  App.modules[name] = mod || {};
  if (mod && mod.render && !App.modules[name].__wrapped){
    App.modules[name].__wrapped = true;
  }
}
function runRender(names){
  if (!names) names = Object.keys(App.modules);
  if (typeof names === 'string') names = [names];
  updatePreviews();
  for (var i = 0; i < names.length; i++){
    var m = App.modules[names[i]];
    if (m && typeof m.render === 'function'){
      try { m.render(); } catch (e) { console.error('render error [' + names[i] + ']', e); }
    }
  }
}
function renderAll(){
  updatePreviews();
  var names = Object.keys(App.modules);
  runRender(names);
  updatePreviews();
}

var TABS = ['covered-call', 'health', 'dsr', 'stock'];
function setTab(name, updateUrl){
  if (TABS.indexOf(name) < 0) name = 'covered-call';
  for (var i = 0; i < TABS.length; i++){
    var t = TABS[i];
    var btn = $('tab-' + t), panel = $('panel-' + t);
    if (!btn || !panel) continue;
    var on = (t === name);
    btn.setAttribute('aria-selected', on ? 'true' : 'false');
    btn.tabIndex = on ? 0 : -1;
    panel.hidden = !on;
  }
  if (updateUrl !== false && window.history && history.replaceState){
    try { history.replaceState(null, '', '?tab=' + name); } catch (e) {}
  }
}
function setSubtab(panelId){
  var target = $(panelId);
  if (!target) return;
  var scope = target.parentElement;
  var btns = scope ? scope.querySelectorAll('.subtab') : [];
  for (var i = 0; i < btns.length; i++){
    var id = btns[i].getAttribute('data-subtab');
    var on = (id === panelId);
    btns[i].setAttribute('aria-selected', on ? 'true' : 'false');
    var p = $(id);
    if (p) p.hidden = !on;
  }
}

/* URL 파라미터 */
function qsel(q, key, id){
  if (!q.has(key)) return;
  var el = $(id); if (!el) return;
  var v = q.get(key);
  for (var i = 0; i < el.options.length; i++){
    if (el.options[i].value === v){ el.value = v; return; }
  }
}
function qval(q, key, id){
  if (q.has(key)){ var el = $(id); if (el) el.value = q.get(key); }
}
function qchk(q, key, id){
  if (q.has(key)){ var el = $(id); if (el){ var v = q.get(key); el.checked = (v === '1' || v === 'true' || v === 'on'); } }
}
function qunit(q, key, id){
  if (q.get(key) === 'monthly' || q.get(key) === 'annual') setUnit(id, q.get(key));
}
function applyQuery(tab, q){
  if (q.has('year')) { var yEl = $('h-year'); if (yEl) yEl.value = (q.get('year') === '2027' ? '2027' : '2026'); }
  if (tab === 'covered-call'){
    qval(q, 'initial', 'cc-initial'); qval(q, 'monthly', 'cc-monthly');
    qval(q, 'growth', 'cc-growth'); qval(q, 'yield', 'cc-yield');
    qval(q, 'years', 'cc-years'); qval(q, 'tax', 'cc-tax');
    qsel(q, 'reinvest', 'cc-reinvest');
  } else if (tab === 'health'){
    qsel(q, 'relation', 'h-relation');
    qval(q, 'fin', 'h-fin'); qval(q, 'publicPension', 'h-public'); qval(q, 'earned', 'h-earned');
    qval(q, 'business', 'h-business'); qval(q, 'other', 'h-other'); qval(q, 'property', 'h-property');
    qchk(q, 'registered', 'h-registered'); qchk(q, 'rental', 'h-rental'); qchk(q, 'includeUnder10m', 'h-include-fun');
    qchk(q, 'disabled', 'h-disabled'); qchk(q, 'veteran', 'h-veteran');
    qunit(q, 'finUnit', 'h-fin'); qunit(q, 'publicUnit', 'h-public'); qunit(q, 'earnedUnit', 'h-earned');
    qunit(q, 'businessUnit', 'h-business'); qunit(q, 'otherUnit', 'h-other');
    // 부부 계산기
    qval(q, 'aFin', 'hc-fin'); qval(q, 'aPublic', 'hc-public'); qval(q, 'aEarned', 'hc-earned');
    qval(q, 'aBusiness', 'hc-business'); qval(q, 'aOther', 'hc-other'); qval(q, 'aProperty', 'hc-property');
    qchk(q, 'aRegistered', 'hc-registered'); qchk(q, 'aRental', 'hc-rental'); qchk(q, 'aDisabled', 'hc-disabled'); qchk(q, 'aVeteran', 'hc-veteran');
    qval(q, 'bFin', 'hs-fin'); qval(q, 'bPublic', 'hs-public'); qval(q, 'bEarned', 'hs-earned');
    qval(q, 'bBusiness', 'hs-business'); qval(q, 'bOther', 'hs-other'); qval(q, 'bProperty', 'hs-property');
    qchk(q, 'bRegistered', 'hs-registered'); qchk(q, 'bRental', 'hs-rental'); qchk(q, 'bDisabled', 'hs-disabled'); qchk(q, 'bVeteran', 'hs-veteran');
    qchk(q, 'coupleConservative', 'hc-conservative');
    // 금융소득 역산 (reverse* 별칭 + 건강보험 입력과 같은 이름의 파라미터도 허용)
    qsel(q, 'reverseRelation', 'rv-relation');
    qval(q, 'reversePublic', 'rv-public'); qval(q, 'reverseEarned', 'rv-earned'); qval(q, 'reverseBusiness', 'rv-business');
    qval(q, 'reverseOther', 'rv-other'); qval(q, 'reverseProperty', 'rv-property'); qval(q, 'reverseFin', 'rv-fin');
    if (q.has('publicPension')) $('rv-public').value = q.get('publicPension');
    if (q.has('earned')) $('rv-earned').value = q.get('earned');
    if (q.has('business')) $('rv-business').value = q.get('business');
    if (q.has('other')) $('rv-other').value = q.get('other');
    if (q.has('property')) $('rv-property').value = q.get('property');
    if (q.has('fin')) $('rv-fin').value = q.get('fin');
    if (q.has('relation')) qsel(q, 'relation', 'rv-relation');
    qchk(q, 'reverseRegistered', 'rv-registered'); if (q.has('registered')) $('rv-registered').checked = (q.get('registered') === '1' || q.get('registered') === 'true' || q.get('registered') === 'on');
    qchk(q, 'reverseRental', 'rv-rental'); if (q.has('rental')) $('rv-rental').checked = (q.get('rental') === '1' || q.get('rental') === 'true' || q.get('rental') === 'on');
    qchk(q, 'reverseDisabled', 'rv-disabled'); if (q.has('disabled')) $('rv-disabled').checked = (q.get('disabled') === '1' || q.get('disabled') === 'true' || q.get('disabled') === 'on');
    qchk(q, 'reverseVeteran', 'rv-veteran'); if (q.has('veteran')) $('rv-veteran').checked = (q.get('veteran') === '1' || q.get('veteran') === 'true' || q.get('veteran') === 'on');
    qchk(q, 'reverseConservative', 'rv-include-fun'); if (q.has('includeUnder10m')) $('rv-include-fun').checked = (q.get('includeUnder10m') === '1' || q.get('includeUnder10m') === 'true' || q.get('includeUnder10m') === 'on');
    qval(q, 'etfYield', 'rv-yield'); qval(q, 'taxableRatio', 'rv-taxable'); qval(q, 'dividendTax', 'rv-tax'); qval(q, 'additionalInvest', 'rv-add');
    // 연금
    qsel(q, 'basis', 'p-basis');
    qval(q, 'income', 'p-income'); qval(q, 'pension', 'p-pension'); qval(q, 'irp', 'p-irp'); qval(q, 'isa', 'p-isa');
  } else if (tab === 'dsr'){
    qval(q, 'income', 'd-income'); qval(q, 'rate', 'd-rate'); qval(q, 'years', 'd-years');
    qval(q, 'limit', 'd-limit'); qval(q, 'existing', 'd-existing'); qval(q, 'loan', 'd-loan');
    qsel(q, 'region', 'd-region'); qsel(q, 'rateType', 'd-type'); qval(q, 'fixedYears', 'd-fixed'); qval(q, 'stressRate', 'd-stress');
    qval(q, 'price', 'a-price'); qval(q, 'existingHomes', 'a-homes');
    qchk(q, 'adjust', 'a-adjust'); qchk(q, 'corporate', 'a-corporate'); qchk(q, 'temporary2', 'a-temp2'); qchk(q, 'areaOver85', 'a-over85');
  } else if (tab === 'stock'){
    qval(q, 'price', 's-price'); qval(q, 'eps', 's-eps'); qval(q, 'bps', 's-bps'); qval(q, 'roe', 's-roe');
    qval(q, 'netIncome', 's-net-income'); qval(q, 'sharesOutstanding', 's-shares-out'); qval(q, 'epsGrowth', 's-eps-growth');
    qval(q, 'targetPer', 's-target-per'); qval(q, 'targetPbr', 's-target-pbr'); qval(q, 'requiredReturn', 's-req');
    qval(q, 'margin', 's-margin'); qval(q, 'dps', 's-dps'); qval(q, 'payoutRatio', 's-payout');
    qval(q, 'divGrowth', 's-div-growth'); qval(q, 'priceGrowth', 's-price-growth');
    qval(q, 'years', 's-years'); qval(q, 'shares', 's-shares'); qval(q, 'tax', 's-tax');
    qsel(q, 'reinvest', 's-reinvest');
  }
}

/* =====================================================================
   초기화
   ===================================================================== */
function updateYearUI(){
  var year = getYear();
  var r = yearRates(year);
  var box = $('h-year-status');
  if (box && r){
    var html = '';
    if (year === 2027){
      html += '<div class="alertbox">2027년 기준: 확정된 항목(건강보험료율 7.19%·부과점수당 211.5원 동결, 장기요양 0.9994%)과 미확정 항목(상·하한 고시, 재산등급 점수표, 피부양자·연금·취득세 기준 등)이 섞여 있습니다. 미확정 항목은 2026년 기준을 유지한다는 가정으로 계산합니다.</div>';
      html += '<div class="status-pills">'
        + badge('건강보험료율 7.19% · 확정', 'ok')
        + badge('부과점수당 211.5원 · 확정', 'ok')
        + badge('장기요양 0.9994% (13.90%) · 의결', 'warn')
        + badge('상·하한 20,160원 / 4,591,740원 · 미확정(2026 기준)', 'warn')
        + badge('피부양자·연금·취득세 기준 · 미확정(현행 유지 가정)', 'warn')
        + '</div>';
    } else {
      html += '<div class="status-pills">'
        + badge('2026년 기준 · 공식 고시·법령 확정', 'ok')
        + badge('건강보험료율 7.19%', 'accent')
        + badge('장기요양 0.9448% → 건강보험료의 13.14%', 'accent')
        + badge('부과점수당 211.5원', 'accent')
        + badge('상·하한 20,160원 / 4,591,740원', 'accent')
        + '</div>';
    }
    box.innerHTML = html;
  }
  var yrBadge = $('basis-line');
  if (yrBadge){
    var r26 = App.rates[2026];
    var bd = (r26 && r26.basis_date) || '2026-12-21';
    yrBadge.textContent = '기준일 ' + bd + ' · 최종 수정일 ' + ((r26 && r26.last_updated) || bd) + ' · 100% 브라우저 계산(입력값 서버 저장 없음)';
  }
}

/* 단위 토글 배선: 입력창 직접 편집 감지 + 단위 버튼 클릭 처리 */
function initUnitToggles(){
  // 단위 입력창을 사용자가 직접 고치면 그 값 기준으로 원본 연간 금액 갱신
  var unitBoxes = document.querySelectorAll('[data-unit-for]');
  for (var u = 0; u < unitBoxes.length; u++){
    (function(id){
      var el = $(id);
      if (!el) return;
      el.addEventListener('input', function(){ if (!unitSwitching) syncUnitInput(id); });
    })(unitBoxes[u].getAttribute('data-unit-for'));
  }
  // 월간/연간 토글: 표시값은 환산하되 원본 연간 금액은 보존 (convertUnit)
  document.addEventListener('click', function(e){
    var btn = e.target && e.target.closest ? e.target.closest('.unit-btn') : null;
    if (!btn) return;
    e.preventDefault();
    var box = btn.parentElement;
    var id = box.getAttribute('data-unit-for');
    var newUnit = btn.getAttribute('data-unit');
    if (!convertUnit(id, newUnit)) return;
    updatePreviews();
    var el = $(id);
    if (el){
      unitSwitching = true;
      try { el.dispatchEvent(new Event('input', {bubbles: true})); } finally { unitSwitching = false; }
    }
  });
}

function initUI(){
  var tabBtns = document.querySelectorAll('.tab');
  for (var i = 0; i < tabBtns.length; i++){
    tabBtns[i].addEventListener('click', function(){
      setTab(this.getAttribute('data-tab'), true);
      window.scrollTo({ top: 0, behavior: 'auto' });
    });
  }
  var subBtns = document.querySelectorAll('.subtab');
  for (var j = 0; j < subBtns.length; j++){
    subBtns[j].addEventListener('click', function(){ setSubtab(this.getAttribute('data-subtab')); });
  }
  var hYear = $('h-year');
  if (hYear){
    hYear.addEventListener('change', function(){
      updateYearUI();
      runRender(['health', 'couple', 'reverse', 'pension']);
    });
  }
  var pcc = $('panel-covered-call');
  if (pcc){ pcc.addEventListener('input', function(){ runRender('coveredcall'); }); pcc.addEventListener('change', function(){ runRender('coveredcall'); }); }
  var ph = $('panel-health');
  if (ph){
    ph.addEventListener('input', function(){ updatePreviews(); runRender(['health', 'couple', 'reverse', 'pension']); });
    ph.addEventListener('change', function(){ updatePreviews(); runRender(['health', 'couple', 'reverse', 'pension']); });
  }
  var pd = $('panel-dsr');
  if (pd){
    pd.addEventListener('input', function(){ updatePreviews(); runRender(['dsr', 'acquisition']); });
    pd.addEventListener('change', function(){ updatePreviews(); runRender(['dsr', 'acquisition']); });
  }
  var ps = $('panel-stock');
  if (ps){
    ps.addEventListener('input', function(){ updatePreviews(); runRender('stock'); });
    ps.addEventListener('change', function(){ updatePreviews(); runRender('stock'); });
  }
  initUnitToggles();
  // 모듈별 초기 훅 (프리셋 등)
  var names = Object.keys(App.modules);
  for (var m = 0; m < names.length; m++){
    var mod = App.modules[names[m]];
    if (mod && typeof mod.init === 'function'){
      try { mod.init(); } catch (err) { console.error('init error [' + names[m] + ']', err); }
    }
  }
}

async function boot(){
  var loading = $('app-loading');
  try {
    await loadRates();
  } catch (err){
    console.error(err);
    if (loading) loading.textContent = '기준 데이터를 불러오지 못했습니다: ' + err.message + ' — 페이지를 새로고침해 주세요.';
    return;
  }
  if (loading) loading.hidden = true;
  updateYearUI();
  initUI();
  var q = new URLSearchParams(window.location.search);
  var tab = q.get('tab');
  if (TABS.indexOf(tab) < 0) tab = 'covered-call';
  var sub = q.get('sub');
  if (sub === 'pension') setSubtab('pension-panel');
  else if (sub === 'acq') setSubtab('acq-panel');
  else if (sub === 'couple') setSubtab('couple-panel');
  else if (sub === 'reverse') setSubtab('reverse-panel');
  else if (sub === 'health') setSubtab('health-panel');
  applyQuery(tab, q);
  setTab(tab, false);
  renderAll();
  updateYearUI();
}

App.$ = $; App.esc = esc; App.badge = badge; App.heroResult = heroResult; App.details = details; App.detailsK = detailsK; App.captureOpen = captureOpen;
App.fmt = {num: fmtNum, won: fmtWon, eok: fmtEok, korWon: fmtKorWon, wonBoth: fmtWonBoth, pct: pct,
  signedPct: signedPct, signedPctPoint: signedPctPoint, rate: fmtRate, shares: fmtShares, trimNum: trimNum};
App.parse = {money: parseMoney, num: parseNum, readNum: readNum, readMoney: readMoney, readOptNum: readOptNum, readOptMoney: readOptMoney, readAnnual: readAnnual};
App.ui = {table: table, kpis: kpis, sec: sec, sumList: sumList, checklist: checklist, sourcesList: sourcesList, showError: showError, clearError: clearError};
App.getYear = getYear; App.yearRates = yearRates; App.statusPills = statusPills;
App.unitOf = unitOf; App.setUnit = setUnit; App.updatePreviews = updatePreviews;
App.convertUnit = convertUnit; App.syncUnitInput = syncUnitInput; App.initUnitToggles = initUnitToggles;
App.register = register; App.runRender = runRender; App.renderAll = renderAll; App.setTab = setTab; App.setSubtab = setSubtab;
App.qval = qval; App.qchk = qchk; App.qsel = qsel; App.floor10 = floor10; App.boot = boot;

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
else boot();

})();

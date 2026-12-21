/* 3-2. 주택 취득세 계산기 */
(function(){
'use strict';
var App = window.App;
var $ = App.$, esc = App.esc;
var fmtNum = App.fmt.num, fmtWon = App.fmt.won, fmtEok = App.fmt.eok, fmtWonBoth = App.fmt.wonBoth, fmtRate = App.fmt.rate;
var pct = App.fmt.pct, signedPctPoint = App.fmt.signedPctPoint;
var readMoney = App.parse.readMoney;
var table = App.ui.table, kpis = App.ui.kpis, sec = App.ui.sec, showError = App.ui.showError, clearError = App.ui.clearError, sourcesList = App.ui.sourcesList;
var heroResult = App.heroResult, detailsK = App.detailsK, captureOpen = App.captureOpen;

var DEFAULT_ACQ = {
  basic_bracket_1: 600000000, basic_bracket_2: 900000000,
  basic_rate_low_pct: 1.0, basic_rate_high_pct: 3.0,
  mid_multiplier: 0.6666666666666666, mid_minus: 3.0,
  adjust_2_rate_pct: 8.0, adjust_3_rate_pct: 12.0, non_adjust_3_rate_pct: 8.0, non_adjust_4_rate_pct: 12.0,
  corporate_rate_pct: 12.0, edu_basic_ratio: 0.10, edu_mid_pct: 0.4,
  farm_basic_pct: 0.2, farm_mid_pct: 0.6, farm_high_pct: 1.0
};
function acqRates(rates){
  if (rates) return rates;
  if (App.rates && App.rates[2026] && App.rates[2026].acquisition) return App.rates[2026].acquisition;
  return DEFAULT_ACQ;
}
function basicAcqRatePct(price, rates){
  var A = acqRates(rates);
  if (price <= A.basic_bracket_1) return A.basic_rate_low_pct;
  if (price <= A.basic_bracket_2){
    var eok = price / 100000000;
    var raw = eok * A.mid_multiplier - A.mid_minus;
    return Math.floor(raw * 10000 + 0.5 + 1e-9) / 10000;
  }
  return A.basic_rate_high_pct;
}
function acqRateAndKind(price, homesAfter, adjust, corporate, temporary2, rates){
  var A = acqRates(rates);
  if (corporate) return { rate: A.corporate_rate_pct, kind: 'high12', desc: '법인 주택 취득(주택 수 무관 ' + A.corporate_rate_pct + '%)' };
  var baseRate = basicAcqRatePct(price, A);
  if (homesAfter <= 1) return { rate: baseRate, kind: 'basic', desc: '1세대 1주택 기본세율(1~3%)' };
  if (temporary2 && homesAfter === 2) return { rate: baseRate, kind: 'basic', desc: '일시적 2주택(기한 내 종전주택 처분 시 기본세율)' };
  if (homesAfter === 2){
    if (adjust) return { rate: A.adjust_2_rate_pct, kind: 'mid8', desc: '조정대상지역 1세대 2주택 중과 ' + A.adjust_2_rate_pct + '%' };
    return { rate: baseRate, kind: 'basic', desc: '비조정대상지역 1세대 2주택 기본세율(1~3%)' };
  }
  if (homesAfter === 3){
    if (adjust) return { rate: A.adjust_3_rate_pct, kind: 'high12', desc: '조정대상지역 1세대 3주택 이상 중과 ' + A.adjust_3_rate_pct + '%' };
    return { rate: A.non_adjust_3_rate_pct, kind: 'mid8', desc: '비조정대상지역 1세대 3주택 중과 ' + A.non_adjust_3_rate_pct + '%' };
  }
  return { rate: A.non_adjust_4_rate_pct, kind: 'high12', desc: '1세대 4주택 이상 중과 ' + A.non_adjust_4_rate_pct + '%' };
}
function calcAcq(price, homesAfter, adjust, corporate, temporary2, areaOver85, rates){
  var A = acqRates(rates);
  var rk = acqRateAndKind(price, homesAfter, adjust, corporate, temporary2, A);
  var rate = rk.rate, eduPct, farmPct;
  if (rk.kind === 'basic'){ eduPct = rate * A.edu_basic_ratio; farmPct = areaOver85 ? A.farm_basic_pct : 0; }
  else if (rk.kind === 'mid8'){ eduPct = A.edu_mid_pct; farmPct = areaOver85 ? A.farm_mid_pct : 0; }
  else { eduPct = A.edu_mid_pct; farmPct = areaOver85 ? A.farm_high_pct : 0; }
  var acqTax = price * rate / 100;
  var eduTax = price * eduPct / 100;
  var farmTax = price * farmPct / 100;
  return {
    homesAfter: homesAfter, ratePct: rate, kind: rk.kind, desc: rk.desc,
    eduPct: eduPct, farmPct: farmPct, acqTax: acqTax, eduTax: eduTax, farmTax: farmTax,
    total: acqTax + eduTax + farmTax, totalPct: rate + eduPct + farmPct
  };
}

function renderAcq(){
  var errId = 'a-error', outId = 'a-result';
  var out = $(outId);
  var prevOpen = captureOpen(out);
  var price = readMoney('a-price', NaN);
  var homes = parseInt($('a-homes').value, 10);
  if (!isFinite(price) || price <= 0) return showError(errId, outId, '취득가액을 0보다 큰 숫자로 입력하세요. (예: 8억, 850000000)');
  if (!isFinite(homes) || homes < 0 || homes > 20) return showError(errId, outId, '취득 전 보유 주택 수는 0~20 사이 정수로 입력하세요.');
  clearError(errId);

  var adjust = $('a-adjust').checked;
  var corporate = $('a-corporate').checked;
  var temp2 = $('a-temp2').checked;
  var over85 = $('a-over85').checked;
  var homesAfter = homes + 1;
  var res = calcAcq(price, homesAfter, adjust, corporate, temp2, over85);
  var R = App.yearRates(2026);

  var html = '';
  html += heroResult('ok', '예상 취득세 합계 · ' + homesAfter + '주택 · ' + (adjust ? '조정대상지역' : '비조정대상지역') + (corporate ? ' · 법인' : ''),
    fmtEok(res.total),
    fmtWonBoth(res.total) + ' · 총부담률 ' + fmtRate(res.totalPct) + ' · <b>' + esc(res.desc) + '</b>');

  html += sec('핵심 요약', kpis([
    { label: '예상 취득세 합계', value: fmtEok(res.total), sub: fmtWonBoth(res.total), tone: 'ok' },
    { label: '총부담률', value: fmtRate(res.totalPct), sub: '취득세 ' + fmtRate(res.ratePct) + ' + 지방교육세 + 농특세' },
    { label: '취득세', value: fmtWon(res.acqTax), sub: '세율 ' + fmtRate(res.ratePct) + ' · ' + fmtEok(res.acqTax) },
    { label: '지방교육세 · 농특세', value: fmtWon(res.eduTax + res.farmTax), sub: '교육세 ' + fmtWon(res.eduTax) + ' / 농특세 ' + fmtWon(res.farmTax) }
  ]));

  html += sec('예상 취득세',
    '<p class="lead">취득가액 ' + fmtWonBoth(price) + ' · 취득 후 ' + homesAfter + '주택(보유 ' + homes + '채) · '
    + (adjust ? '조정대상지역' : '비조정대상지역') + ' · 전용 ' + (over85 ? '85㎡ 초과(농특세 대상)' : '85㎡ 이하(농특세 비과세)')
    + (corporate ? ' · 법인' : '') + (temp2 ? ' · 일시적 2주택' : '') + '</p>'
    + table(['세목', '세율', '세액', '요약'], [
      ['취득세', fmtRate(res.ratePct), fmtNum(res.acqTax) + '원', fmtEok(res.acqTax)],
      ['지방교육세', fmtRate(res.eduPct), fmtNum(res.eduTax) + '원', fmtEok(res.eduTax)],
      ['농어촌특별세', res.farmPct > 0 ? fmtNum(res.farmPct, 1) + '%' : '비과세', fmtNum(res.farmTax) + '원', fmtEok(res.farmTax)],
      ['합계', fmtRate(res.totalPct), fmtNum(res.total) + '원', fmtWonBoth(res.total)]
    ]));

  var specs = [
    ['1주택 (무주택→1주택)', 1, false, false],
    ['2주택 · 비조정', 2, false, false],
    ['2주택 · 조정대상', 2, true, false],
    ['3주택 · 비조정', 3, false, false],
    ['3주택 · 조정대상', 3, true, false],
    ['4주택 이상', 4, false, false],
    ['법인', 1, false, true]
  ];
  var cRows = [];
  for (var i = 0; i < specs.length; i++){
    var sp = specs[i];
    var c = calcAcq(price, sp[1], sp[2], sp[3], false, over85);
    var isCur = false;
    if (corporate) isCur = (sp[0] === '법인');
    else if (homesAfter >= 4) isCur = (sp[0] === '4주택 이상');
    else if (homesAfter === 1) isCur = (sp[0].indexOf('1주택') === 0);
    else if (homesAfter === 2) isCur = (sp[0] === (adjust ? '2주택 · 조정대상' : '2주택 · 비조정'));
    else if (homesAfter === 3) isCur = (sp[0] === (adjust ? '3주택 · 조정대상' : '3주택 · 비조정'));
    var label = sp[0] + (isCur ? ' ★' : '');
    var row = [label, fmtRate(c.ratePct), fmtNum(c.acqTax), fmtNum(c.eduTax), fmtNum(c.farmTax), fmtNum(c.total), pct(c.totalPct)];
    if (isCur) cRows.push({ __hl: true, cells: row }); else cRows.push(row);
  }
  html += sec('주택 수·지역별 취득세 비교',
    detailsK('a-cmp', '주택 수·지역별 비교표 펼치기 (매수가 ' + fmtEok(price) + ')',
      table(['구분', '취득세율', '취득세(원)', '지방교육세(원)', '농특세(원)', '총액(원)', '총부담률'], cRows)
      + '<p class="lead" style="margin-top:10px">★ = 현재 입력 조건 구분 (일시적 2주택·법인은 별도 표기)</p>', prevOpen['a-cmp']));

  html += sec('기준·출처', detailsK('a-src', '계산 기준일·공식 출처 보기',
    '<p class="lead">' + esc((R.acquisition && R.acquisition.note) || '') + '</p>'
    + '<p class="lead">기준일 ' + esc(R.basis_date) + ' · 최종 수정일 ' + esc(R.last_updated) + '</p>'
    + sourcesList(R.sources), prevOpen['a-src']));

  out.innerHTML = html;
}

function resetAcq(){
  $('a-price').value = '8억'; $('a-homes').value = '0';
  $('a-adjust').checked = false; $('a-corporate').checked = false; $('a-temp2').checked = false; $('a-over85').checked = false;
}
function init(){
  var aChips = document.querySelectorAll('[data-a-preset]');
  for (var e = 0; e < aChips.length; e++){
    aChips[e].addEventListener('click', function(){
      var p = this.getAttribute('data-a-preset');
      resetAcq();
      if (p === 'ex8'){ $('a-price').value = '8억'; $('a-over85').checked = true; }
      App.runRender('acquisition');
    });
  }
}

App.register('acquisition', { render: renderAcq, init: init });
window.BlogCalc.basicAcqRatePct = basicAcqRatePct;
window.BlogCalc.calcAcq = calcAcq;

})();

/* 3-1. 2026 스트레스 DSR 주담대 한도 계산기 */
(function(){
'use strict';
var App = window.App;
var $ = App.$, esc = App.esc;
var fmtNum = App.fmt.num, fmtWon = App.fmt.won, fmtEok = App.fmt.eok, fmtWonBoth = App.fmt.wonBoth;
var pct = App.fmt.pct, signedPctPoint = App.fmt.signedPctPoint;
var readMoney = App.parse.readMoney, readNum = App.parse.readNum, readOptNum = App.parse.readOptNum;
var table = App.ui.table, kpis = App.ui.kpis, sec = App.ui.sec, showError = App.ui.showError, clearError = App.ui.clearError, sourcesList = App.ui.sourcesList;
var heroResult = App.heroResult, badge = App.badge, detailsK = App.detailsK, captureOpen = App.captureOpen;

var DEFAULT_DSR = {
  metro_stress_rate: 0.0300,
  local_stress_rate: 0.0150,
  local_apply_ratio: 0.50,
  metro_type_ratios: {
    mixed: [[0.30, 0.80], [0.50, 0.60], [0.70, 0.40], [1e9, 0.0]],
    periodic: [[0.30, 0.40], [0.50, 0.30], [0.70, 0.20], [1e9, 0.0]]
  },
  local_type_ratios: {
    mixed: [[0.30, 0.60], [0.50, 0.40], [0.70, 0.20], [1e9, 0.0]],
    periodic: [[0.30, 0.30], [0.50, 0.20], [0.70, 0.10], [1e9, 0.0]]
  }
};
var REGION_LABEL = { none: '스트레스 미적용', metro: '수도권·규제지역', local: '지방(비규제)' };
var TYPE_LABEL = { variable: '변동형', mixed: '혼합형', periodic: '주기형', fixed: '만기 고정' };

function dsrRates(rates){
  if (rates) return rates;
  if (App.rates && App.rates[2026] && App.rates[2026].dsr) return App.rates[2026].dsr;
  return DEFAULT_DSR;
}
function annuityPayment(principal, annualRate, years){
  var n = years * 12;
  if (n <= 0) return 0;
  var r = annualRate / 12;
  if (r === 0) return principal / n;
  return principal * r / (1 - Math.pow(1 + r, -n));
}
function maxLoanFromPayment(monthlyPayment, annualRate, years){
  var n = years * 12;
  if (monthlyPayment <= 0 || n <= 0) return 0;
  var r = annualRate / 12;
  if (r === 0) return monthlyPayment * n;
  return monthlyPayment * (1 - Math.pow(1 + r, -n)) / r;
}
function stressAddon(region, rateType, fixedYears, maturity, override, rates){
  if (override !== null && override !== undefined) return override;
  if (region === 'none' || rateType === 'fixed') return 0;
  var D = dsrRates(rates);
  if (rateType === 'variable') return region === 'metro' ? D.metro_stress_rate : D.local_stress_rate * D.local_apply_ratio;
  if (maturity <= 0) return 0;
  var share = fixedYears / maturity;
  var tab = region === 'metro' ? D.metro_type_ratios : D.local_type_ratios;
  var rows = tab[rateType] || [];
  var factor = 0;
  for (var i = 0; i < rows.length; i++){
    if (share < rows[i][0]){ factor = rows[i][1]; break; }
  }
  if (region === 'metro') return D.metro_stress_rate * factor;
  return D.local_stress_rate * D.local_apply_ratio * factor;
}
function dsrScenario(income, rate, years, limit, existingAnnual, addon, loanAmount){
  var appliedRate = rate + addon;
  var annualLimit = income * limit;
  var annualAvailable = Math.max(0, annualLimit - existingAnnual);
  var monthlyAvailable = annualAvailable / 12;
  var maxLoan = maxLoanFromPayment(monthlyAvailable, appliedRate, years);
  var monthlyRepayActual = annuityPayment(maxLoan, rate, years);
  var annualRepayActual = monthlyRepayActual * 12;
  var dsrActual = income > 0 ? (annualRepayActual + existingAnnual) / income : 0;
  var monthlyRepayStress = annuityPayment(maxLoan, appliedRate, years);
  var dsrStress = income > 0 ? (monthlyRepayStress * 12 + existingAnnual) / income : 0;
  var totalInterest = monthlyRepayActual * years * 12 - maxLoan;
  var res = {
    addonPct: addon * 100, appliedRatePct: appliedRate * 100,
    annualLimit: annualLimit, annualAvailable: annualAvailable, monthlyAvailable: monthlyAvailable,
    maxLoan: maxLoan, monthlyRepaymentActual: monthlyRepayActual, annualRepaymentActual: annualRepayActual,
    dsrActual: dsrActual, dsrStress: dsrStress, totalInterest: totalInterest, limit: limit
  };
  if (loanAmount !== null && loanAmount !== undefined){
    var mActual = annuityPayment(loanAmount, rate, years);
    var mStress = annuityPayment(loanAmount, appliedRate, years);
    var dsrA = income > 0 ? (mActual * 12 + existingAnnual) / income : 0;
    var dsrS = income > 0 ? (mStress * 12 + existingAnnual) / income : 0;
    res.loanCheck = {
      loanAmount: loanAmount, monthlyActual: mActual, annualActual: mActual * 12, dsrActual: dsrA,
      monthlyStress: mStress, annualStress: mStress * 12, dsrStress: dsrS,
      pass: dsrS <= limit, totalInterest: mActual * years * 12 - loanAmount
    };
  }
  return res;
}

function renderDSR(){
  var errId = 'd-error', outId = 'd-result';
  var out = $(outId);
  var prevOpen = captureOpen(out);
  var income = readMoney('d-income', NaN);
  var ratePct = readNum('d-rate', NaN);
  var years = parseInt($('d-years').value, 10);
  var limitPct = readNum('d-limit', 40);
  var existing = readMoney('d-existing', 0);
  var loan = readMoney('d-loan', null);
  var fixedYears = parseInt($('d-fixed').value, 10);
  var overridePct = readOptNum('d-stress');
  var region = $('d-region').value;
  var rateType = $('d-type').value;

  if (!isFinite(income) || income <= 0) return showError(errId, outId, '연소득을 0보다 큰 숫자로 입력하세요. (예: 6000만원)');
  if (!isFinite(ratePct) || ratePct < 0) return showError(errId, outId, '약정 대출금리를 0 이상의 숫자로 입력하세요. (예: 4.5)');
  if (!isFinite(years) || years < 1 || years > 60) return showError(errId, outId, '만기는 1~60년 사이 정수로 입력하세요.');
  if (!isFinite(limitPct) || limitPct <= 0 || limitPct > 100) return showError(errId, outId, 'DSR 한도는 0 초과~100% 범위로 입력하세요. (은행 40)');
  if (!isFinite(existing) || existing < 0) return showError(errId, outId, '기존 대출 연간 원리금은 0 이상의 숫자로 입력하세요.');
  if (loan !== null && (!isFinite(loan) || loan < 0)) return showError(errId, outId, '대출금액은 0 이상의 숫자로 입력하세요. (예: 3억)');
  if (!isFinite(fixedYears) || fixedYears < 0) return showError(errId, outId, '고정기간·변동주기는 0 이상의 정수로 입력하세요.');
  if (overridePct !== null && !isFinite(overridePct)) return showError(errId, outId, '스트레스 가산금리를 숫자로 입력하세요. (예: 1.8)');
  clearError(errId);

  var rate = ratePct / 100, limit = limitPct / 100;
  var override = overridePct === null ? null : overridePct / 100;
  var R = App.yearRates(2026);
  var D = dsrRates();
  var addon = stressAddon(region, rateType, fixedYears, years, override, D);
  var base = dsrScenario(income, rate, years, limit, existing, addon, loan !== null && loan > 0 ? loan : null);

  var html = '';
  var headline;
  if (override !== null){
    headline = '스트레스 금리 직접 지정 +' + fmtNum(addon * 100, 2) + '%p → 심사금리 ' + fmtNum((rate + addon) * 100, 2) + '%';
  } else {
    headline = REGION_LABEL[region] + ' · ' + TYPE_LABEL[rateType]
      + ((rateType === 'mixed' || rateType === 'periodic') ? ' (고정 ' + fixedYears + '년)' : '')
      + ' → 스트레스 +' + fmtNum(addon * 100, 2) + '%p → 심사금리 ' + fmtNum((rate + addon) * 100, 2) + '%';
  }

  html += heroResult('ok', '최대 대출 가능 금액 (DSR ' + fmtNum(limitPct, 1) + '% · ' + years + '년 · ' + fmtNum(ratePct, 2) + '%)',
    fmtEok(base.maxLoan),
    fmtWonBoth(base.maxLoan) + ' · ' + esc(headline) + ' · 월 상환 여력 <b>' + fmtWon(base.monthlyAvailable) + '</b>');

  html += sec('핵심 요약', kpis([
    { label: '최대 대출 가능 금액', value: fmtEok(base.maxLoan), sub: fmtWonBoth(base.maxLoan), tone: 'ok' },
    { label: '월 상환 여력', value: fmtWon(base.monthlyAvailable), sub: '연 한도 ' + fmtWon(base.annualLimit) + ' − 기존 ' + fmtWon(existing) },
    { label: '심사 적용금리', value: fmtNum(base.appliedRatePct, 2) + '%', sub: '약정 ' + fmtNum(ratePct, 2) + '% + 스트레스 ' + fmtNum(addon * 100, 2) + '%p' },
    { label: '실제 DSR (약정금리 기준)', value: pct(base.dsrActual * 100), sub: '한도 ' + fmtNum(limitPct, 1) + '% 이내 · 심사 DSR ' + pct(base.dsrStress * 100) }
  ]));

  if (base.loanCheck){
    var lc = base.loanCheck;
    var lRows = [
      ['약정금리 기준', fmtNum(ratePct, 2) + '%', fmtNum(lc.monthlyActual) + '원', fmtNum(lc.annualActual) + '원', pct(lc.dsrActual * 100), '-'],
      ['스트레스 심사금리 기준', fmtNum((rate + addon) * 100, 2) + '%', fmtNum(lc.monthlyStress) + '원', fmtNum(lc.annualStress) + '원', pct(lc.dsrStress * 100),
        { html: lc.pass ? '<span class="badge ok">한도 이내(가능)</span>' : '<span class="badge bad">한도 초과(불가)</span>', cls: '' }]
    ];
    var lHtml = table(['구분', '적용금리', '월 원리금', '연 원리금', 'DSR', '판정'], lRows)
      + '<p class="lead" style="margin-top:10px">만기까지 총 이자(약정금리): ' + fmtWonBoth(lc.totalInterest) + '</p>';
    if (!lc.pass){
      lHtml += '<p class="lead" style="margin:6px 0 0">한도 내로 들이려면 약 <b>' + fmtEok(loan - base.maxLoan) + '</b> 줄이거나 만기 연장·고정금리 유형 변경을 검토해야 합니다.</p>';
    }
    html += sec('입력한 대출금 ' + fmtWonBoth(loan) + '의 DSR 판정',
      (lc.pass ? '<div class="verdict ok">한도 이내 — 대출 가능</div>' : '<div class="verdict bad">한도 초과 — 대출 불가</div>')
      + '<div style="margin-top:12px">' + lHtml + '</div>');
  }

  var detailHtml = '';
  detailHtml += '<h4>최대 대출 가능 금액 산출</h4>'
    + table(['구분', '금액·비율', '비고'], [
      ['연간 원리금 상환 한도 (소득 × DSR)', fmtNum(base.annualLimit) + '원', fmtEok(base.annualLimit)],
      ['기존 대출 연 원리금', fmtNum(existing) + '원', ''],
      ['신규 대출 연 상환 여력', fmtNum(base.annualAvailable) + '원', ''],
      ['월 상환 여력', fmtNum(base.monthlyAvailable) + '원', ''],
      ['심사 적용금리 (약정 + 스트레스)', fmtNum(base.appliedRatePct, 2) + '%', '약정 ' + fmtNum(ratePct, 2) + '% + ' + fmtNum(addon * 100, 2) + '%p'],
      ['최대 대출 가능 금액', fmtNum(base.maxLoan) + '원', '약 ' + fmtEok(base.maxLoan)],
      ['해당 대출의 실제 월 원리금 (약정금리)', fmtNum(base.monthlyRepaymentActual) + '원', '원리금균등'],
      ['실제 DSR (약정금리 기준)', pct(base.dsrActual * 100), '한도 ' + fmtNum(limitPct, 1) + '% 이내'],
      ['심사 DSR (스트레스 금리 기준)', pct(base.dsrStress * 100), '한도에 딱 맞게 산출'],
      ['만기까지 총 이자 (약정금리)', fmtNum(base.totalInterest) + '원', '약 ' + fmtEok(base.totalInterest)]
    ]);

  var scenarios = [
    ['스트레스 미적용', 0],
    ['지방 · 변동형', stressAddon('local', 'variable', 0, years, null, D)],
    ['수도권 · 주기형(5년 변동)', stressAddon('metro', 'periodic', Math.min(5, years), years, null, D)],
    ['수도권 · 혼합형(5년 고정)', stressAddon('metro', 'mixed', Math.min(5, years), years, null, D)],
    ['수도권 · 변동형', stressAddon('metro', 'variable', 0, years, null, D)],
    ['만기까지 고정', 0]
  ];
  var seen = {}, cmpRows = [];
  for (var s = 0; s < scenarios.length; s++){
    var key = Math.round(scenarios[s][1] * 100000) / 100000;
    if (seen[key]) continue;
    seen[key] = true;
    var scAddon = scenarios[s][1];
    var sc = dsrScenario(income, rate, years, limit, existing, scAddon);
    cmpRows.push([
      scenarios[s][0], '+' + fmtNum(scAddon * 100, 3) + '%p', fmtNum((rate + scAddon) * 100, 3) + '%',
      fmtNum(sc.maxLoan), fmtEok(sc.maxLoan), pct(sc.dsrActual * 100)
    ]);
  }
  detailHtml += '<h4>주요 시나리오별 최대 대출 한도 비교</h4>'
    + table(['시나리오', '스트레스 가산', '심사금리', '최대 대출(원)', '요약', '실제 DSR'], cmpRows);

  var levels = [50000000, 80000000, 100000000, 150000000];
  var salRows = [];
  for (var l = 0; l < levels.length; l++){
    var sc2 = dsrScenario(levels[l], rate, years, limit, 0, addon);
    salRows.push([fmtEok(levels[l]), fmtNum(sc2.maxLoan), fmtEok(sc2.maxLoan), fmtNum(sc2.monthlyRepaymentActual) + '원', pct(sc2.dsrActual * 100)]);
  }
  detailHtml += '<h4>연봉별 최대 대출 한도 (현재 조건)</h4>'
    + '<p class="lead">약정금리 ' + fmtNum(ratePct, 2) + '% · 만기 ' + years + '년 · DSR 한도 ' + fmtNum(limitPct, 1) + '% · 스트레스 +' + fmtNum(addon * 100, 2) + '%p · 기존 대출 없음 기준</p>'
    + table(['연소득', '최대 대출(원)', '최대 대출(요약)', '월 원리금(약정금리)', '실제 DSR'], salRows);
  html += sec('상세 계산·비교', detailsK('d-calc', '산출 내역·시나리오 비교 펼치기', detailHtml, prevOpen['d-calc']));

  html += sec('기준·출처', detailsK('d-src', '기준일·공식 출처 보기',
    '<p class="lead">' + esc(R.dsr.note) + '</p>'
    + '<p class="lead">2027년 상반기(2027-01-01~06-30)에도 수도권·규제지역 3%·3단계, 지방 0.75%·2단계가 유지될 예정입니다(금융위원회 2026-12-10 발표). 구체적 스트레스 금리 수치는 2026년 12월 말 은행연합회 고시 예정입니다.</p>'
    + '<p class="lead">기준일 ' + esc(R.basis_date) + ' · 최종 수정일 ' + esc(R.last_updated) + '</p>'
    + sourcesList(R.sources), prevOpen['d-src']));

  out.innerHTML = html;
}

function resetDSR(){
  $('d-income').value = '6,000만원'; $('d-rate').value = '4.5'; $('d-years').value = '30';
  $('d-limit').value = '40'; $('d-existing').value = '0'; $('d-loan').value = '';
  $('d-region').value = 'none'; $('d-type').value = 'variable'; $('d-fixed').value = '5'; $('d-stress').value = '';
}
function init(){
  var dChips = document.querySelectorAll('[data-d-preset]');
  for (var d = 0; d < dChips.length; d++){
    dChips[d].addEventListener('click', function(){
      var p = this.getAttribute('data-d-preset');
      resetDSR();
      if (p === 'metro-var'){ $('d-income').value = '5,000만원'; $('d-region').value = 'metro'; $('d-type').value = 'variable'; $('d-loan').value = '3억'; }
      App.runRender('dsr');
    });
  }
}

App.register('dsr', { render: renderDSR, init: init });
window.BlogCalc.annuityPayment = annuityPayment;
window.BlogCalc.stressAddon = stressAddon;
window.BlogCalc.dsrScenario = dsrScenario;

})();

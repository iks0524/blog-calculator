/* 2-4. 연금계좌(연금저축·IRP·ISA 전환) 세액공제 계산기 */
(function(){
'use strict';
var App = window.App;
var $ = App.$, esc = App.esc;
var fmtNum = App.fmt.num, fmtWon = App.fmt.won, fmtEok = App.fmt.eok, fmtWonBoth = App.fmt.wonBoth, fmtKorWon = App.fmt.korWon;
var readMoney = App.parse.readMoney;
var table = App.ui.table, kpis = App.ui.kpis, sec = App.ui.sec, sumList = App.ui.sumList;
var showError = App.ui.showError, clearError = App.ui.clearError, sourcesList = App.ui.sourcesList;
var heroResult = App.heroResult, badge = App.badge, detailsK = App.detailsK, captureOpen = App.captureOpen;

function calcPension(o, ratesInput){
  var year = o.year || App.getYear();
  var R = ratesInput || App.yearRates(year);
  var P = R.pension;
  var isSalary = o.basis === 'salary';
  var threshold = isSalary ? P.salary_threshold_low : P.total_income_threshold_low;
  var basisLabel = isSalary ? '총급여' : '종합소득금액';
  var low = o.income <= threshold;
  var rate = (low ? P.rate_low_pct : P.rate_high_pct) / 100;
  var rateIncome = (low ? P.income_tax_low_pct : P.income_tax_high_pct) / 100;
  var rateLocal = (low ? P.local_tax_low_pct : P.local_tax_high_pct) / 100;

  var pensionEligible = Math.min(o.pension, P.sub_limit);
  var baseEligible = Math.min(pensionEligible + o.irp, P.total_limit);
  var totalPaid = o.pension + o.irp;
  var baseExcluded = Math.max(0, totalPaid - baseEligible);
  if (o.pension > P.sub_limit && o.irp === 0) baseExcluded = Math.max(0, o.pension - P.sub_limit);
  var isaExtra = o.isa > 0 ? Math.min(o.isa * P.isa_transfer_rate, P.isa_transfer_cap) : 0;
  var eligibleTotal = baseEligible + isaExtra;
  return {
    year: year,
    basisLabel: basisLabel, threshold: threshold, low: low,
    ratePct: rate * 100, rateIncomePct: rateIncome * 100, rateLocalPct: rateLocal * 100,
    income: o.income,
    pension: o.pension, irp: o.irp, isa: o.isa,
    pensionEligible: pensionEligible,
    irpEligible: Math.max(0, baseEligible - pensionEligible),
    baseEligible: baseEligible, baseExcluded: baseExcluded, isaExtra: isaExtra,
    eligibleTotal: eligibleTotal,
    creditTotal: eligibleTotal * rate,
    creditIncome: eligibleTotal * rateIncome,
    creditLocal: eligibleTotal * rateLocal,
    maxBaseCredit: P.total_limit * rate,
    maxTotalCredit: (P.total_limit + P.isa_transfer_cap) * rate,
    monthlyToFillBase: P.total_limit / 12,
    paidLimit: P.paid_limit,
    paidRemaining: Math.max(0, P.paid_limit - totalPaid),
    rates: P
  };
}

function renderPension(){
  var errId = 'p-error', outId = 'p-result';
  var out = $(outId);
  var prevOpen = captureOpen(out);
  var income = readMoney('p-income', NaN);
  var pension = readMoney('p-pension', 0);
  var irp = readMoney('p-irp', 0);
  var isa = readMoney('p-isa', 0);
  if (!isFinite(income)) return showError(errId, outId, '소득금액을 숫자로 입력하세요. (예: 5000만원)');
  if (!isFinite(pension) || !isFinite(irp) || !isFinite(isa)) return showError(errId, outId, '납입액을 숫자로 입력하세요. (예: 600만원, 0)');
  if (income < 0 || pension < 0 || irp < 0 || isa < 0) return showError(errId, outId, '금액은 0 이상이어야 합니다.');
  clearError(errId);

  var year = App.getYear();
  var R = App.yearRates(year);
  var res = calcPension({ basis: $('p-basis').value, income: income, pension: pension, irp: irp, isa: isa, year: year }, R);

  var html = '';
  html += heroResult('ok', '연금계좌 세액공제 (' + year + '년 귀속) · ' + res.basisLabel + ' ' + fmtWonBoth(res.income),
    fmtWon(res.creditTotal),
    fmtKorWon(res.creditTotal) + ' · 공제율 <b>' + fmtNum(res.ratePct, 1) + '%</b> (지방소득세 포함) · 공제 대상 ' + fmtWonBoth(res.eligibleTotal)
    + ' · ' + fmtKorWon(res.threshold) + ' 이하 ' + (res.low ? '적용' : '초과'));

  html += sec('핵심 요약', kpis([
    { label: '공제율', value: fmtNum(res.ratePct, 1) + '%', sub: '소득세 ' + fmtNum(res.rateIncomePct, 0) + '% + 지방소득세 ' + fmtNum(res.rateLocalPct, 1) + '%', tone: 'ok' },
    { label: '합계 세액공제', value: fmtWon(res.creditTotal), sub: '공제 대상 ' + fmtWonBoth(res.eligibleTotal) + ' × ' + fmtNum(res.ratePct, 1) + '%', tone: 'ok' },
    { label: '한도 적용 후 제외 납입액', value: fmtWon(res.baseExcluded), sub: '과세이연 혜택은 유지' },
    { label: '최대 세액공제', value: fmtWon(res.maxBaseCredit), sub: 'ISA 전환 300만원 포함 시 ' + fmtWon(res.maxTotalCredit) }
  ]));

  html += sec('납입액과 세액공제 대상 금액',
    detailsK('p-detail', '납입액·세액공제 산출 내역 보기',
      table(['구분', '납입액(원)', '공제 대상 인정액(원)', '비고'], [
        ['연금저축', fmtNum(res.pension), fmtNum(res.pensionEligible), '단독 한도 600만원'],
        ['IRP·DC(퇴직연금)', fmtNum(res.irp), fmtNum(res.irpEligible), '연금저축과 합산 900만원 한도'],
        ['ISA 만기 전환 추가', fmtNum(res.isa), fmtNum(res.isaExtra), '전환금액의 10%, 최대 300만원']
      ])
      + '<h4>세액공제 효과</h4>'
      + table(['구분', '금액', '산식'], [
        ['공제 대상 합계', fmtWon(res.eligibleTotal), '기본 ' + fmtWon(res.baseEligible) + ' + ISA 전환 ' + fmtWon(res.isaExtra)],
        ['소득세 공제 (' + fmtNum(res.rateIncomePct, 0) + '%)', fmtWon(res.creditIncome), ''],
        ['지방소득세 공제 (' + fmtNum(res.rateLocalPct, 1) + '%)', fmtWon(res.creditLocal), ''],
        ['합계 세액공제', fmtWon(res.creditTotal), '= 공제 대상 × ' + fmtNum(res.ratePct, 1) + '%']
      ])
      + '<h4>참고</h4>' + sumList([
        '기본 한도(900만원)를 채우려면 월 ' + fmtWon(res.monthlyToFillBase) + '씩 납입',
        '최대 세액공제: 기본 900만원 기준 ' + fmtWonBoth(res.maxBaseCredit) + ' / ISA 전환 300만원 포함 시 ' + fmtWonBoth(res.maxTotalCredit),
        '연금계좌 연간 납입 한도 ' + fmtWon(res.paidLimit) + '(ISA 전환금 별도)까지 남은 여력: ' + fmtWonBoth(res.paidRemaining)
      ]), prevOpen['p-detail']));

  html += sec('기준·출처', detailsK('p-src', '기준 상태와 공식 출처 보기',
    '<p class="lead">' + esc((R.pension && R.pension.source_note) || '소득세법 제59조의3(2026-07-01 시행).') + '</p>'
    + (year === 2027 ? App.statusPills(R, 'pension') + '<p class="lead">2027년 연금계좌 세액공제는 변경이 확정되지 않아 2026년 기준을 유지한다는 가정으로 계산합니다.</p>' : '')
    + '<h4>공식 출처</h4>' + sourcesList(R.sources), prevOpen['p-src']));

  out.innerHTML = html;
}

function resetPension(){
  $('p-basis').value = 'salary'; $('p-income').value = '5,000만원';
  $('p-pension').value = '600만원'; $('p-irp').value = '300만원'; $('p-isa').value = '0';
}

function init(){
  var pChips = document.querySelectorAll('[data-p-preset]');
  for (var c = 0; c < pChips.length; c++){
    pChips[c].addEventListener('click', function(){ resetPension(); App.runRender('pension'); });
  }
}

App.register('pension', { render: renderPension, init: init });
window.BlogCalc.calcPension = calcPension;

})();

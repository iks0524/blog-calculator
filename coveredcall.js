/* 1. 커버드콜 ETF 복리·분배금 계산기 */
(function(){
'use strict';
var App = window.App;
var $ = App.$, esc = App.esc;
var fmtNum = App.fmt.num, fmtWon = App.fmt.won, fmtEok = App.fmt.eok, fmtWonBoth = App.fmt.wonBoth;
var pct = App.fmt.pct, signedPctPoint = App.fmt.signedPctPoint;
var readMoney = App.parse.readMoney, readNum = App.parse.readNum;
var table = App.ui.table, kpis = App.ui.kpis, sec = App.ui.sec, sumList = App.ui.sumList, showError = App.ui.showError, clearError = App.ui.clearError;
var heroResult = App.heroResult, detailsK = App.detailsK, captureOpen = App.captureOpen;

function calcCoveredCall(initial, monthly, priceGrowth, yieldRate, years, taxRate, reinvest){
  var monthlyGrowth = priceGrowth ? Math.pow(1 + priceGrowth, 1 / 12) - 1 : 0;
  var monthlyYield = yieldRate / 12;
  var value = initial, principal = initial, cash = 0;
  var cumGross = 0, cumNet = 0, cumTax = 0;
  var rows = [{
    year: 0, principal: principal, asset: value, cash: cash, totalAssets: value + cash,
    annualDistGross: 0, annualDistNet: 0, monthlyDistGross: 0, monthlyDistNet: 0,
    cumDistGross: 0, cumDistNet: 0, cumTax: 0, totalReturnPct: 0
  }];
  for (var year = 1; year <= years; year++){
    var yearGross = 0, yearNet = 0;
    for (var m = 0; m < 12; m++){
      value *= 1 + monthlyGrowth;
      if (monthly){ value += monthly; principal += monthly; }
      var gross = value * monthlyYield;
      var tax = gross * taxRate;
      var net = gross - tax;
      yearGross += gross; yearNet += net;
      cumGross += gross; cumTax += tax; cumNet += net;
      if (reinvest) value += net; else cash += net;
    }
    var totalAssets = value + cash;
    rows.push({
      year: year, principal: principal, asset: value, cash: cash, totalAssets: totalAssets,
      annualDistGross: yearGross, annualDistNet: yearNet,
      monthlyDistGross: yearGross / 12, monthlyDistNet: yearNet / 12,
      cumDistGross: cumGross, cumDistNet: cumNet, cumTax: cumTax,
      totalReturnPct: principal > 0 ? (totalAssets - principal) / principal * 100 : 0
    });
  }
  return { rows: rows, final: rows[rows.length - 1] };
}

var ccDetailMode = 'on';

function renderCC(){
  var errId = 'cc-error', outId = 'cc-result';
  var out = $(outId);
  var prevOpen = captureOpen(out);
  var initial = readMoney('cc-initial', NaN);
  var monthly = readMoney('cc-monthly', 0);
  var growthPct = readNum('cc-growth', 0);
  var yieldPct = readNum('cc-yield', 8);
  var years = parseInt($('cc-years').value, 10);
  var taxPct = readNum('cc-tax', 15.4);
  var mode = $('cc-reinvest').value;

  if (!isFinite(initial)) return showError(errId, outId, '초기 투자금을 숫자로 입력하세요. (예: 1억, 5000만원, 100000000)');
  if (!isFinite(monthly)) return showError(errId, outId, '매월 추가 납입액을 숫자로 입력하세요. (예: 50만원, 0)');
  if (!isFinite(growthPct)) return showError(errId, outId, '연 가격 성장률을 숫자로 입력하세요.');
  if (!isFinite(yieldPct)) return showError(errId, outId, '연 분배율을 숫자로 입력하세요.');
  if (!isFinite(taxPct)) return showError(errId, outId, '분배금 세율을 숫자로 입력하세요.');
  if (!isFinite(years) || years < 1 || years > 60) return showError(errId, outId, '시뮬레이션 기간은 1~60년 사이 정수로 입력하세요.');
  if (growthPct <= -100) return showError(errId, outId, '연 가격 성장률은 -100%보다 커야 합니다.');
  if (yieldPct < 0) return showError(errId, outId, '연 분배율은 0% 이상이어야 합니다.');
  if (taxPct < 0 || taxPct > 100) return showError(errId, outId, '분배금 세율은 0~100% 범위여야 합니다.');
  if (initial + monthly * years * 12 <= 0) return showError(errId, outId, '초기 투자금 또는 월 납입액이 0보다 커야 합니다.');
  clearError(errId);

  var args = [initial, monthly, growthPct / 100, yieldPct / 100, years, taxPct / 100];
  var on = calcCoveredCall.apply(null, args.concat([true]));
  var off = calcCoveredCall.apply(null, args.concat([false]));
  var diff = on.final.totalAssets - off.final.totalAssets;

  var html = '';
  html += heroResult('ok', '재투자 ON 최종 총자산 · ' + years + '년 후',
    fmtEok(on.final.totalAssets),
    fmtWonBoth(on.final.totalAssets) + ' · 총수익률 <b>' + pct(on.final.totalReturnPct) + '</b> · 재투자 OFF보다 <b>' + fmtEok(diff) + '</b> 많음');

  html += sec('핵심 요약', kpis([
    { label: '최종 총자산 · 재투자 ON', value: fmtEok(on.final.totalAssets), sub: fmtWonBoth(on.final.totalAssets) + ' · 수익률 ' + pct(on.final.totalReturnPct), tone: 'ok' },
    { label: '최종 총자산 · 재투자 OFF', value: fmtEok(off.final.totalAssets), sub: fmtWonBoth(off.final.totalAssets) + ' · 수익률 ' + pct(off.final.totalReturnPct) },
    { label: '재투자 ON − OFF 차이', value: fmtEok(diff), sub: signedPctPoint(on.final.totalReturnPct - off.final.totalReturnPct) + ' · 총자산 기준' },
    { label: '최종 월 분배금 (세후 · ON)', value: fmtWon(on.final.monthlyDistNet), sub: '연 세전 ' + fmtWon(on.final.annualDistGross) }
  ]));

  function summaryBlock(title, r, reinvest){
    var f = r.final;
    var items = [
      '최종 평가자산 <b>' + fmtWonBoth(f.asset) + '</b>' + (reinvest ? '' : ' · 누적 현금분배금 ' + fmtWonBoth(f.cash)),
      '최종 연 분배금(세전) ' + fmtWon(f.annualDistGross) + ' / 월 세전 ' + fmtWon(f.monthlyDistGross) + ' / 월 세후 ' + fmtWon(f.monthlyDistNet),
      '누적 원금 ' + fmtWonBoth(f.principal) + '<br>누적 세전 분배금 ' + fmtWon(f.cumDistGross) + ' · 누적 세후 분배금 ' + fmtWon(f.cumDistNet) + ' · 총 세금 ' + fmtWon(f.cumTax),
      '총자산 ' + fmtWonBoth(f.totalAssets) + ' · 총수익률 <b>' + pct(f.totalReturnPct) + '</b> (평가손익 ' + (f.totalAssets - f.principal >= 0 ? '+' : '') + fmtEok(f.totalAssets - f.principal) + ')'
    ];
    return '<h4>' + esc(title) + '</h4>' + sumList(items);
  }
  var sumHtml = '';
  if (mode === 'both') sumHtml = summaryBlock('재투자 ON (분배금 세후 재투자)', on, true) + summaryBlock('재투자 OFF (분배금 세후 현금 수령)', off, false);
  else if (mode === 'on') sumHtml = summaryBlock('재투자 ON (분배금 세후 재투자)', on, true);
  else sumHtml = summaryBlock('재투자 OFF (분배금 세후 현금 수령)', off, false);

  var cmpHtml = '';
  if (mode === 'both'){
    var cmpRows = [
      ['누적 원금', fmtNum(on.final.principal), fmtNum(off.final.principal), '0'],
      ['최종 평가자산', fmtNum(on.final.asset), fmtNum(off.final.asset), fmtNum(on.final.asset - off.final.asset)],
      ['누적 세후 분배금(참고)', fmtNum(on.final.cumDistNet), fmtNum(off.final.cumDistNet), fmtNum(on.final.cumDistNet - off.final.cumDistNet)],
      ['최종 총자산', fmtNum(on.final.totalAssets), fmtNum(off.final.totalAssets), fmtNum(on.final.totalAssets - off.final.totalAssets)],
      ['누적 세금', fmtNum(on.final.cumTax), fmtNum(off.final.cumTax), fmtNum(on.final.cumTax - off.final.cumTax)],
      ['총수익률', pct(on.final.totalReturnPct), pct(off.final.totalReturnPct), signedPctPoint(on.final.totalReturnPct - off.final.totalReturnPct)]
    ];
    cmpHtml = table(['항목', '재투자 ON(원)', '재투자 OFF(원)', '차이(ON−OFF)'], cmpRows)
      + '<p class="lead" style="margin:10px 0 0">' + years + '년 후 재투자 ON이 OFF보다 총자산 기준 ' + fmtWonBoth(diff) + ' (총수익률 ' + signedPctPoint(on.final.totalReturnPct - off.final.totalReturnPct) + ') 더 많습니다.</p>';
  }
  html += sec('상세 요약·비교', detailsK('cc-sum', '상세 요약과 재투자 ON/OFF 비교 펼치기', sumHtml + cmpHtml, prevOpen['cc-sum']));

  var detailMode = mode === 'both' ? ccDetailMode : mode;
  var res = detailMode === 'on' ? on : off;
  var yrRows = [];
  for (var i = 0; i < res.rows.length; i++){
    var r = res.rows[i];
    yrRows.push([
      r.year + '년차', fmtNum(r.principal), fmtNum(r.asset), fmtNum(r.annualDistGross),
      fmtNum(r.monthlyDistGross), fmtNum(r.monthlyDistNet), fmtNum(r.cumDistNet), pct(r.totalReturnPct)
    ]);
  }
  var segHtml = '';
  if (mode === 'both'){
    segHtml = '<div class="seg" role="group" aria-label="연도별 상세 재투자 모드">'
      + '<button type="button" class="segbtn' + (detailMode === 'on' ? ' active' : '') + '" data-cc-mode="on">재투자 ON 상세</button>'
      + '<button type="button" class="segbtn' + (detailMode === 'off' ? ' active' : '') + '" data-cc-mode="off">재투자 OFF 상세</button>'
      + '</div>';
  }
  html += sec('연도별 상세 · ' + (detailMode === 'on' ? '재투자 ON' : '재투자 OFF'),
    detailsK('cc-year', '연도별 상세 표 펼치기 (' + years + '년)', segHtml + table(['연차', '누적 원금(원)', '평가자산(원)', '연 분배금 세전(원)', '월 분배금 세전(원)', '월 분배금 세후(원)', '누적 분배금 세후(원)', '총수익률'], yrRows), prevOpen['cc-year']));

  var r26 = (App.rates && App.rates[2026]) || {};
  html += '<p class="note"><b>계산 가정:</b> ' + esc((r26.covered_call && r26.covered_call.note) || '분배율은 매월 말 평가자산에 연율 1/12 적용, 월 추가 납입은 월말 납입, 가격 성장률은 분배락 반영 후 NAV 성장률. 세금은 분배금(배당소득)에만 부과하며 양도소득세·해외주식 과세·수수료는 미반영.') + ' 기준일 ' + esc(r26.basis_date || '2026-12-21') + ' · ' + esc(r26.last_updated || '2026-12-21') + '.</p>';

  out.innerHTML = html;
  var btns = out.querySelectorAll('[data-cc-mode]');
  for (var b = 0; b < btns.length; b++){
    btns[b].addEventListener('click', function(){
      ccDetailMode = this.getAttribute('data-cc-mode');
      renderCC();
    });
  }
}

function resetCC(){
  $('cc-initial').value = '1,000만원'; $('cc-monthly').value = '0';
  $('cc-growth').value = '0'; $('cc-yield').value = '8';
  $('cc-years').value = '10'; $('cc-tax').value = '15.4'; $('cc-reinvest').value = 'both';
}

function init(){
  var chips = document.querySelectorAll('[data-cc-preset]');
  for (var a = 0; a < chips.length; a++){
    chips[a].addEventListener('click', function(){
      var p = this.getAttribute('data-cc-preset');
      if (p === 'kr'){ resetCC(); $('cc-initial').value = '1억'; $('cc-growth').value = '2'; $('cc-yield').value = '15'; $('cc-tax').value = '1.25'; }
      else if (p === 'global'){ resetCC(); $('cc-initial').value = '1억'; $('cc-growth').value = '3'; $('cc-yield').value = '12'; $('cc-tax').value = '15.4'; }
      else resetCC();
      renderCC();
    });
  }
}

App.register('coveredcall', { render: renderCC, init: init });
window.BlogCalc.calcCoveredCall = calcCoveredCall;

})();

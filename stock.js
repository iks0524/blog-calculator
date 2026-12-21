/* 4. 주식 적정주가(PER·PBR·ROE)·목표가·배당 복리 계산기 */
(function(){
'use strict';
var App = window.App;
var $ = App.$, esc = App.esc;
var fmtNum = App.fmt.num, fmtWon = App.fmt.won, fmtEok = App.fmt.eok, fmtKorWon = App.fmt.korWon, fmtWonBoth = App.fmt.wonBoth;
var pct = App.fmt.pct, signedPct = App.fmt.signedPct, signedPctPoint = App.fmt.signedPctPoint, shares = App.fmt.shares, trimNum = App.fmt.trimNum;
var readMoney = App.parse.readMoney, readNum = App.parse.readNum, readOptMoney = App.parse.readOptMoney, readOptNum = App.parse.readOptNum;
var table = App.ui.table, kpis = App.ui.kpis, sec = App.ui.sec, sumList = App.ui.sumList, showError = App.ui.showError, clearError = App.ui.clearError, sourcesList = App.ui.sourcesList;
var heroResult = App.heroResult, detailsK = App.detailsK, captureOpen = App.captureOpen;

function simulateDividends(price, dps, dividendGrowth, priceGrowth, years, taxRate, sharesHeld, reinvest){
  var sh = sharesHeld, cash = 0, cumGross = 0, cumNet = 0;
  var initialValue = sh * price;
  var rows = [{
    year: 0, price: price, dps: dps,
    currentYieldPct: price ? dps / price * 100 : 0, yocPct: price ? dps / price * 100 : 0,
    dividendGross: 0, dividendNet: 0, cumDividendGross: 0, cumDividendNet: 0,
    shares: sh, value: initialValue, totalAssets: initialValue, totalReturnPct: 0
  }];
  for (var year = 1; year <= years; year++){
    var priceT = price * Math.pow(1 + priceGrowth, year);
    var dpsT = dps * Math.pow(1 + dividendGrowth, year);
    var gross = sh * dpsT;
    var net = gross * (1 - taxRate);
    cumGross += gross; cumNet += net;
    if (reinvest && priceT > 0) sh += net / priceT;
    else cash += net;
    var value = sh * priceT;
    var totalAssets = value + (reinvest ? 0 : cash);
    rows.push({
      year: year, price: priceT, dps: dpsT,
      currentYieldPct: priceT ? dpsT / priceT * 100 : 0, yocPct: price ? dpsT / price * 100 : 0,
      dividendGross: gross, dividendNet: net, cumDividendGross: cumGross, cumDividendNet: cumNet,
      shares: sh, value: value, totalAssets: totalAssets,
      totalReturnPct: initialValue > 0 ? (totalAssets - initialValue) / initialValue * 100 : 0
    });
  }
  var final = rows[rows.length - 1];
  var cagr = 0;
  if (initialValue > 0 && years > 0 && final.totalAssets > 0){
    cagr = (Math.pow(final.totalAssets / initialValue, 1 / years) - 1) * 100;
  }
  var f = {};
  for (var k in final) if (Object.prototype.hasOwnProperty.call(final, k)) f[k] = final[k];
  f.cash = cash; f.initialValue = initialValue; f.cagrPct = cagr;
  return { rows: rows, final: f };
}

function calcStockValuation(o){
  var notes = [];
  var eps = o.eps, bps = o.bps, roe = o.roe;
  if (eps === null && o.netIncome !== null && o.sharesOutstanding) { eps = o.netIncome / o.sharesOutstanding; notes.push('EPS = 예상 순이익 ÷ 발행주식수로 산출'); }
  if (eps === null && bps !== null && roe !== null) { eps = bps * roe; notes.push('EPS = BPS × ROE로 산출'); }
  if (bps === null && eps !== null && roe !== null && roe > 0) { bps = eps / roe; notes.push('BPS = EPS ÷ ROE로 추정'); }
  if (roe === null && eps !== null && bps !== null && bps > 0) { roe = eps / bps; notes.push('ROE = EPS ÷ BPS로 산출'); }

  var per = (eps !== null && eps > 0) ? o.price / eps : null;
  var pbr = (bps !== null && bps > 0) ? o.price / bps : null;
  var marketCap = o.sharesOutstanding ? o.price * o.sharesOutstanding : null;

  var epsForward = null, forwardPer = null;
  if (eps !== null && o.epsGrowth !== null){
    epsForward = eps * (1 + o.epsGrowth);
    if (epsForward > 0) forwardPer = o.price / epsForward;
  }

  var dps = o.dps;
  if (dps === null && o.payoutRatio !== null && eps !== null && eps > 0){
    dps = eps * o.payoutRatio; notes.push('DPS = EPS × 배당성향으로 산출');
  }
  var payoutDerived = (dps !== null && eps !== null && eps > 0) ? dps / eps : null;
  var dividendYield = (dps !== null && o.price > 0) ? dps / o.price : null;

  var margin = o.margin;
  var methods = [];
  if (o.targetPer !== null && eps !== null && eps > 0){
    var base = eps * o.targetPer;
    methods.push({ name: 'PER 방식 (현재 EPS)', basis: 'EPS ' + fmtWon(eps) + ' × 목표 PER ' + trimNum(o.targetPer) + '배', fair: base, low: base * (1 - margin), high: base * (1 + margin) });
    if (epsForward !== null && epsForward > 0){
      var fb = epsForward * o.targetPer;
      methods.push({ name: 'PER 방식 (예상 EPS)', basis: '예상 EPS ' + fmtWon(epsForward) + ' × 목표 PER ' + trimNum(o.targetPer) + '배', fair: fb, low: fb * (1 - margin), high: fb * (1 + margin) });
    }
  }
  if (o.targetPbr !== null && bps !== null && bps > 0){
    var pb = bps * o.targetPbr;
    methods.push({ name: 'PBR 방식', basis: 'BPS ' + fmtWon(bps) + ' × 목표 PBR ' + trimNum(o.targetPbr) + '배', fair: pb, low: pb * (1 - margin), high: pb * (1 + margin) });
  }
  if (o.requiredReturn !== null && roe !== null && bps !== null && bps > 0 && o.requiredReturn > 0){
    var impliedPbr = roe / o.requiredReturn;
    var rrBase = bps * impliedPbr;
    methods.push({
      name: 'ROE-적정PBR 방식',
      basis: '적정 PBR ' + impliedPbr.toFixed(2) + '배 (ROE ' + (roe * 100).toFixed(2) + '% ÷ 요구수익률 ' + (o.requiredReturn * 100).toFixed(2) + '%) × BPS',
      fair: rrBase, low: rrBase * (1 - margin), high: rrBase * (1 + margin)
    });
  }

  var composite = null;
  if (methods.length){
    var low = Infinity, high = -Infinity, sum = 0;
    for (var i = 0; i < methods.length; i++){
      if (methods[i].low < low) low = methods[i].low;
      if (methods[i].high > high) high = methods[i].high;
      sum += methods[i].fair;
    }
    var fairAvg = sum / methods.length;
    var position = '적정 범위 내';
    if (o.price < low) position = '저평가 구간';
    else if (o.price > high) position = '고평가 구간';
    composite = {
      low: low, high: high, fairAvg: fairAvg, position: position,
      upsideToAvgPct: o.price ? (fairAvg / o.price - 1) * 100 : 0,
      upsideToLowPct: o.price ? (low / o.price - 1) * 100 : 0,
      upsideToHighPct: o.price ? (high / o.price - 1) * 100 : 0
    };
  }

  return {
    notes: notes, eps: eps, bps: bps, roe: roe, per: per, pbr: pbr, marketCap: marketCap,
    epsForward: epsForward, forwardPer: forwardPer, dps: dps, dividendYield: dividendYield,
    payoutDerived: payoutDerived, methods: methods, composite: composite
  };
}

var stDetailMode = 'on';

function renderStock(){
  var errId = 's-error', outId = 's-result';
  var out = $(outId);
  var prevOpen = captureOpen(out);
  var price = readMoney('s-price', NaN);
  if (!isFinite(price) || price <= 0) return showError(errId, outId, '현재 주가를 0보다 큰 숫자로 입력하세요. (예: 50000)');
  var epsIn = readOptMoney('s-eps');
  var bpsIn = readOptMoney('s-bps');
  var roePctIn = readOptNum('s-roe');
  var netIncome = readOptMoney('s-net-income');
  var sharesOut = readOptMoney('s-shares-out');
  var epsGrowthPctIn = readOptNum('s-eps-growth');
  var targetPer = readOptNum('s-target-per');
  var targetPbr = readOptNum('s-target-pbr');
  var reqPctIn = readOptNum('s-req');
  var marginPct = readNum('s-margin', 20);
  var dpsIn = readOptMoney('s-dps');
  var payoutPct = readOptNum('s-payout');
  var divGrowthPct = readNum('s-div-growth', 0);
  var priceGrowthPct = readNum('s-price-growth', 0);
  var years = parseInt($('s-years').value, 10);
  var sharesHeld = readMoney('s-shares', 1);
  var taxPct = readNum('s-tax', 15.4);
  var mode = $('s-reinvest').value;

  var optChecks = [epsIn, bpsIn, roePctIn, netIncome, sharesOut, epsGrowthPctIn, targetPer, targetPbr, reqPctIn, dpsIn, payoutPct, sharesHeld];
  for (var i = 0; i < optChecks.length; i++){
    if (optChecks[i] !== null && !isFinite(optChecks[i])) return showError(errId, outId, '입력값 중 숫자가 아닌 값이 있습니다. 금액과 비율을 다시 확인해 주세요.');
  }
  if (!isFinite(marginPct) || marginPct < 0) return showError(errId, outId, '적정주가 여유율은 0 이상의 숫자로 입력하세요.');
  if (!isFinite(divGrowthPct) || !isFinite(priceGrowthPct)) return showError(errId, outId, '배당·주가 성장률을 숫자로 입력하세요.');
  if (!isFinite(years) || years < 1 || years > 60) return showError(errId, outId, '기간은 1~60년 사이 정수로 입력하세요.');
  if (!isFinite(taxPct) || taxPct < 0 || taxPct > 100) return showError(errId, outId, '배당소득세율은 0~100% 범위로 입력하세요.');
  if (sharesHeld !== null && sharesHeld <= 0) return showError(errId, outId, '보유 주식 수는 0보다 커야 합니다.');
  clearError(errId);

  var val = calcStockValuation({
    price: price,
    eps: epsIn, bps: bpsIn, roe: (roePctIn === null ? null : roePctIn / 100),
    netIncome: netIncome, sharesOutstanding: sharesOut,
    epsGrowth: (epsGrowthPctIn === null ? null : epsGrowthPctIn / 100),
    targetPer: targetPer, targetPbr: targetPbr,
    requiredReturn: (reqPctIn === null ? null : reqPctIn / 100),
    margin: marginPct / 100,
    dps: dpsIn, payoutRatio: (payoutPct === null ? null : payoutPct / 100)
  });

  var html = '';
  if (val.composite){
    var comp0 = val.composite;
    var tone0 = comp0.position === '저평가 구간' ? 'ok' : (comp0.position === '고평가 구간' ? 'bad' : 'warn');
    html += heroResult(tone0, '종합 적정주가 범위 · 현재 주가 ' + fmtWonBoth(price),
      fmtWon(comp0.fairAvg) + ' (' + fmtKorWon(comp0.fairAvg) + ' 기준 평균)',
      '적정 범위 <b>' + fmtWonBoth(comp0.low) + ' ~ ' + fmtWonBoth(comp0.high) + '</b> · 현재 주가 <b>' + esc(comp0.position) + '</b> · 기준 평균 대비 ' + signedPct(comp0.upsideToAvgPct, 1));
  } else {
    html += heroResult('warn', '적정주가 계산 · 현재 주가 ' + fmtWon(price), '입력값 확인',
      '목표 PER, 목표 PBR, 요구수익률 중 하나 이상을 입력하면 적정주가 범위를 계산합니다.');
  }

  var kpiItems = [];
  kpiItems.push({ label: '현재 주가', value: fmtWon(price), sub: fmtWonBoth(price) });
  if (val.per !== null) kpiItems.push({ label: 'PER', value: fmtNum(val.per, 2) + '배', sub: '주가 ÷ EPS' + (val.eps !== null ? ' (' + fmtWon(val.eps) + ')' : '') });
  if (val.pbr !== null) kpiItems.push({ label: 'PBR', value: fmtNum(val.pbr, 2) + '배', sub: '주가 ÷ BPS' + (val.bps !== null ? ' (' + fmtWon(val.bps) + ')' : '') });
  if (val.roe !== null) kpiItems.push({ label: 'ROE', value: pct(val.roe * 100), sub: 'EPS ÷ BPS' });
  if (kpiItems.length < 2) kpiItems.push({ label: '시가총액', value: val.marketCap !== null ? fmtEok(val.marketCap) : '–', sub: val.marketCap !== null ? fmtWon(val.marketCap) : '발행주식수 입력 시 계산' });
  html += sec('핵심 지표', kpis(kpiItems.slice(0, 4)));

  var mRows = [['현재 주가', fmtWon(price), fmtWonBoth(price)]];
  if (val.eps !== null) mRows.push(['EPS(주당순이익)', fmtWon(val.eps), '']);
  if (val.bps !== null) mRows.push(['BPS(주당자산)', fmtWon(val.bps), '']);
  if (val.roe !== null) mRows.push(['ROE', pct(val.roe * 100), 'EPS ÷ BPS']);
  if (val.per !== null) mRows.push(['PER', fmtNum(val.per, 2) + '배', '주가 ÷ EPS']);
  if (val.pbr !== null) mRows.push(['PBR', fmtNum(val.pbr, 2) + '배', '주가 ÷ BPS']);
  if (val.marketCap !== null) mRows.push(['시가총액', fmtWon(val.marketCap), fmtWonBoth(val.marketCap)]);
  if (val.epsForward !== null) mRows.push(['예상 EPS', fmtWon(val.epsForward), 'EPS 성장률 ' + fmtNum(epsGrowthPctIn, 1) + '% 적용']);
  if (val.forwardPer !== null) mRows.push(['선행 PER', fmtNum(val.forwardPer, 2) + '배', '주가 ÷ 예상 EPS']);
  if (val.dps !== null) mRows.push(['DPS(주당배당금)', fmtWon(val.dps), '']);
  if (val.dividendYield !== null) mRows.push(['배당수익률', pct(val.dividendYield * 100), 'DPS ÷ 현재 주가']);
  if (val.payoutDerived !== null) mRows.push(['배당성향', fmtNum(val.payoutDerived * 100, 1) + '%', 'DPS ÷ EPS']);

  var detailTop = detailsK('s-base', '기본 지표·적정주가 산출 내역 보기', table(['항목', '값', '산식·비고'], mRows)
    + (val.notes.length ? '<p class="lead" style="margin-top:10px">· ' + esc(val.notes.join(' / ')) + '</p>' : ''));
  html += sec('기본 지표', detailTop);

  if (val.methods.length){
    var vRows = [];
    for (var v = 0; v < val.methods.length; v++){
      var mt = val.methods[v];
      vRows.push([
        mt.name, mt.basis, fmtNum(mt.fair), fmtNum(mt.low) + ' ~ ' + fmtNum(mt.high),
        signedPct((mt.fair / price - 1) * 100, 1)
      ]);
    }
    var comp = val.composite;
    var tone = comp.position === '저평가 구간' ? 'ok' : (comp.position === '고평가 구간' ? 'bad' : 'warn');
    var vHtml = table(['방식', '근거', '적정가 기준(원)', '적정 범위(원)', '현재가 대비'], vRows)
      + '<div class="verdict ' + tone + '" style="margin-top:12px">현재 주가 ' + fmtWonBoth(price) + ' → ' + esc(comp.position) + '</div>'
      + '<div style="margin-top:12px">' + sumList([
        '종합 적정주가 범위 <b>' + fmtWonBoth(comp.low) + ' ~ ' + fmtWonBoth(comp.high) + '</b> (기준 평균 ' + fmtWonBoth(comp.fairAvg) + ')',
        '기준 평균 대비 ' + signedPct(comp.upsideToAvgPct, 1) + ' · 범위 하단까지 ' + signedPct(comp.upsideToLowPct, 1) + ' · 범위 상단까지 ' + signedPct(comp.upsideToHighPct, 1),
        '적정주가 범위는 각 방식 기준값 ±' + fmtNum(marginPct, 0) + '%'
      ]) + '</div>';
    html += sec('적정주가 범위', detailsK('s-val', '방식별 적정주가·범위 표 펼치기', vHtml, prevOpen['s-val']));
  } else {
    html += sec('적정주가 범위', '<p class="lead" style="margin:0">목표 PER, 목표 PBR, 요구수익률 중 하나 이상을 입력하면 적정주가 범위를 계산합니다.</p>');
  }

  if (val.dps !== null){
    var dArgs = [price, val.dps, divGrowthPct / 100, priceGrowthPct / 100, years, taxPct / 100, sharesHeld];
    var on = simulateDividends.apply(null, dArgs.concat([true]));
    var off = simulateDividends.apply(null, dArgs.concat([false]));
    var dHtml = kpis([
      { label: '최종 총자산 · 재투자 ON', value: fmtEok(on.final.totalAssets), sub: fmtWonBoth(on.final.totalAssets) + ' · CAGR ' + pct(on.final.cagrPct), tone: 'ok' },
      { label: '최종 총자산 · 재투자 OFF', value: fmtEok(off.final.totalAssets), sub: fmtWonBoth(off.final.totalAssets) + ' · CAGR ' + pct(off.final.cagrPct) },
      { label: '연간 세후 배당금 (최종 · ON)', value: fmtWon(on.final.dividendNet), sub: '세전 ' + fmtWon(on.final.dividendGross) },
      { label: '누적 세후 배당금 (ON)', value: fmtEok(on.final.cumDividendNet), sub: 'YOC ' + pct(on.final.yocPct) }
    ]);
    if (mode === 'both'){
      dHtml += '<h4>재투자 ON vs OFF 비교 (최종)</h4>' + table(['항목', '재투자 ON', '재투자 OFF', '차이(ON−OFF)'], [
        ['최종 주식 수', fmtNum(on.final.shares, 2) + '주', fmtNum(off.final.shares, 2) + '주', fmtNum(on.final.shares - off.final.shares, 2) + '주'],
        ['평가자산', fmtNum(on.final.value), fmtNum(off.final.value), fmtNum(on.final.value - off.final.value)],
        ['누적 현금배당', '0', fmtNum(off.final.cash), fmtNum(-off.final.cash)],
        ['최종 총자산', fmtNum(on.final.totalAssets), fmtNum(off.final.totalAssets), fmtNum(on.final.totalAssets - off.final.totalAssets)],
        ['총수익률', pct(on.final.totalReturnPct), pct(off.final.totalReturnPct), signedPctPoint(on.final.totalReturnPct - off.final.totalReturnPct)],
        ['연평균(CAGR)', pct(on.final.cagrPct), pct(off.final.cagrPct), signedPctPoint(on.final.cagrPct - off.final.cagrPct)]
      ]);
    }
    var dMode = mode === 'both' ? stDetailMode : mode;
    var sim = dMode === 'on' ? on : off;
    var yRows = [];
    for (var y = 0; y < sim.rows.length; y++){
      var r = sim.rows[y];
      yRows.push([
        r.year + '년차', fmtNum(r.price), fmtNum(r.dps), pct(r.currentYieldPct), pct(r.yocPct),
        fmtNum(r.dividendNet), shares(r.shares), fmtNum(r.value), fmtNum(r.totalAssets), pct(r.totalReturnPct)
      ]);
    }
    var segHtml = '';
    if (mode === 'both'){
      segHtml = '<div class="seg" role="group" aria-label="연도별 상세 재투자 모드">'
        + '<button type="button" class="segbtn' + (dMode === 'on' ? ' active' : '') + '" data-s-detail="on">재투자 ON 상세</button>'
        + '<button type="button" class="segbtn' + (dMode === 'off' ? ' active' : '') + '" data-s-detail="off">재투자 OFF 상세</button>'
        + '</div>';
    }
    var fs = sim.final;
    dHtml += detailsK('s-year', '연도별 상세·최종 요약 펼치기 (' + years + '년)',
      '<h4>연도별 상세 · ' + (dMode === 'on' ? '재투자 ON' : '재투자 OFF') + '</h4>' + segHtml
      + table(['연차', '주가(원)', '주당배당금(원)', '시가배당률', 'YOC(원가)', '세후 배당금(원)', '보유주식수', '평가자산(원)', '총자산(원)', '총수익률'], yRows)
      + '<h4>최종 요약 · ' + (dMode === 'on' ? '재투자 ON' : '재투자 OFF') + '</h4>'
      + sumList([
        '최종 주가 ' + fmtWon(fs.price) + ' / 주당배당금 ' + fmtWon(fs.dps) + ' (시가배당률 ' + pct(fs.currentYieldPct) + ', 원가배당률 YOC ' + pct(fs.yocPct) + ')',
        '연간 세전 배당금 ' + fmtWon(fs.dividendGross) + ' / 세후 ' + fmtWon(fs.dividendNet) + ' / 누적 세후 배당금 ' + fmtWon(fs.cumDividendNet),
        '보유주식수 ' + fmtNum(fs.shares, 2) + '주 · 평가자산 ' + fmtWonBoth(fs.value) + (dMode === 'on' ? '' : ' · 누적 현금배당 ' + fmtWon(fs.cash)),
        '최종 총자산 ' + fmtWonBoth(fs.totalAssets) + ' · 총수익률 ' + pct(fs.totalReturnPct) + ' · 연평균(CAGR) ' + pct(fs.cagrPct)
      ]), prevOpen['s-year']);
    html += sec('배당 성장·재투자 시뮬레이션 (DPS ' + fmtWon(val.dps) + ' · 배당성장 ' + fmtNum(divGrowthPct, 1) + '% · 주가성장 ' + fmtNum(priceGrowthPct, 1) + '% · ' + years + '년 · 세율 ' + fmtNum(taxPct, 1) + '%)', dHtml);
  } else {
    html += sec('배당 성장·재투자 시뮬레이션', '<p class="lead" style="margin:0">DPS(주당 연간 배당금) 또는 배당성향을 입력하면 배당 복리 시뮬레이션을 계산합니다.</p>');
  }

  var R = App.yearRates(2026);
  html += '<p class="note"><b>계산 가정:</b> ' + esc((R.stock && R.stock.note) || '') + ' 기준일 ' + esc(R.basis_date) + ' · 최종 수정일 ' + esc(R.last_updated) + '.</p>';

  out.innerHTML = html;
  var btns = out.querySelectorAll('[data-s-detail]');
  for (var b = 0; b < btns.length; b++){
    btns[b].addEventListener('click', function(){
      stDetailMode = this.getAttribute('data-s-detail');
      renderStock();
    });
  }
}

function resetStock(){
  $('s-price').value = '50000'; $('s-eps').value = '4000'; $('s-bps').value = '30000'; $('s-roe').value = '';
  $('s-net-income').value = ''; $('s-shares-out').value = ''; $('s-eps-growth').value = '';
  $('s-target-per').value = '12'; $('s-target-pbr').value = '1.5'; $('s-req').value = '8'; $('s-margin').value = '20';
  $('s-dps').value = '1200'; $('s-payout').value = ''; $('s-div-growth').value = '5'; $('s-price-growth').value = '3';
  $('s-years').value = '10'; $('s-shares').value = '100'; $('s-tax').value = '15.4'; $('s-reinvest').value = 'both';
}
function init(){
  var sChips = document.querySelectorAll('[data-s-preset]');
  for (var f = 0; f < sChips.length; f++){
    sChips[f].addEventListener('click', function(){ resetStock(); App.runRender('stock'); });
  }
}

App.register('stock', { render: renderStock, init: init });
window.BlogCalc.calcStockValuation = calcStockValuation;
window.BlogCalc.simulateDividends = simulateDividends;

})();

/* 2. 건강보험 피부양자 자격 · 지역가입자 건보료 · 부부 건보료 · 금융소득 역산 계산기 */
(function(){
'use strict';
var App = window.App;
var $ = App.$, esc = App.esc;
var fmtNum = App.fmt.num, fmtWon = App.fmt.won, fmtEok = App.fmt.eok, fmtWonBoth = App.fmt.wonBoth, fmtKorWon = App.fmt.korWon;
var readMoney = App.parse.readMoney, readAnnual = App.parse.readAnnual, readNum = App.parse.readNum, readOptMoney = App.parse.readOptMoney;
var table = App.ui.table, kpis = App.ui.kpis, sec = App.ui.sec, sumList = App.ui.sumList, checklist = App.ui.checklist;
var showError = App.ui.showError, clearError = App.ui.clearError, sourcesList = App.ui.sourcesList;
var heroResult = App.heroResult, badge = App.badge, details = App.details, detailsK = App.detailsK, captureOpen = App.captureOpen;
var floor10 = App.floor10;

var REL_LABEL = { spouse: '배우자', parent: '직계존속(부모)', child: '직계비속(자녀)', sibling: '형제자매' };

/* 개인·부부·역산 계산기가 같은 방식으로 calcHealth 입력을 구성하도록 통합 */
function healthInputs(o, overrides){
  var inp = {
    year: o.year || App.getYear(),
    relation: o.relation || 'parent',
    includeUnder10m: !!o.includeUnder10m,
    financial: +o.financial || 0,
    publicPension: +o.publicPension || 0,
    earned: +o.earned || 0,
    business: +o.business || 0,
    other: +o.other || 0,
    property: +o.property || 0,
    registered: !!o.registered,
    rental: !!o.rental,
    disabled: !!o.disabled,
    veteran: !!o.veteran
  };
  if (overrides){
    for (var k in overrides){
      if (Object.prototype.hasOwnProperty.call(overrides, k)) inp[k] = overrides[k];
    }
  }
  return inp;
}

function propertyPoints(netProperty, H){
  if (netProperty <= 0) return { grade: 0, points: 0 };
  var man = netProperty / 10000;
  var grades = H.property_grades;
  for (var i = 0; i < grades.length; i++){
    if (man <= grades[i][0]) return { grade: i + 1, points: grades[i][1] };
  }
  return { grade: grades.length + 1, points: H.property_last_points };
}

/* 지역가입자 건강보험료·장기요양보험료 (세대 합산 소득·재산 기준) */
function calcRegionalPremium(assessedAnnual, property, H){
  var prop = Number(property) || 0;
  var assessed = Number(assessedAnnual) || 0;
  var incomeMonthly = assessed / 12;
  var rate = H.health_rate_pct / 100;
  var incomePremium, incomePremiumNote;
  if (incomeMonthly <= H.income_floor_monthly){
    incomePremium = H.min_premium;
    incomePremiumNote = '소득월액 ' + fmtNum(H.income_floor_monthly) + '원 이하 → 소득분 하한 ' + fmtNum(H.min_premium) + '원';
  } else {
    incomePremium = incomeMonthly * rate;
    incomePremiumNote = '소득월액 × ' + H.health_rate_pct + '%';
  }
  var netProperty = Math.max(0, prop - H.property_deduction);
  var pp = propertyPoints(netProperty, H);
  var propertyPremium = pp.points * H.point_value;
  var healthRaw = incomePremium + propertyPremium;
  var healthCapped = Math.min(Math.max(healthRaw, H.min_premium), H.max_premium);
  var healthPremium = floor10(healthCapped);
  // 장기요양보험료 = 건강보험료 × 장기요양보험료율 ÷ 건강보험료율 (연도별 JSON의 공식 보험료율 사용) → 10원 미만 절사
  var ltcRateOverHealth = H.ltc_rate_pct / H.health_rate_pct;
  var ltcPremium = floor10(healthPremium * ltcRateOverHealth);
  var totalMonth = healthPremium + ltcPremium;
  return {
    assessedIncomeAnnual: assessed,
    incomeMonthly: incomeMonthly,
    incomePremium: incomePremium,
    incomePremiumNote: incomePremiumNote,
    propertyTaxBase: prop,
    propertyDeduction: H.property_deduction,
    netProperty: netProperty,
    propertyGrade: pp.grade,
    propertyPoints: pp.points,
    propertyPremium: propertyPremium,
    healthRaw: healthRaw,
    healthPremium: healthPremium,
    ltcRatioPct: H.ltc_ratio_pct,
    ltcEffectiveRatioPct: ltcRateOverHealth * 100,
    ltcRatePct: H.ltc_rate_pct,
    healthRatePct: H.health_rate_pct,
    ltcPremium: ltcPremium,
    totalMonth: totalMonth,
    totalYear: totalMonth * 12,
    minPremium: H.min_premium,
    maxPremium: H.max_premium,
    roundingUnit: H.rounding_unit || 10
  };
}

/* =====================================================================
   피부양자 자격 + 금융소득 한도 + 지역가입자 건보료
   ===================================================================== */
function calcHealth(o, ratesInput){
  var year = o.year || App.getYear();
  var R = ratesInput || App.yearRates(year);
  var H = R.health, D = R.dependent;
  var financial = Number(o.financial) || 0;
  var publicPension = Number(o.publicPension) || 0;
  var earned = Number(o.earned) || 0;
  var business = Number(o.business) || 0;
  var other = Number(o.other) || 0;
  var property = Number(o.property) || 0;
  var relation = o.relation || 'spouse';
  var conservative = !!o.includeUnder10m;
  var registered = !!o.registered, rental = !!o.rental;
  var disabled = !!o.disabled, veteran = !!o.veteran;

  // 금융소득 합산 여부 (시행규칙 제44조① 단서 / 보수적 합산 옵션)
  var finIncluded, finReason;
  if (conservative){
    finIncluded = true;
    finReason = '보수적 합산 선택: 1,000만원 이하 금융소득도 합산';
  } else if (financial > D.financial_threshold){
    finIncluded = true;
    finReason = '금융소득 ' + fmtWon(financial) + ' > 1,000만원 → 전액 합산';
  } else {
    finIncluded = false;
    finReason = '금융소득 ' + fmtWon(financial) + ' ≤ 1,000만원 → 합산 제외';
  }
  var financialCounted = finIncluded ? financial : 0;
  var otherTotal = publicPension + earned + business + other;
  var incomeTotal = otherTotal + financialCounted;

  var checks = [];

  // (1) 소득요건
  var incomeOk = incomeTotal <= D.income_limit;
  checks.push({
    name: '소득요건 (연 ' + fmtNum(D.income_limit) + '원 이하)',
    pass: incomeOk,
    detail: '합산 소득 ' + fmtWonBoth(incomeTotal) + (incomeOk
      ? ' ≤ 기준 ' + fmtWonBoth(D.income_limit)
      : ' > 기준 ' + fmtWon(D.income_limit) + ' (' + fmtWon(incomeTotal - D.income_limit) + ' 초과)')
      + ' · 금융소득: ' + finReason
  });

  // (2) 사업소득 요건 (장애인·국가유공자·보훈보상대상자 예외 반영)
  var businessOk, businessDetail, businessException = false;
  if (rental){
    businessOk = false;
    businessDetail = '주택임대소득 있음 → 사업소득 요건 미충족 (사업자등록 여부와 관계없이 제외; 공단 실무상 장애인·보훈대상자도 예외 없음)';
  } else if (business <= 0){
    businessOk = true;
    businessDetail = '사업소득 없음' + (registered ? ' (사업자등록자로서 사업소득 없음)' : '');
  } else if (disabled || veteran){
    businessException = true;
    var who = (disabled && veteran) ? '등록 장애인·국가유공자(보훈보상대상자) 상이자' : (disabled ? '등록 장애인' : '국가유공자·보훈보상대상자 상이자');
    if (business <= D.business_exception_limit){
      businessOk = true;
      businessDetail = who + ' + 사업소득 ' + fmtWon(business) + ' ≤ 500만원 → 충족 (사업자등록 여부 무관, 시행규칙 별표 1의2 제1호 나목 2)~4))';
    } else {
      businessOk = false;
      businessDetail = who + ' + 사업소득 ' + fmtWon(business) + ' > 500만원 → 미충족';
    }
  } else if (registered){
    businessOk = false;
    businessDetail = '사업자등록자 + 사업소득 있음(' + fmtWon(business) + ') → 요건 미충족 (연 500만원 예외는 등록 장애인·국가유공자 등만 적용)';
  } else if (business <= D.business_exception_limit){
    businessOk = true;
    businessDetail = '사업자 미등록 + 사업소득 ' + fmtWon(business) + ' ≤ 500만원 → 충족 (주택임대소득 없음)';
  } else {
    businessOk = false;
    businessDetail = '사업자 미등록 + 사업소득 ' + fmtWon(business) + ' > 500만원 → 미충족';
  }
  checks.push({ name: '사업소득 요건', pass: businessOk, detail: businessDetail });

  // (3) 재산요건
  var propertyOk, propertyDetail, incomeThreshold;
  var highPropertyZone = false;
  if (relation === 'sibling'){
    propertyOk = property <= D.sibling_property_limit;
    propertyDetail = '형제자매 재산세 과세표준 ' + fmtWonBoth(property) + (propertyOk ? ' ≤ 1.8억원' : ' > 1.8억원 → 재산요건 미충족');
    incomeThreshold = D.income_limit;
  } else if (property <= D.property_limit){
    propertyOk = true;
    incomeThreshold = D.income_limit;
    propertyDetail = '재산세 과세표준 ' + fmtWonBoth(property) + ' ≤ 5.4억원';
  } else if (property <= D.property_limit_high){
    highPropertyZone = true;
    incomeThreshold = D.income_limit_high_property;
    propertyOk = incomeTotal <= D.income_limit_high_property;
    propertyDetail = '재산세 과세표준 ' + fmtWonBoth(property) + ' (5.4억 초과~9억 이하) → 합산 소득 1,000만원 이하 필요 (현재 ' + fmtWon(incomeTotal) + ') → ' + (propertyOk ? '충족' : '미충족');
  } else {
    propertyOk = false;
    incomeThreshold = D.income_limit_high_property;
    propertyDetail = '재산세 과세표준 ' + fmtWonBoth(property) + ' > 9억원 → 재산요건 미충족';
  }
  checks.push({ name: '재산요건', pass: propertyOk, detail: propertyDetail });

  var eligible = incomeOk && businessOk && propertyOk;

  // ---------- 금융소득 허용 한도: 총 허용 / 현재 / 추가 가능 / 초과 ----------
  // 금융소득을 조정해도 자격을 회복할 수 없는 경우(사업소득 탈락, 재산 9억 초과·형제자매 1.8억 초과,
  // 다른 소득만으로 소득기준 초과)는 허용 한도를 '산정 불가'로 처리합니다.
  var limitAvailable = true, unavailableReason = null, unavailableCode = null, unavailableShort = null;
  var totalLimit = null, additional = null, excess = null, limitNote = '';
  if (!businessOk){
    limitAvailable = false;
    unavailableCode = 'business';
    unavailableShort = '사업소득 요건 미충족';
    unavailableReason = '사업소득 요건을 충족하지 못해 금융소득 허용 한도를 산정할 수 없습니다(자격 회복 불가). (' + businessDetail + ')';
  } else if ((relation === 'sibling' && property > D.sibling_property_limit) || (relation !== 'sibling' && property > D.property_limit_high)){
    limitAvailable = false;
    unavailableCode = 'property';
    unavailableShort = relation === 'sibling' ? '형제자매 재산요건 미충족' : '재산 9억원 초과';
    unavailableReason = '재산요건을 충족하지 못해 금융소득 허용 한도를 산정할 수 없습니다(자격 회복 불가). (' + propertyDetail + ')';
  } else if (otherTotal > incomeThreshold){
    limitAvailable = false;
    unavailableCode = 'other_income';
    unavailableShort = highPropertyZone ? '다른 소득만으로 고재산 구간 소득기준 초과' : '다른 소득만으로 소득기준 초과';
    unavailableReason = '다른 소득(' + fmtWon(otherTotal) + ')만으로 이미 ' + (highPropertyZone ? '고재산 구간(5.4억 초과~9억 이하) 소득기준' : '소득기준') + '(' + fmtWon(incomeThreshold) + ')을 ' + fmtWon(otherTotal - incomeThreshold) + ' 초과해 금융소득을 조정해도 자격을 회복할 수 없습니다. 금융소득 허용 한도를 산정할 수 없습니다.';
  } else {
    var T = incomeThreshold;
    var O = otherTotal;
    if (conservative){
      totalLimit = Math.max(0, T - O);
      additional = Math.max(0, totalLimit - financial);
      excess = Math.max(0, financial - totalLimit);
      limitNote = '보수적 합산 선택: 금융소득 1,000만원 이하도 전액 합산해 허용 한도를 계산했습니다. (별표 1의2 제1호 가목 기준 ' + fmtWon(T) + ' − 다른 소득 ' + fmtWon(O) + ' = ' + fmtWon(totalLimit) + ')';
    } else {
      var room = T - O;
      totalLimit = room >= D.financial_threshold ? room : D.financial_threshold;
      additional = Math.max(0, totalLimit - financial);
      excess = Math.max(0, financial - totalLimit);
      if (room < D.financial_threshold){
        limitNote = '금융소득 1,000만원 이하 미합산 규정(시행규칙 제44조① 단서): 다른 소득 여유(' + fmtWon(room) + ')이 1,000만원보다 작아도 금융소득 1,000만원까지는 합산 제외되어 유지됩니다. 1,000만원을 1원이라도 넘으면 전액 합산되어 탈락합니다.';
      } else {
        limitNote = '금융소득 1,000만원 초과 시 전액 합산하는 규정(시행규칙 제44조① 단서)을 반영했습니다. 총 허용 한도 = 기준 ' + fmtWon(T) + ' − 다른 소득 ' + fmtWon(O) + ' = ' + fmtWon(totalLimit) + '.';
      }
    }
  }

  // ---------- 지역가입자 예상 건보료 ----------
  var ev = H.income_eval;
  var assessedAnnual = publicPension * ev.public_pension + earned * ev.earned + business * ev.business + other * ev.other + financialCounted * ev.financial;
  var premium = calcRegionalPremium(assessedAnnual, property, H);
  premium.year = year;

  // ---------- 상태(색상) 판정 ----------
  var warnReasons = [];
  var status = 'ok';
  if (!eligible){
    status = 'bad';
  } else {
    if (limitAvailable){
      if (additional === 0) warnReasons.push('추가 가능 금융소득이 0원(한도 소진)');
      else if (totalLimit > 0 && additional <= totalLimit * 0.1) warnReasons.push('추가 가능 금융소득이 총 허용 한도의 10% 이하');
    }
    if (incomeTotal >= D.income_limit * 0.95) warnReasons.push('합산 소득이 기준의 95% 이상');
    if (highPropertyZone) warnReasons.push('고재산 구간(5.4억 초과~9억 이하): 합산 소득 1,000만원 이하 조건 적용');
    if (businessException) warnReasons.push('장애인·국가유공자 등 사업소득 500만원 예외 기준 적용');
    if (warnReasons.length) status = 'warn';
  }

  // ---------- 상태 구분: 정상 / 탈락(금융소득 조정 회복 가능) / 자격 회복 불가 ----------
  var recoveryStatus, recoveryLabel;
  if (eligible){
    recoveryStatus = 'ok';
    recoveryLabel = status === 'warn' ? '정상(주의)' : '정상';
  } else if (limitAvailable){
    recoveryStatus = 'recoverable';
    recoveryLabel = '탈락(금융소득 조정 회복 가능)';
  } else {
    recoveryStatus = 'unrecoverable';
    recoveryLabel = '자격 회복 불가';
  }

  var verdict, verdictShort;
  if (eligible){
    verdict = status === 'warn' ? '피부양자 요건 충족(유지 가능) · 주의: 한도 근접/특례 적용' : '피부양자 요건 충족(유지 가능)';
    verdictShort = status === 'warn' ? '⚠ 유지 가능 · 주의' : '✓ 유지 가능';
  } else {
    verdict = '피부양자 요건 미충족(지역가입자 전환 예상)';
    verdictShort = '✕ 탈락 · 지역가입자 전환 예상';
  }

  // 체크 항목 톤: 통과했지만 예외/고재산 구간이면 주황
  var checksOut = checks.map(function(c, idx){
    var tone = c.pass ? 'ok' : 'bad';
    if (c.pass && idx === 1 && businessException) tone = 'warn';
    return { name: c.name, pass: c.pass, tone: tone, detail: c.detail };
  });

  return {
    year: year,
    relation: relation,
    inputs: {
      financial: financial, publicPension: publicPension, earned: earned, business: business, other: other,
      property: property, registered: registered, rental: rental, includeUnder10m: conservative,
      disabled: disabled, veteran: veteran
    },
    financialIncluded: finIncluded,
    financialReason: finReason,
    financialCounted: financialCounted,
    otherIncomeTotal: otherTotal,
    incomeTotal: incomeTotal,
    incomeThreshold: incomeThreshold,
    incomeOk: incomeOk,
    businessOk: businessOk,
    businessException: businessException,
    businessDetail: businessDetail,
    propertyOk: propertyOk,
    propertyDetail: propertyDetail,
    highPropertyZone: highPropertyZone,
    checks: checksOut,
    eligible: eligible,
    status: status,
    warnReasons: warnReasons,
    verdict: verdict,
    verdictShort: verdictShort,
    recoveryStatus: recoveryStatus,
    recoveryLabel: recoveryLabel,
    financialLimit: {
      available: limitAvailable,
      unavailableCode: unavailableCode,
      unavailableShort: unavailableShort,
      unavailableReason: unavailableReason,
      totalLimit: totalLimit,
      current: financial,
      additional: additional,
      excess: excess,
      otherIncome: otherTotal,
      threshold: incomeThreshold,
      conservative: conservative,
      note: limitNote
    },
    premium: premium,
    rates: { health_rate_pct: H.health_rate_pct, ltc_rate_pct: H.ltc_rate_pct, ltc_ratio_pct: H.ltc_ratio_pct, point_value: H.point_value, min_premium: H.min_premium, max_premium: H.max_premium, year: year }
  };
}

/* =====================================================================
   부부 피부양자 판정 + 동일 세대 지역가입자 보험료
   ===================================================================== */
function calcHealthCouple(o, ratesInput){
  var year = o.year || App.getYear();
  var R = ratesInput || App.yearRates(year);
  var H = R.health;
  var conservative = !!o.includeConservative;
  var pA = healthInputs({
    year: year, relation: 'parent', includeUnder10m: conservative,
    financial: o.a.financial, publicPension: o.a.publicPension, earned: o.a.earned,
    business: o.a.business, other: o.a.other, property: o.a.property,
    registered: o.a.registered, rental: o.a.rental, disabled: o.a.disabled, veteran: o.a.veteran
  });
  var pB = healthInputs({
    year: year, relation: 'parent', includeUnder10m: conservative,
    financial: o.b.financial, publicPension: o.b.publicPension, earned: o.b.earned,
    business: o.b.business, other: o.b.other, property: o.b.property,
    registered: o.b.registered, rental: o.b.rental, disabled: o.b.disabled, veteran: o.b.veteran
  });
  var A = calcHealth(pA, R);
  var B = calcHealth(pB, R);

  // 별표 1의2 제1호 라목: 기혼자인 피부양자 후보는 부부 모두 소득요건(가~다목)을 충족해야 함
  var aIncomeReq = A.incomeOk && A.businessOk;
  var bIncomeReq = B.incomeOk && B.businessOk;
  var sharedIncomeOk = aIncomeReq && bIncomeReq;
  var aEligible = sharedIncomeOk && A.propertyOk;
  var bEligible = sharedIncomeOk && B.propertyOk;

  var sharedIncomeReason;
  if (sharedIncomeOk){
    sharedIncomeReason = '부부 모두 소득요건(소득 2,000만원 이하·사업소득 요건) 충족';
  } else {
    var parts = [];
    if (!aIncomeReq) parts.push('본인 ' + (!A.incomeOk ? '소득 2,000만원 초과' : '사업소득 요건 미충족'));
    if (!bIncomeReq) parts.push('배우자 ' + (!B.incomeOk ? '소득 2,000만원 초과' : '사업소득 요건 미충족'));
    sharedIncomeReason = parts.join(', ') + ' → 시행규칙 별표 1의2 제1호 라목에 따라 부부 동반 탈락';
  }
  var aReason, bReason;
  if (aEligible) aReason = '유지 가능';
  else if (!sharedIncomeOk) aReason = '배우자 포함 부부 소득요건 미충족으로 동반 탈락';
  else aReason = '본인 재산요건 미충족(재산요건은 개인별 판정)';
  if (!aEligible && !sharedIncomeOk) aReason = '부부 소득요건 미충족으로 동반 탈락';
  if (bEligible) bReason = '유지 가능';
  else if (!sharedIncomeOk) bReason = '부부 소득요건 미충족으로 동반 탈락';
  else bReason = '배우자 재산요건 미충족(재산요건은 개인별 판정)';

  // 같은 세대 지역가입자 보험료: 세대의 소득·재산을 합산해 1건으로 부과
  var assessedBoth = A.premium.assessedIncomeAnnual + B.premium.assessedIncomeAnnual;
  var propertyBoth = pA.property + pB.property;
  var householdPremium = calcRegionalPremium(assessedBoth, propertyBoth, H);
  householdPremium.year = year;

  var bothDrop = !aEligible && !bEligible;
  var anyDrop = !aEligible || !bEligible;
  var actualPremium;
  var premiumBasis;
  if (bothDrop){
    actualPremium = householdPremium;
    premiumBasis = '부부 모두 지역가입자로 전환 → 같은 세대 소득·재산 합산 1건 부과';
  } else if (!aEligible){
    actualPremium = A.premium;
    premiumBasis = '본인만 지역가입자로 전환(재산요건 미충족) → 본인 소득·재산 기준';
  } else if (!bEligible){
    actualPremium = B.premium;
    premiumBasis = '배우자만 지역가입자로 전환(재산요건 미충족) → 배우자 소득·재산 기준';
  } else {
    actualPremium = householdPremium;
    premiumBasis = '부부 모두 피부양자 유지 → 전환 시 참고용(부부 합산 세대 기준)';
  }

  var status = 'ok';
  var deal = '부부 모두 유지';
  if (bothDrop){ status = 'bad'; deal = '부부 동반 탈락 · 모두 지역가입자 전환'; }
  else if (!sharedIncomeOk){ status = 'bad'; deal = '부부 동반 탈락 · 모두 지역가입자 전환'; }
  else if (anyDrop){ status = 'bad'; deal = (!aEligible ? '본인만 탈락' : '배우자만 탈락') + ' · 1명 지역가입자 전환'; }
  else {
    if (A.status === 'warn' || B.status === 'warn'){ status = 'warn'; deal = '부부 모두 유지 · 주의(한도 근접/특례)'; }
    else { status = 'ok'; deal = '부부 모두 유지'; }
  }

  return {
    year: year,
    conservative: conservative,
    a: A, b: B,
    sharedIncomeOk: sharedIncomeOk,
    sharedIncomeReason: sharedIncomeReason,
    aIncomeReq: aIncomeReq, bIncomeReq: bIncomeReq,
    aEligible: aEligible, bEligible: bEligible,
    aReason: aReason, bReason: bReason,
    bothDrop: bothDrop, anyDrop: anyDrop,
    actualPremium: actualPremium,
    householdPremium: householdPremium,
    premiumBasis: premiumBasis,
    status: status,
    deal: deal
  };
}

/* =====================================================================
   금융소득 역산 계산기
   ===================================================================== */
function calcFinancialReverse(o, ratesInput){
  var year = o.year || App.getYear();
  var R = ratesInput || App.yearRates(year);
  var H = R.health;
  var baseInputs = healthInputs({
    year: year, relation: o.relation || 'parent', includeUnder10m: !!o.includeUnder10m,
    financial: o.financial, publicPension: o.publicPension, earned: o.earned,
    business: o.business, other: o.other, property: o.property,
    registered: o.registered, rental: o.rental, disabled: o.disabled, veteran: o.veteran
  });
  var base = calcHealth(baseInputs, R);

  var y = (Number(o.etfYield) || 0) / 100;
  var r = (Number(o.taxableRatio) || 0) / 100;
  var taxRate = (Number(o.dividendTax) || 0) / 100;
  var fl = base.financialLimit;
  var taxableZero = r === 0;
  var out = {
    year: year,
    base: base,
    rates: R,
    etfYieldPct: Number(o.etfYield) || 0,
    taxableRatioPct: Number(o.taxableRatio) || 0,
    dividendTaxPct: Number(o.dividendTax) || 0,
    limitAvailable: fl.available,
    unavailableCode: fl.unavailableCode,
    unavailableReason: fl.unavailableReason,
    totalLimit: fl.totalLimit,
    current: fl.current,
    additional: fl.additional,
    excess: fl.excess,
    conservative: !!o.includeUnder10m,
    note: fl.note,
    taxableZero: taxableZero,
    unlimitedTaxFree: taxableZero && y > 0,
    recoveryStatus: base.recoveryStatus,
    recoveryLabel: base.recoveryLabel,
    totalInvestmentCapacity: null,
    additionalInvestmentCapacity: null,
    currentInvestmentEquivalent: null,
    maxAnnualDistribution: null,
    maxMonthlyDistribution: null,
    currentMonthlyDistribution: null,
    additionalMonthlyDistribution: null,
    scenarios: null
  };
  if (!fl.available) return out;

  // 과세 대상 분배금 비율 0%이면 0으로 나누는 계산을 하지 않고 '제한 없음' 상태로 둡니다.
  var capacityDivisor = y * r;
  if (capacityDivisor > 0){
    out.totalInvestmentCapacity = fl.totalLimit / capacityDivisor;
    out.additionalInvestmentCapacity = fl.additional / capacityDivisor;
    out.currentInvestmentEquivalent = fl.current / capacityDivisor;
  }
  if (r > 0){
    out.maxAnnualDistribution = fl.totalLimit / r;
    out.maxMonthlyDistribution = out.maxAnnualDistribution / 12;
    out.additionalMonthlyDistribution = fl.additional / r / 12;
  }
  // 기존 금융소득(예금이자·일반 배당 등)의 월 환산은 신규 ETF 과세비율 r과 무관하게 연간 ÷ 12
  out.currentMonthlyDistribution = fl.current / 12;

  // 한도 내 최대 시나리오는 실제 피부양자 자격을 재판정(무조건 true로 두지 않음)
  var maxBase = calcHealth(healthInputs(baseInputs, { financial: fl.totalLimit }), R);
  if (base.eligible){
    out.recoveryStatus = 'ok';
    out.recoveryLabel = base.status === 'warn' ? '정상(주의)' : '정상';
  } else if (maxBase.eligible){
    out.recoveryStatus = 'recoverable';
    out.recoveryLabel = '탈락(금융소득 조정 회복 가능)';
  } else {
    out.recoveryStatus = 'unrecoverable';
    out.recoveryLabel = '자격 회복 불가';
  }

  /* 기존 금융소득과 신규 ETF 분배금을 분리한 월 현금흐름 시나리오
     - existingAnnual: 기존 금융소득(이미 금융소득으로 잡히는 금액) 연간
     - etfGrossAnnual: 신규 ETF의 세전 연간 분배금
     배당소득세 = (기존 금융소득 + 신규 ETF 분배금 × 과세 대상 비율 r) × 세율 */
  function scenario(existingAnnual, etfGrossAnnual, healthRes){
    var monthlyExisting = existingAnnual / 12;
    var monthlyEtfGross = etfGrossAnnual / 12;
    var monthlyGross = monthlyExisting + monthlyEtfGross;
    var monthlyTaxable = monthlyExisting + etfGrossAnnual * r / 12;
    var monthlyTax = monthlyTaxable * taxRate;
    var eligible = !!healthRes.eligible;
    var monthlyHealth = eligible ? 0 : healthRes.premium.totalMonth;
    var monthlyNet = monthlyGross - monthlyTax - monthlyHealth;
    return {
      financialIncome: existingAnnual + etfGrossAnnual * r,
      eligible: eligible,
      recoveryStatus: healthRes.recoveryStatus,
      recoveryLabel: healthRes.recoveryLabel,
      monthlyExisting: monthlyExisting,
      monthlyEtfGross: monthlyEtfGross,
      monthlyGross: monthlyGross,
      monthlyTaxable: monthlyTaxable,
      monthlyTax: monthlyTax,
      monthlyHealth: monthlyHealth,
      monthlyNet: monthlyNet,
      annualGross: monthlyGross * 12,
      annualTax: monthlyTax * 12,
      annualHealth: monthlyHealth * 12,
      annualNet: monthlyNet * 12,
      healthPremium: eligible ? null : healthRes.premium
    };
  }

  var maxScenario = null;
  if (r > 0){
    maxScenario = scenario(0, fl.totalLimit / r, maxBase);
    maxScenario.status = maxBase.status;
  }
  var curScenario = scenario(fl.current, 0, base);
  curScenario.excess = fl.excess;
  curScenario.status = base.status;
  curScenario.eligible = base.eligible;

  var projected = null;
  if (o.additionalInvest !== null && o.additionalInvest !== undefined && isFinite(o.additionalInvest) && o.additionalInvest > 0){
    var etfGrossAnnual = o.additionalInvest * y;
    var projectedFinancial = fl.current + etfGrossAnnual * r;
    var projBase = calcHealth(healthInputs(baseInputs, { financial: projectedFinancial }), R);
    projected = scenario(fl.current, etfGrossAnnual, projBase);
    projected.additionalInvest = o.additionalInvest;
    projected.excess = projBase.financialLimit.available ? projBase.financialLimit.excess : null;
    projected.status = projBase.status;
  }

  out.scenarios = { max: maxScenario, current: curScenario, projected: projected };
  return out;
}

/* =====================================================================
   렌더: 피부양자·건보료
   ===================================================================== */
function readHealthInputs(prefix){
  // prefix: 'h' | 'hc' | 'hs' | 'rv'
  var ids = [prefix + '-fin', prefix + '-public', prefix + '-earned', prefix + '-business', prefix + '-other'];
  var vals = [];
  for (var i = 0; i < ids.length; i++){
    var v = readAnnual(ids[i], 0);
    if (!isFinite(v)) return { error: '소득 금액을 숫자로 입력하세요. (예: 1200만원, 50만, 0)' };
    if (v < 0) return { error: '소득 금액은 0 이상이어야 합니다.' };
    vals.push(v);
  }
  var prop = readMoney(prefix + '-property', 0);
  if (!isFinite(prop)) return { error: '재산세 과세표준을 숫자로 입력하세요. (예: 4억, 0)' };
  if (prop < 0) return { error: '재산세 과세표준은 0 이상이어야 합니다.' };
  return {
    financial: vals[0], publicPension: vals[1], earned: vals[2], business: vals[3], other: vals[4],
    property: prop,
    registered: $(prefix + '-registered').checked,
    rental: $(prefix + '-rental').checked,
    disabled: $(prefix + '-disabled').checked,
    veteran: $(prefix + '-veteran').checked
  };
}

function premiumTable(p){
  var yr = App.yearRates(p.year || App.getYear());
  var pointValue = (yr && yr.health && yr.health.point_value) || 211.5;
  var rows = [
    ['① 연간 평가소득', fmtNum(p.assessedIncomeAnnual) + '원', '연금·근로 50% + 사업·기타·금융 100%'],
    ['② 소득월액 (① ÷ 12)', fmtNum(p.incomeMonthly) + '원', ''],
    ['③ 소득분 보험료', fmtNum(p.incomePremium) + '원', p.incomePremiumNote],
    ['④ 재산 과세표준', fmtNum(p.propertyTaxBase) + '원', '− ' + fmtNum(p.propertyDeduction) + '원 공제 = ' + fmtNum(p.netProperty) + '원'],
    ['⑤ 재산등급·점수', p.propertyGrade + '등급 / ' + p.propertyPoints + '점', '시행령 별표 4 · 점수 × ' + pointValue + '원'],
    ['⑥ 재산분 보험료', fmtNum(p.propertyPremium) + '원', '⑤ × ' + pointValue + '원'],
    ['⑦ 건강보험료 (③+⑥)', fmtNum(p.healthPremium) + '원', '합계 ' + fmtNum(p.healthRaw, 1) + '원 → 10원 미만 절사 · 하한 ' + fmtNum(p.minPremium) + '원 / 상한 ' + fmtNum(p.maxPremium) + '원'],
    ['⑧ 장기요양보험료', fmtNum(p.ltcPremium) + '원', '⑦ × 장기요양보험료율 ' + p.ltcRatePct + '% ÷ 건강보험료율 ' + p.healthRatePct + '% (약 ' + fmtNum(p.ltcEffectiveRatioPct, 4) + '%) → 10원 미만 절사'],
    ['⑨ 월 합계 (⑦+⑧)', fmtNum(p.totalMonth) + '원', fmtKorWon(p.totalMonth)],
    ['⑩ 연간 합계 (⑨×12)', fmtNum(p.totalYear) + '원', fmtWonBoth(p.totalYear)]
  ];
  return table(['구분', '금액', '산식·비고'], rows);
}

function premiumKPIs(p, eligible){
  return kpis([
    { label: '월 건강보험료', value: fmtWon(p.healthPremium), sub: '소득분 ' + fmtNum(p.incomePremium) + ' + 재산분 ' + fmtNum(p.propertyPremium) },
    { label: '월 장기요양보험료', value: fmtWon(p.ltcPremium), sub: '건강보험료 × ' + p.ltcRatePct + '% ÷ ' + p.healthRatePct + '% (10원 미만 절사)' },
    { label: '월 합계 (건강+장기요양)', value: fmtWon(p.totalMonth), sub: fmtKorWon(p.totalMonth), tone: eligible ? '' : 'bad' },
    { label: '연간 부담 (월 × 12)', value: fmtEok(p.totalYear), sub: fmtWonBoth(p.totalYear) }
  ]);
}

function renderHealth(){
  var errId = 'h-error', outId = 'h-result';
  var out = $(outId);
  var prevOpen = captureOpen(out);
  var inp = readHealthInputs('h');
  if (inp.error) return showError(errId, outId, inp.error);
  clearError(errId);

  var year = App.getYear();
  var R = App.yearRates(year);
  inp.relation = $('h-relation').value;
  inp.includeUnder10m = $('h-include-fun').checked;
  inp.year = year;
  var res = calcHealth(inp, R);
  var fl = res.financialLimit;
  var p = res.premium;

  var html = '';
  var subHtml = '관계: <b>' + esc(REL_LABEL[res.relation]) + '</b> · 합산 소득 <b>' + fmtWonBoth(res.incomeTotal) + '</b> / 기준 ' + fmtWonBoth(res.incomeThreshold)
    + ' · 금융소득 ' + fmtWon(res.inputs.financial) + ': ' + esc(res.financialReason)
    + '<br>상태: <b>' + esc(res.recoveryLabel) + '</b>';
  if (res.warnReasons.length) subHtml += '<br><b>주의:</b> ' + esc(res.warnReasons.join(' / '));
  html += heroResult(res.status, '피부양자 자격 판정 · ' + year + '년 기준', res.verdictShort, subHtml);

  // 금융소득 한도
  function limitKpi(label, v, extra, tone){
    return { label: label, value: fmtWon(v), sub: fmtKorWon(v) + (extra || ''), tone: tone || '' };
  }
  html += sec('금융소득 한도 (총 허용 / 현재 / 추가 가능 / 초과)',
    fl.available
      ? kpis([
          limitKpi('총 허용 한도', fl.totalLimit, '', 'ok'),
          limitKpi('현재 금융소득', fl.current, res.financialIncluded ? ' · 합산됨' : ' · 합산 제외'),
          limitKpi('추가 가능 금액', fl.additional, '', fl.additional > 0 ? 'ok' : 'warn'),
          limitKpi('초과 금액', fl.excess, '', fl.excess > 0 ? 'bad' : '')
        ])
        + '<p class="lead" style="margin-top:12px">' + esc(fl.note) + (fl.conservative ? ' ' + badge('보수적 합산 적용', 'warn') : '') + '</p>'
        + (res.recoveryStatus === 'recoverable'
            ? '<p class="lead" style="margin-top:8px">' + badge('탈락 · 금융소득 조정 회복 가능', 'warn') + ' 초과 금액 <b>' + fmtWonBoth(fl.excess) + '</b>을 줄여 금융소득을 총 허용 한도(' + fmtWonBoth(fl.totalLimit) + ') 이하로 맞추면 자격을 회복할 수 있습니다.</p>'
            : '')
      : '<div class="alertbox"><b>금융소득 허용 한도 산정 불가 · ' + esc(res.recoveryLabel) + '</b><br>' + esc(fl.unavailableReason) + '</div>'
        + '<p class="lead" style="margin-top:10px">금융소득을 조정해도 피부양자 자격을 회복할 수 없습니다. 아래 지역가입자 예상 건보료는 참고용으로 계속 산출했습니다.</p>');

  // 요건 체크
  html += sec('피부양자 요건 체크', checklist(res.checks)
    + '<p class="lead" style="margin-top:10px">' + (res.eligible
      ? '위 요건을 모두 충족해 피부양자 자격을 유지할 수 있습니다. 유지 시 건보료는 0원(직장가입자 보험료에 포함)입니다.'
      : '하나라도 미충족하면 지역가입자로 전환되어 아래 보험료가 매달 부과될 수 있습니다.') + '</p>');

  // 지역가입자 건보료
  html += sec('지역가입자 전환 시 예상 건강보험료 · 장기요양보험료', premiumKPIs(p, res.eligible)
    + detailsK('h-calc', '산출 내역·계산 과정 보기', premiumTable(p)
      + '<p class="lead" style="margin-top:10px">' + (res.eligible
        ? '피부양자 자격을 유지하면 월 건보료는 0원입니다. 위 금액은 자격을 잃었을 때를 가정한 참고용 추정치입니다.'
        : '피부양자에서 탈락하면 위 금액이 매달 본인 부담으로 부과될 수 있습니다.') + '</p>'
      + sumList([
          '소득월액 = (공적연금 + 근로) × 50% + (사업 + 기타 + 합산 금융소득) × 100%를 연간으로 합산한 뒤 ÷ 12',
          '소득월액 ' + fmtNum(R.health.income_floor_monthly) + '원 이하이면 소득분은 하한 ' + fmtNum(R.health.min_premium) + '원, 그 외에는 소득월액 × ' + R.health.health_rate_pct + '%',
          '재산분 = (재산세 과세표준 − 1억원)의 등급별 점수 × ' + R.health.point_value + '원 · 자동차 보험료는 2024년 2월분부터 폐지되어 미포함',
          '건강보험료 합계에서 10원 미만 절사 후 월 하한 ' + fmtNum(R.health.min_premium) + '원·상한 ' + fmtNum(R.health.max_premium) + '원 적용',
          '장기요양보험료 = 건강보험료 × 장기요양보험료율 ' + R.health.ltc_rate_pct + '% ÷ 건강보험료율 ' + R.health.health_rate_pct + '% (약 ' + fmtNum(R.health.ltc_rate_pct / R.health.health_rate_pct * 100, 4) + '%) → 10원 미만 절사'
        ]), prevOpen['h-calc']));

  // 출처·기준 details
  html += sec('기준·출처', detailsK('h-src', '연도별 기준 상태와 공식 출처 보기',
    '<p class="lead"><b>' + year + '년 기준</b> · 기준일 ' + esc(R.basis_date) + ' · 최종 수정일 ' + esc(R.last_updated) + '</p>'
    + (year === 2027 ? App.statusPills(R, 'health') + App.statusPills(R, 'dependent') : '')
    + '<p class="lead" style="margin-top:10px">' + esc(R.status_note || '') + '</p>'
    + '<h4>피부양자 기준</h4><p class="lead">' + esc(R.dependent.source_note || '') + '</p>'
    + '<p class="lead">' + esc(R.dependent.business_exception_note || '') + '</p>'
    + '<h4>건강보험료 기준</h4><p class="lead">' + esc(R.health.ltc_ratio_note || '') + ' ' + esc(R.health.income_eval_note || '') + ' ' + esc(R.health.automobile_note || '') + '</p>'
    + '<h4>공식 출처</h4>' + sourcesList(R.sources), prevOpen['h-src']));

  out.innerHTML = html;
}

/* =====================================================================
   렌더: 부부 건보료
   ===================================================================== */
function renderCouple(){
  var errId = 'c-error', outId = 'c-result';
  var out = $(outId);
  var prevOpen = captureOpen(out);
  var a = readHealthInputs('hc');
  if (a.error) return showError(errId, outId, '[본인] ' + a.error);
  var b = readHealthInputs('hs');
  if (b.error) return showError(errId, outId, '[배우자] ' + b.error);
  clearError(errId);
  var year = App.getYear();
  var R = App.yearRates(year);
  var res = calcHealthCouple({ year: year, a: a, b: b, includeConservative: $('hc-conservative').checked }, R);

  var html = '';
  html += heroResult(res.status, '부부 피부양자 판정 · ' + year + '년 기준 (부부 모두 같은 직장가입자의 피부양자 후보)', res.deal,
    '본인: <b>' + esc(res.aReason) + '</b> · 배우자: <b>' + esc(res.bReason) + '</b><br>' + esc(res.sharedIncomeReason));

  html += sec('배우자 소득요건 미충족에 따른 동반 탈락',
    '<div class="alertbox' + (res.sharedIncomeOk ? ' info' : '') + '">' + esc(res.sharedIncomeReason) + '</div>'
    + '<p class="lead" style="margin-top:10px">국민건강보험법 시행규칙 별표 1의2 제1호 라목: 피부양자가 되려는 사람이 기혼자인 경우 <b>부부 모두</b> 소득요건(합산 소득 2,000만원 이하, 사업소득 없음 등)을 충족해야 합니다. 소득은 부부 합산이 아니라 각자 2,000만원 이하인지 따로 보되, 한 명이라도 넘으면 두 사람 모두 탈락합니다. 재산요건은 개인별로 판정합니다.</p>'
    + '<div class="couple-grid">'
    + '<div class="couple-card"><h4>본인 ' + badge(res.aEligible ? '유지' : '탈락', res.aEligible ? 'ok' : 'bad') + '</h4>'
    + checklist(res.a.checks.map(function(c){ return { name: c.name, tone: c.tone, detail: c.detail }; }))
    + '<p class="lead" style="margin-top:10px">' + esc(res.aReason) + '</p></div>'
    + '<div class="couple-card"><h4>배우자 ' + badge(res.bEligible ? '유지' : '탈락', res.bEligible ? 'ok' : 'bad') + '</h4>'
    + checklist(res.b.checks.map(function(c){ return { name: c.name, tone: c.tone, detail: c.detail }; }))
    + '<p class="lead" style="margin-top:10px">' + esc(res.bReason) + '</p></div>'
    + '</div>');

  var ap = res.actualPremium;
  html += sec('동일 세대 지역가입자 전환 시 예상 건강보험료 · 장기요양보험료',
    '<p class="lead">' + esc(res.premiumBasis) + '</p>'
    + premiumKPIs(ap, res.anyDrop ? false : true)
    + '<p class="lead" style="margin-top:10px">' + (res.anyDrop
      ? '피부양자에서 탈락한 사람이 지역가입자가 되면 위 금액이 매달 본인 부담으로 부과될 수 있습니다.'
      : '부부 모두 피부양자를 유지하면 월 건보료는 0원입니다. 위 금액은 전환 시 참고용(부부 합산 세대 기준)입니다.') + '</p>'
    + detailsK('c-calc', '산출 내역·계산 과정 보기',
        (res.bothDrop
          ? '<p class="lead">부부 모두 지역가입자로 전환 → 같은 세대의 소득과 재산을 합산해 1건으로 부과합니다.</p>' + premiumTable(res.householdPremium)
          : (res.anyDrop ? premiumTable(ap) : premiumTable(res.householdPremium)))
        + '<h4>부부 합산 세대 기준 (참고)</h4>'
        + table(['항목', '본인', '배우자', '합계'], [
            ['평가소득(연간)', fmtNum(res.a.premium.assessedIncomeAnnual) + '원', fmtNum(res.b.premium.assessedIncomeAnnual) + '원', fmtNum(res.householdPremium.assessedIncomeAnnual) + '원'],
            ['재산세 과세표준', fmtNum(res.a.premium.propertyTaxBase) + '원', fmtNum(res.b.premium.propertyTaxBase) + '원', fmtNum(res.householdPremium.propertyTaxBase) + '원'],
            ['금융소득 합산', res.a.financialIncluded ? '합산' : '제외', res.b.financialIncluded ? '합산' : '제외', (res.a.financialIncluded || res.b.financialIncluded) ? '각자 규정 적용 후 합산' : '제외']
          ])
        + '<h4>금융소득 허용 한도 (개인별)</h4>'
        + table(['구분', '총 허용 한도', '현재 금융소득', '추가 가능', '초과'], [
            ['본인', res.a.financialLimit.available ? fmtNum(res.a.financialLimit.totalLimit) + '원' : '산정 불가(' + res.a.financialLimit.unavailableShort + ')', fmtNum(res.a.financialLimit.current) + '원', res.a.financialLimit.available ? fmtNum(res.a.financialLimit.additional) + '원' : '–', res.a.financialLimit.available ? fmtNum(res.a.financialLimit.excess) + '원' : '–'],
            ['배우자', res.b.financialLimit.available ? fmtNum(res.b.financialLimit.totalLimit) + '원' : '산정 불가(' + res.b.financialLimit.unavailableShort + ')', fmtNum(res.b.financialLimit.current) + '원', res.b.financialLimit.available ? fmtNum(res.b.financialLimit.additional) + '원' : '–', res.b.financialLimit.available ? fmtNum(res.b.financialLimit.excess) + '원' : '–']
          ])
        + '<p class="lead" style="margin-top:10px">※ 부부 모두 지역가입자로 전환되면 한 사람의 소득·재산으로 각각 계산하지 않고, 같은 세대의 소득·재산을 합산한 1건의 지역보험료로 부과합니다. 재산요건만 미충족해 1명만 전환된 경우에는 그 사람의 소득·재산 기준으로 표시했습니다(세대 구성·재산 귀속에 따라 달라질 수 있음).</p>',
        prevOpen['c-calc'])
    + detailsK('c-src', '기준·공식 출처 보기',
        '<p class="lead">' + esc(R.dependent.source_note || '') + '</p><p class="lead">' + esc(R.dependent.business_exception_note || '') + '</p>'
        + '<p class="lead">' + esc(R.health.ltc_ratio_note || '') + '</p>' + (year === 2027 ? App.statusPills(R, 'health') + App.statusPills(R, 'dependent') : '')
        + sourcesList(R.sources), prevOpen['c-src']));

  out.innerHTML = html;
}

/* =====================================================================
   렌더: 금융소득 역산
   ===================================================================== */
function renderReverse(){
  var errId = 'rv-error', outId = 'rv-result';
  var out = $(outId);
  var prevOpen = captureOpen(out);
  var inp = readHealthInputs('rv');
  if (inp.error) return showError(errId, outId, inp.error);
  var yieldPct = readNum('rv-yield', 12);
  var taxablePct = readNum('rv-taxable', 100);
  var taxPct = readNum('rv-tax', 15.4);
  var addInvest = readOptMoney('rv-add');
  if (!isFinite(yieldPct) || yieldPct < 0) return showError(errId, outId, 'ETF 예상 분배율은 0 이상의 숫자로 입력하세요. (예: 12)');
  if (!isFinite(taxablePct) || taxablePct < 0 || taxablePct > 100) return showError(errId, outId, '과세 대상 분배금 비율은 0~100% 범위로 입력하세요. (0% = 과세 대상 분배금 없음, 예: 100)');
  if (!isFinite(taxPct) || taxPct < 0 || taxPct > 100) return showError(errId, outId, '분배금 세율은 0~100% 범위로 입력하세요. (예: 15.4)');
  if (addInvest !== null && (!isFinite(addInvest) || addInvest < 0)) return showError(errId, outId, '추가 투자 예정 금액은 0 이상의 숫자로 입력하세요. (예: 2000만원)');
  clearError(errId);

  var year = App.getYear();
  var R = App.yearRates(year);
  inp.relation = $('rv-relation').value;
  inp.includeUnder10m = $('rv-include-fun').checked;
  inp.etfYield = yieldPct; inp.taxableRatio = taxablePct; inp.dividendTax = taxPct;
  inp.additionalInvest = addInvest;
  inp.year = year;
  var res = calcFinancialReverse(inp, R);
  var base = res.base;

  var html = '';
  if (!res.limitAvailable){
    html += heroResult('bad', '금융소득 역산 불가 · ' + year + '년 기준', '자격 회복 불가 · 한도 산정 불가', esc(res.unavailableReason));
    html += sec('금융소득 허용 한도 산정 불가 (자격 회복 불가)',
      '<div class="alertbox">' + esc(res.unavailableReason) + '</div>'
      + '<p class="lead" style="margin-top:10px">금융소득을 줄이거나 조정해도 피부양자 자격을 회복할 수 없어, 유지 가능 금융소득·추가 투자 가능 금액을 계산하지 않습니다.</p>');
    html += sec('피부양자 요건 체크', checklist(base.checks));
    html += sec('지역가입자 전환 시 예상 건강보험료 · 장기요양보험료 (참고)', premiumKPIs(base.premium, base.eligible)
      + '<p class="lead" style="margin-top:10px">현재 입력 기준으로 자격을 잃었을 때를 가정한 참고용 추정치입니다.</p>');
    out.innerHTML = html;
    return;
  }

  var fl = base.financialLimit;
  html += heroResult(base.eligible ? base.status : 'bad',
    (base.eligible ? '피부양자 유지 가능 금융소득 · ' : '탈락 · 금융소득 조정으로 자격 회복 가능 · ') + year + '년 기준',
    fmtWonBoth(res.totalLimit),
    '상태: <b>' + esc(res.recoveryLabel) + '</b> · 현재 금융소득 <b>' + fmtWonBoth(res.current) + '</b> · 추가 가능 금융소득 <b>' + fmtWonBoth(res.additional) + '</b>'
    + (res.excess > 0 ? ' · 초과 <b>' + fmtWonBoth(res.excess) + '</b>' : '')
    + ' · ' + (base.eligible ? '현재 금융소득 기준 자격 유지 가능'
      : (res.recoveryStatus === 'recoverable' ? '현재 금융소득 기준 자격 미충족(초과 금액을 줄이면 회복 가능)' : '현재 금융소득 기준 자격 미충족')));

  html += sec('금융소득 한도 요약', kpis([
    { label: '피부양자 유지 가능 금융소득 (총 허용)', value: fmtWon(res.totalLimit), sub: fmtKorWon(res.totalLimit), tone: 'ok' },
    { label: '현재 금융소득', value: fmtWon(res.current), sub: fmtKorWon(res.current) + (base.financialIncluded ? ' · 합산됨' : ' · 합산 제외') },
    { label: '추가 가능 금융소득', value: fmtWon(res.additional), sub: fmtKorWon(res.additional), tone: res.additional > 0 ? 'ok' : 'warn' },
    { label: '초과 금액', value: fmtWon(res.excess), sub: fmtKorWon(res.excess), tone: res.excess > 0 ? 'bad' : '' }
  ]) + '<p class="lead" style="margin-top:12px">' + esc(res.note) + (res.conservative ? ' ' + badge('보수적 합산 적용', 'warn') : '') + '</p>');

  var rZero = res.taxableZero;
  var canInvest = res.additionalInvestmentCapacity !== null;
  var currentMonthly = res.currentMonthlyDistribution !== null ? fmtWon(res.currentMonthlyDistribution) : '–';
  var monthlyRangeSub = '현재 월 ' + currentMonthly
    + (rZero ? '' : (res.additionalMonthlyDistribution !== null ? ' · 추가 ' + fmtWon(res.additionalMonthlyDistribution) : ''));
  html += sec('ETF 투자 가능 금액 · 월 분배금 허용 범위',
    kpis([
      { label: '추가 투자 가능 금액',
        value: rZero ? '제한 없음' : (canInvest ? fmtEok(res.additionalInvestmentCapacity) : '–'),
        sub: rZero ? '과세 대상 분배금 비율 0% → 과세 대상 분배금 없음(금융소득 제한 없음)' : (canInvest ? fmtWonBoth(res.additionalInvestmentCapacity) : '분배율·과세비율 입력 필요'),
        tone: (rZero || canInvest) ? 'ok' : '' },
      { label: '총 투자 한도 (평가금액)',
        value: rZero ? '제한 없음' : (canInvest ? fmtEok(res.totalInvestmentCapacity) : '–'),
        sub: rZero ? '과세 대상 분배금 비율 0% → 제한 없음' : (canInvest ? fmtWonBoth(res.totalInvestmentCapacity) : '–') },
      { label: '월 분배금 허용 범위 (세전)',
        value: rZero ? '제한 없음' : (res.maxMonthlyDistribution !== null ? fmtWon(res.maxMonthlyDistribution) : '–'),
        sub: monthlyRangeSub },
      { label: '현재 금융소득의 투자금 환산',
        value: rZero ? '–' : (canInvest ? fmtEok(res.currentInvestmentEquivalent) : '–'),
        sub: rZero ? '과세 대상 분배금 비율 0% → 환산 대상 아님' : (canInvest ? fmtWonBoth(res.currentInvestmentEquivalent) : '–') }
    ])
    + '<p class="lead" style="margin-top:12px">' + (rZero
      ? '과세 대상 분배금 비율이 <b>0%</b>이면 ETF 분배금이 금융소득(건강보험 피부양자 판정)에 잡히지 않으므로 <b>추가 투자 금액·월 분배금의 과세상 제한이 없습니다</b>. 기존 금융소득의 월 환산은 연간 ÷ 12로 유지됩니다.'
      : '계산식: <b>추가 투자 가능 금액 = 추가 가능 금융소득 ÷ (ETF 예상 분배율 ' + fmtNum(res.etfYieldPct, 2) + '% × 과세 대상 분배금 비율 ' + fmtNum(res.taxableRatioPct, 1) + '%)</b>'
        + (canInvest ? ' = ' + fmtWon(res.additional) + ' ÷ ' + fmtNum(res.etfYieldPct / 100 * res.taxableRatioPct / 100 * 100, 3) + '% = <b>' + fmtWon(res.additionalInvestmentCapacity) + '</b>' : '')
        + ' · 월 분배금 허용 범위 = 총 허용 한도 ÷ 과세 대상 분배금 비율 ÷ 12. 기존 금융소득(예금이자·일반 배당)은 과세비율과 무관하게 연간 ÷ 12로 환산합니다.')
    + '</p>'
    + (res.scenarios && res.scenarios.projected
        ? '<h4>추가 투자 ' + fmtWonBoth(addInvest) + ' 반영 시</h4>'
          + kpis([
              { label: '예상 금융소득 (연)', value: fmtEok(res.scenarios.projected.financialIncome), sub: fmtWonBoth(res.scenarios.projected.financialIncome) },
              { label: '예상 월 분배금·이자 (세전)', value: fmtWon(res.scenarios.projected.monthlyGross), sub: '연 ' + fmtWon(res.scenarios.projected.annualGross) },
              { label: '예상 월 건보료 차감', value: fmtWon(res.scenarios.projected.monthlyHealth), sub: res.scenarios.projected.eligible ? '피부양자 유지 → 0원' : '지역가입자 전환 추정', tone: res.scenarios.projected.eligible ? 'ok' : 'bad' },
              { label: '월 실질 현금흐름 (세후·건보료 차감)', value: fmtWon(res.scenarios.projected.monthlyNet), sub: '연 ' + fmtWon(res.scenarios.projected.annualNet), tone: res.scenarios.projected.monthlyNet >= 0 ? 'ok' : 'bad' }
            ])
        : ''));

  var sc = res.scenarios;
  var cashRows = [];
  if (sc.max){
    cashRows.push(['한도 내 최대 (피부양자 유지)',
      fmtNum(sc.max.monthlyGross), fmtNum(sc.max.monthlyTax), '0', fmtNum(sc.max.monthlyNet), fmtNum(sc.max.annualNet)]);
  }
  cashRows.push(['현재 금융소득 기준 (' + (sc.current.eligible ? '유지' : '탈락') + ')',
    fmtNum(sc.current.monthlyGross), fmtNum(sc.current.monthlyTax), fmtNum(sc.current.monthlyHealth), fmtNum(sc.current.monthlyNet), fmtNum(sc.current.annualNet)]);
  if (sc.projected){
    cashRows.push([
      '추가 투자 ' + fmtKorWon(addInvest) + ' 반영 시 (' + (sc.projected.eligible ? '유지' : '탈락') + ')',
      fmtNum(sc.projected.monthlyGross), fmtNum(sc.projected.monthlyTax), fmtNum(sc.projected.monthlyHealth), fmtNum(sc.projected.monthlyNet), fmtNum(sc.projected.annualNet)
    ]);
  }
  html += sec('건보료 차감 후 실질 현금흐름 (월·연)',
    table(['시나리오', '월 세전 금융소득·분배금(원)', '배당소득세(원)', '월 건보료(원)', '월 실질 현금흐름(원)', '연 실질 현금흐름(원)'], cashRows)
    + '<p class="lead" style="margin-top:10px">실질 현금흐름 = 월 세전 금융소득(기존 이자·배당 + ETF 분배금) − 배당소득세(' + fmtNum(res.dividendTaxPct, 1) + '%, 과세 대상 분배금과 기존 금융소득에 적용) − 월 건강보험료·장기요양보험료(지역가입자 전환 시). 피부양자를 유지하는 구간에서는 건보료가 0원입니다.</p>'
    + (sc.current.monthlyNet < 0 && !sc.current.eligible ? '<p class="lead"><b>현재 금융소득 기준으로는 건보료가 분배금보다 커서 순현금흐름이 마이너스입니다.</b>'
      + (res.recoveryStatus === 'recoverable' ? ' 한도 이내로 줄이는 것이 유리할 수 있습니다.' : '') + '</p>' : '')
    + '<p class="lead">' + (base.eligible
      ? (rZero
          ? '현재 입력한 금융소득 기준으로는 자격을 유지합니다. 과세 대상 분배금 비율이 0%라 추가 투자 금액 제한은 없습니다.'
          : '현재 입력한 금융소득 기준으로는 자격을 유지합니다. 위 "한도 내 최대"까지 추가 투자가 가능합니다.')
      : (res.recoveryStatus === 'recoverable'
          ? '현재 입력한 금융소득은 허용 한도를 초과해 지역가입자로 전환될 수 있습니다. 초과 금액 ' + fmtWonBoth(res.excess) + '을 줄여 금융소득을 총 허용 한도(' + fmtWonBoth(res.totalLimit) + ') 이하로 맞추면 자격을 회복할 수 있습니다.'
          : '현재 입력한 금융소득은 자격요건을 충족하지 못하며, 금융소득을 조정해도 자격을 회복할 수 없습니다.')) + '</p>'
    + detailsK('rv-calc', '산출 내역·요건 체크·공식 출처 보기',
        checklist(base.checks)
        + '<h4>지역가입자 전환 시 예상 건보료 산출</h4>' + premiumTable(base.premium)
        + '<h4>가정</h4>' + sumList([
            '현재 금융소득(예금이자·일반 배당 등)은 이미 금융소득으로 잡히는 금액으로 보고 연간 ÷ 12로 월 환산하며, 신규 ETF 분배금 중 <b>과세 대상 분배금 비율</b>만큼만 금융소득으로 잡힌다고 가정했습니다. 따라서 ETF 과세비율은 기존 금융소득의 월 환산에 영향을 주지 않습니다.',
            '배당소득세는 (기존 금융소득 + 신규 ETF 분배금 × 과세 대상 분배금 비율) × 입력 세율로 계산했습니다. 분배금 세율은 배당소득 원천징수세율(일반계좌 15.4%)을 기본값으로 하며, ISA·연금계좌 등은 세율을 조정해 입력하세요.',
            '과세 대상 분배금 비율 0%이면 신규 ETF 분배금은 금융소득·배당소득세 대상에서 제외되어 추가 투자 금액 제한이 없습니다.',
            'ETF 평가금액에는 가격 성장·환율·수수료를 반영하지 않았고, 분배율은 연간 세전 분배금 ÷ 평가금액입니다.',
            '건보료는 ' + year + '년 지역가입자 기준(' + R.health.health_rate_pct + '%·재산점수·장기요양 ' + R.health.ltc_rate_pct + '% ÷ ' + R.health.health_rate_pct + '% 포함)이며, 경감·감액·전월세 평가액·주택금융부채 공제는 미반영입니다.'
          ])
        + '<h4>공식 출처</h4>' + sourcesList(R.sources)
        + (year === 2027 ? App.statusPills(R, 'health') + App.statusPills(R, 'dependent') : ''),
        prevOpen['rv-calc']));

  out.innerHTML = html;
}

/* =====================================================================
   초기화: 프리셋
   ===================================================================== */
function resetAllUnits(prefixes){
  for (var i = 0; i < prefixes.length; i++){
    var p = prefixes[i];
    App.setUnit(p + '-fin', 'annual'); App.setUnit(p + '-public', 'annual'); App.setUnit(p + '-earned', 'annual');
    App.setUnit(p + '-business', 'annual'); App.setUnit(p + '-other', 'annual');
  }
}
function resetHealth(){
  $('h-relation').value = 'spouse';
  $('h-fin').value = '0'; $('h-public').value = '0'; $('h-earned').value = '0';
  $('h-business').value = '0'; $('h-other').value = '0'; $('h-property').value = '0';
  $('h-registered').checked = false; $('h-rental').checked = false; $('h-include-fun').checked = false;
  $('h-disabled').checked = false; $('h-veteran').checked = false;
  resetAllUnits(['h']);
}
function resetCouple(){
  var prefixes = ['hc', 'hs'];
  for (var i = 0; i < prefixes.length; i++){
    var p = prefixes[i];
    $(p + '-fin').value = '0'; $(p + '-public').value = '0'; $(p + '-earned').value = '0';
    $(p + '-business').value = '0'; $(p + '-other').value = '0'; $(p + '-property').value = '0';
    $(p + '-registered').checked = false; $(p + '-rental').checked = false; $(p + '-disabled').checked = false; $(p + '-veteran').checked = false;
  }
  $('hc-conservative').checked = false;
  resetAllUnits(['hc', 'hs']);
}
function resetReverse(){
  $('rv-relation').value = 'parent';
  $('rv-fin').value = '0'; $('rv-public').value = '0'; $('rv-earned').value = '0'; $('rv-business').value = '0';
  $('rv-other').value = '0'; $('rv-property').value = '0'; $('rv-add').value = '';
  $('rv-registered').checked = false; $('rv-rental').checked = false; $('rv-disabled').checked = false; $('rv-veteran').checked = false;
  $('rv-include-fun').checked = false;
  $('rv-yield').value = '12'; $('rv-taxable').value = '100'; $('rv-tax').value = '15.4';
  resetAllUnits(['rv']);
}

function init(){
  var hChips = document.querySelectorAll('[data-h-preset]');
  for (var b = 0; b < hChips.length; b++){
    hChips[b].addEventListener('click', function(){
      var p = this.getAttribute('data-h-preset');
      resetHealth();
      if (p === 'keep'){ $('h-relation').value = 'parent'; $('h-fin').value = '1,200만원'; $('h-public').value = '600만원'; $('h-property').value = '4억'; }
      else if (p === 'drop'){ $('h-relation').value = 'parent'; $('h-fin').value = '1,200만원'; $('h-public').value = '900만원'; $('h-property').value = '4억'; }
      else if (p === 'conservative'){ $('h-relation').value = 'parent'; $('h-fin').value = '900만원'; $('h-public').value = '1,800만원'; $('h-property').value = '4억'; $('h-include-fun').checked = true; }
      else if (p === 'business'){ $('h-relation').value = 'spouse'; $('h-business').value = '300만원'; $('h-registered').checked = true; $('h-fin').value = '600만원'; $('h-property').value = '4억'; }
      else if (p === 'disabled'){ $('h-relation').value = 'spouse'; $('h-business').value = '300만원'; $('h-registered').checked = true; $('h-disabled').checked = true; $('h-property').value = '4억'; }
      App.runRender('health');
    });
  }
  var cChips = document.querySelectorAll('[data-c-preset]');
  for (var c = 0; c < cChips.length; c++){
    cChips[c].addEventListener('click', function(){
      var p = this.getAttribute('data-c-preset');
      resetCouple();
      if (p === 'spouse-drop'){
        $('hc-public').value = '600만원'; $('hc-property').value = '3억';
        $('hs-public').value = '2,100만원'; $('hs-property').value = '2억';
      } else if (p === 'property-drop'){
        $('hc-fin').value = '1,200만원'; $('hc-property').value = '6억';
        $('hs-fin').value = '600만원'; $('hs-property').value = '2억';
      } else if (p === 'both-keep'){
        $('hc-public').value = '600만원'; $('hc-fin').value = '900만원'; $('hc-property').value = '4억';
        $('hs-public').value = '600만원'; $('hs-fin').value = '900만원'; $('hs-property').value = '4억';
      }
      App.runRender('couple');
    });
  }
  var rChips = document.querySelectorAll('[data-rv-preset]');
  for (var r = 0; r < rChips.length; r++){
    rChips[r].addEventListener('click', function(){
      var p = this.getAttribute('data-rv-preset');
      resetReverse();
      if (p === 'ex'){
        $('rv-public').value = '600만원'; $('rv-fin').value = '1,200만원'; $('rv-property').value = '4억'; $('rv-add').value = '2,000만원';
      } else if (p === 'limit'){
        $('rv-public').value = '600만원'; $('rv-fin').value = '1,200만원'; $('rv-property').value = '4억'; $('rv-add').value = '3,000만원';
      }
      App.runRender('reverse');
    });
  }
}

App.register('health', { render: renderHealth, init: function(){} });
App.register('couple', { render: renderCouple, init: function(){} });
App.register('reverse', { render: renderReverse, init: init });
window.BlogCalc.calcHealth = calcHealth;
window.BlogCalc.calcHealthCouple = calcHealthCouple;
window.BlogCalc.calcFinancialReverse = calcFinancialReverse;
window.BlogCalc.calcRegionalPremium = calcRegionalPremium;

})();

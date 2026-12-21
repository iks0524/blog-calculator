"""웹 계산기(JS) ↔ 파이썬 계산기 산식 일치·렌더 검증 테스트.

Node.js가 없는 환경에서도 QuickJS(pip install quickjs)로 웹 계산기 모듈을 실행해
파이썬 계산기와 같은 입력에 대해 같은 결과가 나오는지 비교합니다.
quickjs 모듈이 없으면 자동으로 건너뜁니다(skip).

실행:
  python3 -m unittest discover -s tests -v
"""
import json
import math
import os
import sys
import unittest
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import covered_call_calc as cc          # noqa: E402
import pension_health_calc as ph        # noqa: E402
import realestate_calc as re_calc       # noqa: E402
import stock_val_calc as sv             # noqa: E402

try:
    import quickjs  # type: ignore
except Exception:  # pragma: no cover
    quickjs = None


class _DefaultsParser(HTMLParser):
    """index.html 의 input/select 기본값 추출 (DOM 스텁용)."""
    def __init__(self):
        super().__init__()
        self.values = {}
        self.checked = {}
        self._sel = None
        self._opts = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input" and "id" in a:
            self.values[a["id"]] = a.get("value", "") if a.get("type") != "checkbox" else ""
            self.checked[a["id"]] = "checked" in a
        if tag == "select" and "id" in a:
            self._sel = a["id"]
            self._opts[self._sel] = []
        if tag == "option" and self._sel:
            self._opts[self._sel].append((a.get("value", ""), "selected" in a))

    def handle_endtag(self, tag):
        if tag == "select":
            self._sel = None

    def finish(self):
        for sid, opts in self._opts.items():
            self.values[sid] = next((v for v, s in opts if s), opts[0][0] if opts else "")
        return self


STUB_JS = r"""
var __values = __VALUES__; var __checked = __CHECKED__; var __errors = [];
var window = {}; window.BlogCalc = {};
var console = { log: function(){}, error: function(){ __errors.push(Array.prototype.slice.call(arguments).join(' ')); } };
function El(id){
  this.id = id;
  this.value = (__values[id] !== undefined ? __values[id] : '');
  this.checked = !!__checked[id];
  this.hidden = false; this.textContent = ''; this.innerHTML = '';
  this.options = []; this.tabIndex = 0;
  this.classList = { add: function(){}, remove: function(){}, toggle: function(){} };
  this._attrs = {};
}
El.prototype.addEventListener = function(){};
El.prototype.setAttribute = function(k, v){ this._attrs[k] = v; };
El.prototype.getAttribute = function(k){ return this._attrs[k] || null; };
El.prototype.querySelectorAll = function(){ return []; };
El.prototype.querySelector = function(){ return null; };
El.prototype.dispatchEvent = function(){};
var __els = {};
var document = {
  readyState: 'loading',
  addEventListener: function(){},
  getElementById: function(id){ if (!__els[id]) __els[id] = new El(id); return __els[id]; },
  querySelectorAll: function(){ return []; },
  querySelector: function(){ return null; }
};
var history = { replaceState: function(){} };
var URLSearchParams = function(){ this.get = function(){ return null; }; this.has = function(){ return false; }; };
"""


@unittest.skipUnless(quickjs is not None, "quickjs 미설치 — 웹(JS) 일치 테스트 건너뜀")
class TestWebParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = _DefaultsParser()
        with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
            p.feed(f.read())
        p.finish()
        cls.ctx = quickjs.Context()
        cls.ctx.eval(
            STUB_JS.replace("__VALUES__", json.dumps(p.values, ensure_ascii=False))
                   .replace("__CHECKED__", json.dumps(p.checked))
        )
        for name in ["common.js", "coveredcall.js", "health.js", "pension.js", "dsr.js", "acquisition.js", "stock.js"]:
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                cls.ctx.eval(f.read())
        for y in (2026, 2027):
            with open(os.path.join(ROOT, f"rates-{y}.json"), encoding="utf-8") as f:
                cls.ctx.eval(f"window.App.rates[{y}] = " + f.read() + ";")

    def js(self, expr):
        return json.loads(self.ctx.eval("JSON.stringify(" + expr + ")"))

    def setv(self, el_id, value):
        self.ctx.eval(f"document.getElementById({json.dumps(el_id)}).value = {json.dumps(value)};")

    def setc(self, el_id, value):
        self.ctx.eval(f"document.getElementById({json.dumps(el_id)}).checked = {'true' if value else 'false'};")

    def render(self, name, out_id):
        self.ctx.eval(f"window.App.modules['{name}'].render();")
        return self.ctx.eval(f"document.getElementById('{out_id}').innerHTML")

    def _py_health_args(self, c):
        return (
            c.get("financial", 0), c.get("publicPension", 0), c.get("earned", 0),
            c.get("business", 0), c.get("other", 0), c.get("property", 0),
            c.get("relation", "spouse"), c.get("registered", False), c.get("rental", False),
            c.get("includeUnder10m", False), c.get("disabled", False) or c.get("veteran", False),
            c.get("year", 2026),
        )

    def test_health_matches_python(self):
        cases = [
            dict(year=2026, relation="parent", financial=12_000_000, publicPension=6_000_000, property=400_000_000),
            dict(year=2026, relation="parent", financial=9_000_000, publicPension=18_000_000, property=400_000_000, includeUnder10m=True),
            dict(year=2026, relation="spouse", financial=6_000_000, business=3_000_000, registered=True, property=400_000_000),
            dict(year=2026, relation="spouse", business=3_000_000, registered=True, disabled=True, property=400_000_000),
            dict(year=2026, relation="spouse", financial=9_000_000, property=550_000_000),
            dict(year=2026, relation="spouse", financial=12_000_000, property=550_000_000),
            dict(year=2026, relation="spouse", property=950_000_000),
            dict(year=2026, relation="spouse", financial=10_000_000, publicPension=10_000_000, property=100_000_000),
            dict(year=2026, relation="spouse", financial=10_000_001, publicPension=10_000_000, property=100_000_000),
            dict(year=2026, relation="spouse", financial=12_000_000, property=200_000_000),
            dict(year=2026, relation="spouse", business=3_000_000, rental=True),
            dict(year=2026, relation="sibling", property=180_000_000),
            dict(year=2026, relation="sibling", property=180_000_001),
            dict(year=2026, relation="spouse", publicPension=12_000_000, business=20_000_000, property=300_000_000),
            dict(year=2026, relation="parent", financial=0, publicPension=21_000_000, property=400_000_000),
            dict(year=2026, relation="parent", financial=0, publicPension=12_000_000, property=550_000_000),
            dict(year=2026, relation="parent", financial=0, publicPension=20_000_000, property=400_000_000),
            dict(year=2026, relation="parent", financial=0, publicPension=20_000_001, property=400_000_000),
            dict(year=2026, relation="parent", financial=0, publicPension=10_000_000, property=540_000_001),
            dict(year=2026, relation="parent", financial=0, publicPension=10_000_001, property=900_000_000),
            dict(year=2026, relation="parent", financial=12_000_000, property=540_000_000),
            dict(year=2026, relation="parent", financial=12_000_000, property=540_000_001),
            dict(year=2026, relation="parent", financial=0, property=900_000_000),
            dict(year=2026, relation="parent", financial=0, property=900_000_001),
            dict(year=2026, relation="parent", financial=22_000_000, property=400_000_000),
            dict(year=2027, relation="spouse", property=200_000_000),
        ]
        for c in cases:
            with self.subTest(case=c):
                js = self.js(f"window.BlogCalc.calcHealth({json.dumps(c)}, window.App.rates[{c.get('year', 2026)}])")
                py = ph.calc_health(*self._py_health_args(c))
                self.assertEqual(js["eligible"], py["eligible"])
                self.assertEqual(js["status"], py["status"])
                self.assertEqual(js["recoveryStatus"], py["recovery_status"])
                self.assertEqual(js["recoveryLabel"], py["recovery_label"])
                self.assertEqual(js["incomeOk"], py["income_ok"])
                self.assertEqual(js["businessOk"], py["business_ok"])
                self.assertEqual(js["propertyOk"], py["property_ok"])
                self.assertAlmostEqual(js["incomeTotal"], py["income_total"], places=4)
                fl_js, fl_py = js["financialLimit"], py["financial_income_limit"]
                self.assertEqual(fl_js["available"], fl_py["available"])
                self.assertEqual(fl_js["unavailableCode"], fl_py["unavailable_code"])
                for k in ("totalLimit", "additional", "excess"):
                    pk = {"totalLimit": "total_limit", "additional": "additional", "excess": "excess"}[k]
                    if fl_py[pk] is None:
                        self.assertIsNone(fl_js[k])
                    else:
                        self.assertAlmostEqual(fl_js[k], fl_py[pk], places=4)
                p_js, p_py = js["premium"], py["regional_premium"]
                for k in ("income_premium", "property_premium", "health_premium", "ltc_premium", "total_month", "total_year"):
                    self.assertAlmostEqual(p_js[self._camel(k)], p_py[k], places=4)
                self.assertAlmostEqual(p_js["ltcEffectiveRatioPct"], p_py["ltc_effective_ratio_pct"], places=10)

    @staticmethod
    def _camel(s):
        parts = s.split("_")
        return parts[0] + "".join(x.capitalize() for x in parts[1:])

    def test_couple_and_reverse_match_python(self):
        couple_cases = [
            dict(a=dict(public_pension=6_000_000, financial_income=9_000_000, property_tax_base=300_000_000),
                 b=dict(public_pension=21_000_000, property_tax_base=200_000_000)),
            dict(a=dict(financial_income=12_000_000, property_tax_base=600_000_000),
                 b=dict(financial_income=6_000_000, property_tax_base=200_000_000)),
            dict(a=dict(public_pension=6_000_000, financial_income=9_000_000, property_tax_base=400_000_000),
                 b=dict(public_pension=6_000_000, financial_income=9_000_000, property_tax_base=200_000_000)),
        ]
        for c in couple_cases:
            with self.subTest(couple=c):
                js_c = {"year": 2026, "a": {
                    "financial": c["a"].get("financial_income", 0),
                    "publicPension": c["a"].get("public_pension", 0),
                    "property": c["a"].get("property_tax_base", 0)},
                    "b": {
                    "financial": c["b"].get("financial_income", 0),
                    "publicPension": c["b"].get("public_pension", 0),
                    "property": c["b"].get("property_tax_base", 0)}}
                js = self.js(f"window.BlogCalc.calcHealthCouple({json.dumps(js_c)}, window.App.rates[2026])")
                py = ph.calc_health_couple(c["a"], c["b"])
                self.assertEqual(js["sharedIncomeOk"], py["shared_income_ok"])
                self.assertEqual(js["aEligible"], py["a_eligible"])
                self.assertEqual(js["bEligible"], py["b_eligible"])
                self.assertEqual(js["bothDrop"], py["both_drop"])
                self.assertEqual(js["status"], py["status"])
                self.assertEqual(js["householdPremium"]["totalMonth"], py["household_premium"]["total_month"])
                self.assertEqual(js["actualPremium"]["totalMonth"], py["actual_premium"]["total_month"])

        rev_cases = [
            dict(financial=12_000_000, public_pension=6_000_000, property_tax_base=400_000_000, etf_yield=12,
                 taxable_ratio=100, dividend_tax=15.4, additional_invest=None),
            dict(financial=12_000_000, public_pension=6_000_000, property_tax_base=400_000_000, etf_yield=12,
                 taxable_ratio=50, dividend_tax=15.4, additional_invest=20_000_000),
            dict(financial=12_000_000, public_pension=6_000_000, property_tax_base=400_000_000, etf_yield=12,
                 taxable_ratio=100, dividend_tax=15.4, additional_invest=20_000_000),
            # 검증 1: 투자금 1억, 분배율 12%, 과세비율 50%, 세율 15.4%
            dict(financial=0, public_pension=0, property_tax_base=400_000_000, etf_yield=12,
                 taxable_ratio=50, dividend_tax=15.4, additional_invest=100_000_000),
            # 검증 3: 기존 금융소득 연 600만(예금이자) + 과세비율 50%
            dict(financial=6_000_000, public_pension=0, property_tax_base=400_000_000, etf_yield=12,
                 taxable_ratio=50, dividend_tax=15.4, additional_invest=None),
            # 검증 3: 과세 대상 비율 0%
            dict(financial=0, public_pension=0, property_tax_base=400_000_000, etf_yield=12,
                 taxable_ratio=0, dividend_tax=15.4, additional_invest=100_000_000),
            # 검증 2: 국민연금 2,100만 → 자격 회복 불가
            dict(financial=0, public_pension=21_000_000, property_tax_base=400_000_000, etf_yield=12,
                 taxable_ratio=100, dividend_tax=15.4, additional_invest=None),
            # 검증 2: 고재산 구간 + 다른 소득 1,200만 → 자격 회복 불가
            dict(financial=0, public_pension=12_000_000, property_tax_base=550_000_000, etf_yield=12,
                 taxable_ratio=100, dividend_tax=15.4, additional_invest=None),
            # 검증 2: 재산 9억 초과 / 사업소득 탈락
            dict(financial=0, public_pension=0, property_tax_base=950_000_000, etf_yield=12,
                 taxable_ratio=100, dividend_tax=15.4, additional_invest=None),
            dict(financial=0, public_pension=0, property_tax_base=400_000_000, etf_yield=12,
                 taxable_ratio=100, dividend_tax=15.4, additional_invest=None, business=3_000_000, registered=True),
            # 검증 2: 금융소득 초과 → 회복 가능
            dict(financial=22_000_000, public_pension=0, property_tax_base=400_000_000, etf_yield=12,
                 taxable_ratio=100, dividend_tax=15.4, additional_invest=None),
        ]
        for c in rev_cases:
            with self.subTest(reverse=c):
                js_c = {"year": 2026, "financial": c["financial"], "publicPension": c["public_pension"],
                        "property": c["property_tax_base"], "etfYield": c["etf_yield"],
                        "taxableRatio": c["taxable_ratio"], "dividendTax": c["dividend_tax"],
                        "additionalInvest": c["additional_invest"],
                        "business": c.get("business", 0), "registered": c.get("registered", False)}
                js = self.js(f"window.BlogCalc.calcFinancialReverse({json.dumps(js_c)}, window.App.rates[2026])")
                py = ph.calc_financial_reverse(
                    c["financial"], c["public_pension"], 0, c.get("business", 0), 0, c["property_tax_base"],
                    "parent", c.get("registered", False), False,
                    etf_yield_pct=c["etf_yield"], taxable_ratio_pct=c["taxable_ratio"],
                    dividend_tax_pct=c["dividend_tax"], additional_invest=c["additional_invest"],
                )
                self.assertEqual(js["limitAvailable"], py["limit_available"])
                self.assertEqual(js["unavailableCode"], py["unavailable_code"])
                self.assertEqual(js["recoveryStatus"], py["recovery_status"])
                self.assertEqual(js["recoveryLabel"], py["recovery_label"])
                self.assertEqual(js["taxableZero"], py["taxable_zero"])
                self.assertEqual(js["unlimitedTaxFree"], py["unlimited_tax_free"])
                if not py["limit_available"]:
                    self.assertIsNone(js["scenarios"])
                    self.assertIsNone(js["totalLimit"])
                    continue
                self.assertAlmostEqual(js["totalLimit"], py["total_limit"], places=4)
                self.assertAlmostEqual(js["additional"], py["additional"], places=4)
                self.assertAlmostEqual(js["excess"], py["excess"], places=4)
                for jk, pk in (("additionalInvestmentCapacity", "additional_investment_capacity"),
                               ("totalInvestmentCapacity", "total_investment_capacity"),
                               ("maxMonthlyDistribution", "max_monthly_distribution")):
                    if py[pk] is None:
                        self.assertIsNone(js[jk])
                    else:
                        self.assertAlmostEqual(js[jk], py[pk], places=2)
                self.assertAlmostEqual(js["currentMonthlyDistribution"], py["current_monthly_distribution"], places=2)
                for sc in ("max", "current"):
                    if py["scenarios"][sc] is None:
                        self.assertIsNone(js["scenarios"][sc])
                        continue
                    for jk, pk in (("monthlyGross", "monthly_gross"), ("monthlyTax", "monthly_tax"),
                                   ("monthlyTaxable", "monthly_taxable"), ("monthlyNet", "monthly_net"),
                                   ("monthlyHealth", "monthly_health"), ("annualNet", "annual_net")):
                        self.assertAlmostEqual(js["scenarios"][sc][jk], py["scenarios"][sc][pk], places=2)
                    self.assertEqual(js["scenarios"][sc]["eligible"], py["scenarios"][sc]["eligible"])
                self.assertEqual(js["scenarios"]["current"]["eligible"], py["scenarios"]["current"]["eligible"])
                if py["scenarios"]["projected"]:
                    for jk, pk in (("financialIncome", "financial_income"), ("monthlyGross", "monthly_gross"),
                                   ("monthlyTax", "monthly_tax"), ("monthlyNet", "monthly_net"),
                                   ("annualNet", "annual_net")):
                        self.assertAlmostEqual(js["scenarios"]["projected"][jk], py["scenarios"]["projected"][pk], places=2)
                    self.assertEqual(js["scenarios"]["projected"]["eligible"], py["scenarios"]["projected"]["eligible"])
                    self.assertEqual(js["scenarios"]["projected"]["recoveryStatus"], py["scenarios"]["projected"]["recovery_status"])
                else:
                    self.assertIsNone(js["scenarios"]["projected"])

    def test_other_calculators_match_python(self):
        # 연금
        js = self.js("window.BlogCalc.calcPension({year:2026, basis:'salary', income:50000000, pension:6000000, irp:3000000, isa:0}, window.App.rates[2026])")
        py = ph.calc_pension(50_000_000, "salary", 6_000_000, 3_000_000, 0)
        self.assertAlmostEqual(js["creditTotal"], py["credit_total"], places=4)
        # 커버드콜
        js = self.js("window.BlogCalc.calcCoveredCall(100000000, 500000, 0.02, 0.08, 3, 0.154, false).final.totalAssets")
        py = cc.simulate(100_000_000, 500_000, 0.02, 0.08, 3, 0.154, False)["final"]["total_assets"]
        self.assertAlmostEqual(js, py, places=4)
        # DSR
        js = self.js("window.BlogCalc.dsrScenario(50000000, 0.045, 30, 0.40, 0, 0.03, 300000000)")
        py = re_calc.dsr_scenario(50_000_000, 0.045, 30, 0.40, 0, 0.03, loan_amount=300_000_000)
        self.assertAlmostEqual(js["maxLoan"], py["max_loan"], places=2)
        self.assertAlmostEqual(js["loanCheck"]["dsrStress"], py["loan_check"]["dsr_stress"], places=8)
        # 취득세
        for args in [(800_000_000, 1, False, False, False, True), (800_000_000, 2, True, False, False, True), (800_000_000, 1, False, True, False, False)]:
            js = self.js(f"window.BlogCalc.calcAcq({','.join(json.dumps(a) for a in args)})")
            py = re_calc.calc_acq(*args)
            self.assertAlmostEqual(js["total"], py["total"], places=2)
            self.assertAlmostEqual(js["ratePct"], py["rate_pct"], places=6)
        # 주식
        js_args = dict(price=50000, eps=4000, bps=30000, roe=None, netIncome=None, sharesOutstanding=None,
                       epsGrowth=None, targetPer=12, targetPbr=1.5, requiredReturn=0.08, margin=0.2,
                       dps=1200, payoutRatio=None)
        js = self.js(f"window.BlogCalc.calcStockValuation({json.dumps(js_args)})")
        py_args = dict(price=50000, eps=4000, bps=30000, roe=None, net_income=None, shares_outstanding=None,
                       eps_growth=None, target_per=12, target_pbr=1.5, required_return=0.08, margin=0.2,
                       dps=1200, payout_ratio=None, dividend_growth=0.0, price_growth=0.0, years=10,
                       shares_held=100.0, tax_rate=0.154, reinvest="off")
        py = sv.calc_valuation(type("Args", (), py_args)())
        self.assertAlmostEqual(js["composite"]["fairAvg"], py["composite"]["fair_avg"], places=4)
        self.assertAlmostEqual(js["composite"]["low"], py["composite"]["low"], places=4)
        self.assertAlmostEqual(js["composite"]["high"], py["composite"]["high"], places=4)
        js_sim = self.js("window.BlogCalc.simulateDividends(50000, 1200, 0.05, 0.03, 3, 0.154, 100, false).final.totalAssets")
        py_sim = sv.simulate_dividends(50_000, 1200, 0.05, 0.03, 3, 0.154, 100, False)["final"]["total_assets"]
        self.assertAlmostEqual(js_sim, py_sim, places=4)

    def test_renderers_default_outputs(self):
        checks = [
            ("coveredcall", "cc-result", ["hero-result", "<details"]),
            ("health", "h-result", ["피부양자 자격 판정", "금융소득 한도", "총 허용 한도", "현재 금융소득", "추가 가능 금액", "초과 금액", "지역가입자 전환 시 예상"]),
            ("couple", "c-result", ["부부 피부양자 판정", "부부 모두 유지", "동일 세대 지역가입자", "시행규칙 별표 1의2 제1호 라목"]),
            ("reverse", "rv-result", ["피부양자 유지 가능 금융소득", "추가 투자 가능 금액", "월 분배금 허용 범위", "실질 현금흐름", "계산식"]),
            ("pension", "p-result", ["연금계좌 세액공제", "합계 세액공제", "<details"]),
            ("dsr", "d-result", ["최대 대출 가능 금액", "<details"]),
            ("acquisition", "a-result", ["예상 취득세 합계", "<details"]),
            ("stock", "s-result", ["종합 적정주가 범위", "배당 성장·재투자 시뮬레이션", "<details"]),
        ]
        for name, out_id, needles in checks:
            with self.subTest(module=name):
                html = self.render(name, out_id)
                self.assertGreater(len(html), 1000)
                for needle in needles:
                    self.assertIn(needle, html)
                for bad in ("NaN", "undefined", "Infinity"):
                    self.assertNotIn(bad, html)
        self.assertEqual(self.js("__errors"), [])

    def test_renderers_required_examples(self):
        # 검증 예시 ①: 국민연금 600만 + 금융 1,200만 → 총 허용 1,400만, 추가 200만, 초과 0
        self.setv("h-fin", "1200만원"); self.setv("h-public", "600만원"); self.setv("h-property", "4억"); self.setv("h-relation", "parent")
        html = self.render("health", "h-result")
        for s in ("14,000,000", "12,000,000", "2,000,000", "233,900", "30,730", "264,630"):
            # QuickJS에는 Intl 로캘 포맷이 없어 콤마 없이 나올 수 있으므로 숫자만 제거해 확인
            self.assertIn(s.replace(",", ""), html.replace(",", ""))
        # 검증 예시 ②: 연금 1,800만 + 금융 900만 + 보수적 합산 → 총 허용 200만, 초과 700만
        self.setv("h-fin", "900만원"); self.setv("h-public", "1800만원"); self.setc("h-include-fun", True)
        html = self.render("health", "h-result")
        for s in ("2,000,000", "7,000,000", "284,970"):
            self.assertIn(s.replace(",", ""), html.replace(",", ""))
        self.assertIn("탈락", html)
        # 사업소득 요건 미충족 → 금융소득 허용 한도 미표시
        self.setc("h-include-fun", False); self.setv("h-fin", "600만원"); self.setv("h-public", "0")
        self.setv("h-business", "300만원"); self.setc("h-registered", True)
        html = self.render("health", "h-result")
        self.assertIn("사업소득 요건을 충족하지 못해 금융소득 허용 한도를 산정할 수 없습니다", html)
        self.assertIn("자격 회복 불가", html)
        self.assertNotIn("총 허용 한도", html)
        # 부부 동반 탈락
        self.setv("hc-public", "600만원"); self.setv("hc-property", "3억")
        self.setv("hs-public", "2100만원"); self.setv("hs-property", "2억")
        html = self.render("couple", "c-result")
        for s in ("272,650", "240,990", "31,660"):
            self.assertIn(s.replace(",", ""), html.replace(",", ""))
        self.assertIn("부부 동반 탈락", html)

    def test_renderers_second_review_cases(self):
        # ── 금융소득 역산: 검증 1 (투자금 1억·분배율 12%·과세 50%·세율 15.4%) ──
        self.setv("rv-fin", "0"); self.setv("rv-public", "0"); self.setv("rv-property", "4억")
        self.setv("rv-business", "0"); self.setv("rv-other", "0"); self.setv("rv-relation", "parent")
        self.setv("rv-yield", "12"); self.setv("rv-taxable", "50"); self.setv("rv-tax", "15.4")
        self.setv("rv-add", "1억")
        self.setc("rv-registered", False); self.setc("rv-rental", False); self.setc("rv-include-fun", False)
        html = self.render("reverse", "rv-result")
        plain = html.replace(",", "")
        for s in ("1,000,000", "77,000", "923,000", "11,076,000"):
            self.assertIn(s.replace(",", ""), plain)
        for bad in ("NaN", "undefined", "Infinity"):
            self.assertNotIn(bad, html)

        # ── 검증 3: 기존 금융소득 연 600만(예금이자) + 과세비율 50% → 현재 월 이자 500,000 유지 ──
        self.setv("rv-add", ""); self.setv("rv-fin", "600만원")
        html = self.render("reverse", "rv-result")
        plain = html.replace(",", "")
        self.assertIn("500000", plain)
        self.assertIn("77,000".replace(",", ""), plain)
        self.assertIn("423000", plain)  # 500,000 − 77,000: 기존 예금이자를 ETF로 환산해 부풀리지 않음

        # ── 검증 3: 과세 대상 비율 0% → 안전 표시(제한 없음) ──
        self.setv("rv-fin", "0"); self.setv("rv-taxable", "0"); self.setv("rv-add", "1억")
        html = self.render("reverse", "rv-result")
        self.assertIn("제한 없음", html)
        self.assertIn("과세 대상 분배금 비율 0%", html)
        plain = html.replace(",", "")
        self.assertIn("1000000", plain)
        for bad in ("NaN", "undefined", "Infinity"):
            self.assertNotIn(bad, html)

        # ── 검증 2: 국민연금 2,100만·금융소득 0 → 자격 회복 불가(잘못된 회복 문구 없음) ──
        self.setv("rv-fin", "0"); self.setv("rv-taxable", "100"); self.setv("rv-add", "")
        self.setv("rv-public", "2100만원")
        html = self.render("reverse", "rv-result")
        self.assertIn("자격 회복 불가", html)
        self.assertIn("산정 불가", html)
        self.assertIn("다른 소득", html)
        self.assertNotIn("줄이면 자격을 회복할 수 있습니다", html)
        self.assertNotIn("0원을 줄이면", html)
        self.assertNotIn("총 허용 한도", html)
        for bad in ("NaN", "undefined", "Infinity"):
            self.assertNotIn(bad, html)

        # ── 검증 2: 고재산 구간(5.5억) + 다른 소득 1,200만 → 자격 회복 불가 ──
        self.setv("rv-public", "1200만원"); self.setv("rv-property", "5.5억")
        html = self.render("reverse", "rv-result")
        self.assertIn("자격 회복 불가", html)
        self.assertIn("고재산 구간", html)
        self.assertNotIn("줄이면 자격을 회복할 수 있습니다", html)

        # ── 검증 2: 금융소득 초과(2,200만) → 탈락(금융소득 조정 회복 가능) ──
        self.setv("rv-public", "0"); self.setv("rv-property", "4억"); self.setv("rv-fin", "2200만원")
        html = self.render("reverse", "rv-result")
        self.assertIn("탈락(금융소득 조정 회복 가능)", html)
        self.assertIn("2000000", html.replace(",", ""))
        self.assertIn("회복할 수 있습니다", html)

        # ── 개인 건강보험: 국민연금 2,100만 → 금융소득 허용 한도 산정 불가 ──
        self.setv("h-fin", "0"); self.setv("h-public", "2100만원"); self.setv("h-property", "4억")
        self.setv("h-business", "0"); self.setv("h-relation", "parent")
        self.setc("h-registered", False); self.setc("h-rental", False); self.setc("h-include-fun", False)
        html = self.render("health", "h-result")
        self.assertIn("금융소득 허용 한도 산정 불가", html)
        self.assertIn("자격 회복 불가", html)
        self.assertNotIn("총 허용 한도", html)
        for bad in ("NaN", "undefined", "Infinity"):
            self.assertNotIn(bad, html)

        # ── 장기요양보험료: 공식 보험료율 ÷ (0.9448% ÷ 7.19%) → 94,480 (13.14% 적용 시 94,470) ──
        self.setv("h-fin", "12000만원"); self.setv("h-public", "0"); self.setv("h-property", "0")
        html = self.render("health", "h-result")
        plain = html.replace(",", "")
        self.assertIn("719000", plain)
        self.assertIn("94480", plain)
        self.assertNotIn("94470", plain)
        self.assertIn("0.9448% ÷ 7.19%", html)
        self.assertEqual(self.js("__errors"), [])


if __name__ == "__main__":
    unittest.main()

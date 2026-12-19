"""계산기 검산 테스트 (Python 표준 unittest).

실행:
  python3 -m unittest discover -s tests -v
"""
import json
import math
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import covered_call_calc as cc          # noqa: E402
import pension_health_calc as ph        # noqa: E402
import realestate_calc as re_calc       # noqa: E402
import stock_val_calc as sv             # noqa: E402


class TestCoveredCall(unittest.TestCase):
    def test_zero_yield_zero_growth(self):
        res = cc.simulate(1_000_000, 0, 0.0, 0.0, 3, 0.0, True)
        self.assertAlmostEqual(res["final"]["asset"], 1_000_000, places=4)
        self.assertAlmostEqual(res["final"]["total_return_pct"], 0.0, places=6)

    def test_price_growth_only(self):
        # 연 10% 성장, 분배 0 → 1년 후 정확히 1.1배
        res = cc.simulate(1_000_000, 0, 0.10, 0.0, 1, 0.0, True)
        self.assertAlmostEqual(res["final"]["asset"], 1_100_000, places=2)

    def test_monthly_compounding_12pct_reinvest_on(self):
        # 분배율 12%, 세금 0, 재투자 ON → 매월 1% 복리: 100만 × 1.01^12
        res = cc.simulate(1_000_000, 0, 0.0, 0.12, 1, 0.0, True)
        expected = 1_000_000 * (1.01 ** 12)
        self.assertAlmostEqual(res["final"]["asset"], expected, places=2)
        self.assertAlmostEqual(res["final"]["cum_dist_gross"], expected - 1_000_000, places=2)

    def test_reinvest_off_taxed(self):
        # 분배율 12%, 세율 15.4%, 재투자 OFF → 매월 세후 8,460원 × 12 = 101,520원
        res = cc.simulate(1_000_000, 0, 0.0, 0.12, 1, 0.154, False)
        self.assertAlmostEqual(res["final"]["asset"], 1_000_000, places=2)
        self.assertAlmostEqual(res["final"]["cash"], 10_000 * 0.846 * 12, places=2)
        self.assertAlmostEqual(res["final"]["cum_tax"], 120_000 * 0.154, places=2)
        self.assertAlmostEqual(res["final"]["total_return_pct"], 10.152, places=3)

    def test_monthly_contribution(self):
        res = cc.simulate(0, 100_000, 0.0, 0.0, 1, 0.0, True)
        self.assertAlmostEqual(res["final"]["principal"], 1_200_000, places=2)
        self.assertAlmostEqual(res["final"]["asset"], 1_200_000, places=2)

    def test_total_return_identity(self):
        res = cc.simulate(10_000_000, 500_000, 0.02, 0.08, 5, 0.154, False)
        f = res["final"]
        self.assertAlmostEqual(f["asset"] + f["cash"], f["total_assets"], places=4)
        self.assertAlmostEqual(
            f["total_return_pct"], (f["total_assets"] - f["principal"]) / f["principal"] * 100, places=6
        )
        self.assertAlmostEqual(f["cum_dist_net"], f["cum_dist_gross"] - f["cum_tax"], places=3)

    def test_cli_json(self):
        out = subprocess.check_output(
            [sys.executable, os.path.join(ROOT, "covered_call_calc.py"),
             "--initial", "1억", "--monthly", "50만원", "--yield-rate", "8",
             "--price-growth", "2", "--years", "3", "--json"],
            cwd=ROOT,
        )
        data = json.loads(out)
        self.assertEqual(data["inputs"]["initial"], 100_000_000)
        self.assertIn("on", data["results"])
        self.assertIn("off", data["results"])


class TestPensionHealth(unittest.TestCase):
    def test_pension_low_bracket(self):
        res = ph.calc_pension(50_000_000, "salary", 6_000_000, 3_000_000, 0)
        self.assertTrue(res["low_bracket"])
        self.assertAlmostEqual(res["rate_pct"], 16.5)
        self.assertAlmostEqual(res["credit_total"], 1_485_000)
        self.assertAlmostEqual(res["credit_income_tax"], 1_350_000)
        self.assertAlmostEqual(res["credit_local"], 135_000)

    def test_pension_high_bracket(self):
        res = ph.calc_pension(70_000_000, "salary", 6_000_000, 3_000_000, 0)
        self.assertFalse(res["low_bracket"])
        self.assertAlmostEqual(res["credit_total"], 1_188_000)

    def test_pension_caps(self):
        # 연금저축만 900만 → 600만만 인정
        res = ph.calc_pension(50_000_000, "salary", 9_000_000, 0, 0)
        self.assertAlmostEqual(res["base_eligible"], 6_000_000)
        self.assertAlmostEqual(res["credit_total"], 990_000)
        # 연금저축 500 + IRP 500 → 합산 900만 인정
        res2 = ph.calc_pension(50_000_000, "salary", 5_000_000, 5_000_000, 0)
        self.assertAlmostEqual(res2["base_eligible"], 9_000_000)
        self.assertAlmostEqual(res2["base_excluded"], 1_000_000)

    def test_pension_isa_transfer(self):
        # 2,000만 전환 → 10% = 200만 추가
        res = ph.calc_pension(50_000_000, "salary", 6_000_000, 3_000_000, 20_000_000)
        self.assertAlmostEqual(res["isa_extra_eligible"], 2_000_000)
        self.assertAlmostEqual(res["eligible_total"], 11_000_000)
        self.assertAlmostEqual(res["credit_total"], 1_815_000)
        # 5,000만 전환 → 상한 300만
        res2 = ph.calc_pension(50_000_000, "salary", 6_000_000, 3_000_000, 50_000_000)
        self.assertAlmostEqual(res2["isa_extra_eligible"], 3_000_000)
        self.assertAlmostEqual(res2["credit_total"], 1_980_000)

    def test_health_dependent_ok(self):
        res = ph.calc_health(12_000_000, 0, 0, 0, 0, 400_000_000, "spouse", False, False, False)
        self.assertTrue(res["eligible"])
        self.assertAlmostEqual(res["income_total"], 12_000_000)
        self.assertAlmostEqual(res["max_financial_income_for_dependent"], 20_000_000)

    def test_health_financial_threshold_cliff(self):
        # 금융소득 900만(≤1,000만) → 합산 제외 → 연금 1,500만과 합쳐도 소득 1,500만 통과
        res = ph.calc_health(9_000_000, 15_000_000, 0, 0, 0, 400_000_000, "parent", False, False, False)
        self.assertTrue(res["eligible"])
        self.assertAlmostEqual(res["income_total"], 15_000_000)
        self.assertAlmostEqual(res["max_financial_income_for_dependent"], 10_000_000)
        # 금융소득 1,100만(>1,000만) → 전액 합산 → 2,600만 → 탈락
        res2 = ph.calc_health(11_000_000, 15_000_000, 0, 0, 0, 400_000_000, "parent", False, False, False)
        self.assertFalse(res2["eligible"])
        self.assertAlmostEqual(res2["income_total"], 26_000_000)

    def test_health_high_property_zone(self):
        # 재산 5.5억 → 소득 1,000만원 이하 필요
        res = ph.calc_health(12_000_000, 0, 0, 0, 0, 550_000_000, "spouse", False, False, False)
        self.assertFalse(res["eligible"])
        res2 = ph.calc_health(9_000_000, 0, 0, 0, 0, 550_000_000, "spouse", False, False, False)
        self.assertTrue(res2["eligible"])  # 900만 ≤ 1,000만 → 합산 제외
        res3 = ph.calc_health(11_000_000, 0, 0, 0, 0, 550_000_000, "spouse", False, False, False)
        self.assertFalse(res3["eligible"])  # 1,100만 > 1,000만 → 전액 합산 → 1,000만 초과
        # 보수적 가정에서도 900만은 1,000만 이하라 통과
        res4 = ph.calc_health(9_000_000, 0, 0, 0, 0, 550_000_000, "spouse", False, False, True)
        self.assertTrue(res4["eligible"])
        # 일반 재산 구간: 연금 1,500만 + 금융 900만 → 기본(금융 미합산) 통과 / 보수적(2,400만) 탈락
        res5 = ph.calc_health(9_000_000, 15_000_000, 0, 0, 0, 400_000_000, "spouse", False, False, False)
        self.assertTrue(res5["eligible"])
        res6 = ph.calc_health(9_000_000, 15_000_000, 0, 0, 0, 400_000_000, "spouse", False, False, True)
        self.assertFalse(res6["eligible"])

    def test_health_property_over_9eok(self):
        res = ph.calc_health(0, 0, 0, 0, 0, 950_000_000, "spouse", False, False, False)
        self.assertFalse(res["eligible"])
        self.assertIsNone(res["max_financial_income_for_dependent"])

    def test_health_sibling_property(self):
        res = ph.calc_health(0, 0, 0, 0, 0, 200_000_000, "sibling", False, False, False)
        self.assertFalse(res["eligible"])
        res2 = ph.calc_health(0, 0, 0, 0, 0, 150_000_000, "sibling", False, False, False)
        self.assertTrue(res2["eligible"])

    def test_business_income_rule(self):
        res = ph.calc_health(0, 0, 0, 3_000_000, 0, 0, "spouse", False, False, False)
        self.assertTrue(res["eligible"])  # 미등록 500만 이하 허용
        res2 = ph.calc_health(0, 0, 0, 3_000_000, 0, 0, "spouse", True, False, False)
        self.assertFalse(res2["eligible"])  # 등록 사업자
        res3 = ph.calc_health(0, 0, 0, 3_000_000, 0, 0, "spouse", False, True, False)
        self.assertFalse(res3["eligible"])  # 주택임대소득

    def test_regional_premium_formula(self):
        # 소득 없음, 재산 과세표준 4억 → 공제 후 3억 = 30,000만원 → 28등급 681점
        res = ph.calc_health(0, 0, 0, 0, 0, 400_000_000, "spouse", False, False, False)
        rp = res["regional_premium"]
        self.assertEqual(rp["property_grade"], 28)
        self.assertEqual(rp["property_points"], 681)
        self.assertAlmostEqual(rp["property_premium"], 681 * 211.5, places=4)
        self.assertAlmostEqual(rp["income_premium"], 20_160, places=4)
        expected_health = 20_160 + 681 * 211.5
        self.assertAlmostEqual(rp["health_premium"], expected_health, places=4)
        self.assertAlmostEqual(rp["ltc_premium"], expected_health * 0.9448 / 7.19, places=4)

    def test_regional_premium_income_50pct(self):
        # 공적연금 1,200만 → 50% = 600만 평가 → 소득월액 50만 → 50만 × 7.19% = 35,950원
        res = ph.calc_health(0, 12_000_000, 0, 0, 0, 0, "spouse", False, False, False)
        rp = res["regional_premium"]
        self.assertAlmostEqual(rp["assessed_income_annual"], 6_000_000, places=4)
        self.assertAlmostEqual(rp["income_monthly"], 500_000, places=4)
        self.assertAlmostEqual(rp["income_premium"], 500_000 * 0.0719, places=4)
        self.assertAlmostEqual(rp["property_premium"], 0, places=4)

    def test_property_points_boundaries(self):
        self.assertEqual(ph.property_points(0), (0, 0))
        self.assertEqual(ph.property_points(4_500_000), (1, 22))
        self.assertEqual(ph.property_points(4_500_001), (2, 44))
        self.assertEqual(ph.property_points(100_000_000_000), (60, 2341))

    def test_cli_json(self):
        out = subprocess.check_output(
            [sys.executable, os.path.join(ROOT, "pension_health_calc.py"),
             "pension", "--salary", "5000만원", "--pension", "600만원", "--irp", "300만원", "--json"],
            cwd=ROOT,
        )
        self.assertAlmostEqual(json.loads(out)["credit_total"], 1_485_000)
        out2 = subprocess.check_output(
            [sys.executable, os.path.join(ROOT, "pension_health_calc.py"),
             "health", "--financial-income", "1200만원", "--property-tax-base", "4억", "--json"],
            cwd=ROOT,
        )
        self.assertTrue(json.loads(out2)["eligible"])


class TestRealEstate(unittest.TestCase):
    def test_stress_addon(self):
        self.assertAlmostEqual(re_calc.stress_addon("none", "variable", 0, 30), 0.0)
        self.assertAlmostEqual(re_calc.stress_addon("metro", "variable", 0, 30), 0.03)
        self.assertAlmostEqual(re_calc.stress_addon("local", "variable", 0, 30), 0.0075)
        self.assertAlmostEqual(re_calc.stress_addon("metro", "mixed", 5, 30), 0.024)
        self.assertAlmostEqual(re_calc.stress_addon("metro", "periodic", 5, 30), 0.012)
        self.assertAlmostEqual(re_calc.stress_addon("metro", "fixed", 30, 30), 0.0)
        self.assertAlmostEqual(re_calc.stress_addon("local", "mixed", 5, 30), 0.0045)
        self.assertAlmostEqual(re_calc.stress_addon("local", "periodic", 5, 30), 0.00225)

    def test_dsr_reference_case(self):
        # 검증 자료: 연소득 5,000만, 약정 4.5%, 30년, 수도권 변동형(+3.0%p) → 최대 2억 3,836만원 내외
        res = re_calc.dsr_scenario(50_000_000, 0.045, 30, 0.40, 0, 0.03, loan_amount=300_000_000)
        self.assertAlmostEqual(res["max_loan"], 238_362_712, delta=5)
        self.assertAlmostEqual(res["dsr_stress"], 0.40, places=6)
        self.assertAlmostEqual(res["monthly_repayment_actual"], 1_207_749, delta=2)
        lc = res["loan_check"]
        self.assertAlmostEqual(lc["dsr_actual"] * 100, 36.48, places=2)
        self.assertAlmostEqual(lc["dsr_stress"] * 100, 50.34, places=2)
        self.assertFalse(lc["pass"])

    def test_dsr_no_stress_zero_rate(self):
        # 금리 0% → 최대 대출 = 월 상환 여력 × 360개월
        res = re_calc.dsr_scenario(60_000_000, 0.0, 30, 0.40, 0, 0.0)
        self.assertAlmostEqual(res["max_loan"], 60_000_000 * 0.40 / 12 * 360, places=2)

    def test_dsr_existing_debt(self):
        res = re_calc.dsr_scenario(50_000_000, 0.045, 30, 0.40, 10_000_000, 0.0)
        self.assertAlmostEqual(res["annual_available"], 10_000_000, places=4)
        res2 = re_calc.dsr_scenario(50_000_000, 0.045, 30, 0.40, 30_000_000, 0.0)
        self.assertAlmostEqual(res2["max_loan"], 0.0, places=4)

    def test_acq_tax_8eok_1home(self):
        res = re_calc.calc_acq(800_000_000, 1, False, False, False, True)
        self.assertAlmostEqual(res["rate_pct"], 2.3333, places=4)
        self.assertAlmostEqual(res["acq_tax"], 18_666_400, places=2)
        self.assertAlmostEqual(res["edu_tax"], 1_866_640, places=2)
        self.assertAlmostEqual(res["farm_tax"], 1_600_000, places=2)
        self.assertAlmostEqual(res["total"], 22_133_040, places=2)

    def test_acq_tax_brackets(self):
        self.assertAlmostEqual(re_calc.calc_acq(500_000_000, 1, False, False, False, False)["total"], 5_500_000)
        self.assertAlmostEqual(re_calc.calc_acq(500_000_000, 1, False, False, False, True)["total"], 6_500_000)
        self.assertAlmostEqual(re_calc.basic_acq_rate_pct(600_000_000), 1.0)
        self.assertAlmostEqual(re_calc.basic_acq_rate_pct(700_000_000), 1.6667)
        self.assertAlmostEqual(re_calc.basic_acq_rate_pct(900_000_000), 3.0)
        self.assertAlmostEqual(re_calc.basic_acq_rate_pct(1_000_000_000), 3.0)

    def test_acq_tax_multi_home(self):
        # 8억, 85㎡ 초과
        r_2_adj = re_calc.calc_acq(800_000_000, 2, True, False, False, True)
        self.assertAlmostEqual(r_2_adj["acq_tax"], 64_000_000)
        self.assertAlmostEqual(r_2_adj["edu_tax"], 3_200_000)
        self.assertAlmostEqual(r_2_adj["farm_tax"], 4_800_000)
        self.assertAlmostEqual(r_2_adj["total"], 72_000_000)
        r_2_non = re_calc.calc_acq(800_000_000, 2, False, False, False, True)
        self.assertAlmostEqual(r_2_non["rate_pct"], 2.3333)
        r_3_non = re_calc.calc_acq(800_000_000, 3, False, False, False, True)
        self.assertAlmostEqual(r_3_non["total"], 72_000_000)
        r_3_adj = re_calc.calc_acq(800_000_000, 3, True, False, False, True)
        self.assertAlmostEqual(r_3_adj["acq_tax"], 96_000_000)
        self.assertAlmostEqual(r_3_adj["farm_tax"], 8_000_000)
        self.assertAlmostEqual(r_3_adj["total"], 107_200_000)
        r_corp = re_calc.calc_acq(800_000_000, 1, False, True, False, False)
        self.assertAlmostEqual(r_corp["acq_tax"], 96_000_000)
        self.assertAlmostEqual(r_corp["edu_tax"], 3_200_000)
        self.assertAlmostEqual(r_corp["farm_tax"], 0.0)

    def test_cli_json(self):
        out = subprocess.check_output(
            [sys.executable, os.path.join(ROOT, "realestate_calc.py"),
             "dsr", "--income", "5000만원", "--rate", "4.5", "--region", "metro", "--json"],
            cwd=ROOT,
        )
        self.assertAlmostEqual(json.loads(out)["result"]["max_loan"], 238_362_712, delta=5)
        out2 = subprocess.check_output(
            [sys.executable, os.path.join(ROOT, "realestate_calc.py"),
             "acq-tax", "--price", "8억", "--area-over-85", "--json"],
            cwd=ROOT,
        )
        self.assertAlmostEqual(json.loads(out2)["result"]["total"], 22_133_040)


class TestStockVal(unittest.TestCase):
    def _args(self, **overrides):
        defaults = dict(
            price=50_000, eps=4_000.0, bps=30_000.0, roe=None,
            net_income=None, shares_outstanding=None, eps_growth=None,
            target_per=12.0, target_pbr=1.5, required_return=0.08,
            margin=0.20, dps=1_200.0, payout_ratio=None,
            dividend_growth=0.0, price_growth=0.0, years=10,
            shares_held=100.0, tax_rate=0.154, reinvest="both",
        )
        defaults.update(overrides)
        return type("Args", (), defaults)()

    def test_metrics_and_valuation(self):
        res = sv.calc_valuation(self._args())
        m = res["metrics"]
        self.assertAlmostEqual(m["per"], 12.5)
        self.assertAlmostEqual(m["pbr"], 50_000 / 30_000)
        self.assertAlmostEqual(m["roe"], 4_000 / 30_000)
        methods = {x["name"]: x for x in res["valuation_methods"]}
        self.assertAlmostEqual(methods["PER 방식 (현재 EPS)"]["fair"], 48_000)
        self.assertAlmostEqual(methods["PER 방식 (현재 EPS)"]["low"], 38_400)
        self.assertAlmostEqual(methods["PER 방식 (현재 EPS)"]["high"], 57_600)
        self.assertAlmostEqual(methods["PBR 방식"]["fair"], 45_000)
        self.assertAlmostEqual(methods["ROE-적정PBR 방식"]["fair"], 50_000)
        self.assertAlmostEqual(res["composite"]["low"], 36_000)
        self.assertAlmostEqual(res["composite"]["high"], 60_000)
        self.assertEqual(res["composite"]["position"], "적정 범위 내")

    def test_eps_from_net_income(self):
        res = sv.calc_valuation(self._args(
            eps=None, bps=None, net_income=400_000_000_000,
            shares_outstanding=100_000_000, target_pbr=None, required_return=None,
        ))
        self.assertAlmostEqual(res["metrics"]["eps"], 4_000)
        self.assertAlmostEqual(res["metrics"]["per"], 12.5)
        self.assertAlmostEqual(res["metrics"]["market_cap"], 5_000_000_000_000)

    def test_dividend_simulation_zero_growth(self):
        # 주가·배당 성장 0, 세금 0, 1년: 배당 100주 × 1,200원 = 120,000원
        on = sv.simulate_dividends(50_000, 1_200, 0.0, 0.0, 1, 0.0, 100, True)
        off = sv.simulate_dividends(50_000, 1_200, 0.0, 0.0, 1, 0.0, 100, False)
        self.assertAlmostEqual(on["final"]["total_assets"], 5_120_000, places=2)
        self.assertAlmostEqual(off["final"]["total_assets"], 5_120_000, places=2)
        self.assertAlmostEqual(on["final"]["shares"], 102.4, places=6)
        self.assertAlmostEqual(on["final"]["cagr_pct"], 2.4, places=6)
        # 세금 15.4% → 배당 세후 101,520원
        off_tax = sv.simulate_dividends(50_000, 1_200, 0.0, 0.0, 1, 0.154, 100, False)
        self.assertAlmostEqual(off_tax["final"]["cash"], 101_520, places=2)
        self.assertAlmostEqual(off_tax["final"]["total_assets"], 5_101_520, places=2)

    def test_dividend_growth_and_yoc(self):
        sim = sv.simulate_dividends(50_000, 1_200, 0.05, 0.03, 2, 0.0, 100, False)
        r2 = sim["rows"][2]
        self.assertAlmostEqual(r2["price"], 50_000 * 1.03 ** 2, places=6)
        self.assertAlmostEqual(r2["dps"], 1_200 * 1.05 ** 2, places=6)
        self.assertAlmostEqual(r2["yoc_pct"], 1_200 * 1.05 ** 2 / 50_000 * 100, places=6)

    def test_payout_ratio_derives_dps(self):
        res = sv.calc_valuation(self._args(dps=None, payout_ratio=0.30))
        self.assertAlmostEqual(res["metrics"]["dps"], 1_200)
        self.assertAlmostEqual(res["metrics"]["dividend_yield"], 0.024)

    def test_cli_json(self):
        out = subprocess.check_output(
            [sys.executable, os.path.join(ROOT, "stock_val_calc.py"),
             "--price", "50000", "--eps", "4000", "--bps", "30000",
             "--target-per", "12", "--dps", "1200", "--years", "2", "--json"],
            cwd=ROOT,
        )
        data = json.loads(out)
        self.assertAlmostEqual(data["metrics"]["per"], 12.5)
        self.assertIn("on", data["dividend_simulations"])


if __name__ == "__main__":
    unittest.main()

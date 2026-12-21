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
        # 총 허용 한도는 2,000만원, 현재 1,200만원, 추가 가능 800만원
        self.assertAlmostEqual(res["max_financial_income_for_dependent"], 20_000_000)
        self.assertAlmostEqual(res["financial_income_limit"]["total_limit"], 20_000_000)
        self.assertAlmostEqual(res["financial_income_limit"]["current"], 12_000_000)
        self.assertAlmostEqual(res["financial_income_limit"]["additional"], 8_000_000)
        self.assertAlmostEqual(res["financial_income_limit"]["excess"], 0)

    def test_health_financial_threshold_cliff(self):
        # 금융소득 900만(≤1,000만) → 합산 제외 → 연금 1,500만과 합쳐도 소득 1,500만 통과
        res = ph.calc_health(9_000_000, 15_000_000, 0, 0, 0, 400_000_000, "parent", False, False, False)
        self.assertTrue(res["eligible"])
        self.assertAlmostEqual(res["income_total"], 15_000_000)
        # 다른 소득 여유 500만원 < 1,000만원 → 금융소득 1,000만원까지는 미합산으로 허용
        self.assertAlmostEqual(res["max_financial_income_for_dependent"], 10_000_000)
        self.assertAlmostEqual(res["financial_income_limit"]["additional"], 1_000_000)
        self.assertAlmostEqual(res["financial_income_limit"]["excess"], 0)
        # 금융소득 1,100만(>1,000만) → 전액 합산 → 2,600만 → 탈락
        res2 = ph.calc_health(11_000_000, 15_000_000, 0, 0, 0, 400_000_000, "parent", False, False, False)
        self.assertFalse(res2["eligible"])
        self.assertAlmostEqual(res2["income_total"], 26_000_000)
        self.assertAlmostEqual(res2["financial_income_limit"]["total_limit"], 10_000_000)
        self.assertAlmostEqual(res2["financial_income_limit"]["excess"], 1_000_000)
        self.assertAlmostEqual(res2["financial_income_limit"]["additional"], 0)

    def test_health_high_property_zone(self):
        # 재산 5.5억 → 소득 1,000만원 이하 필요
        res = ph.calc_health(12_000_000, 0, 0, 0, 0, 550_000_000, "spouse", False, False, False)
        self.assertFalse(res["eligible"])
        self.assertEqual(res["status"], "bad")
        res2 = ph.calc_health(9_000_000, 0, 0, 0, 0, 550_000_000, "spouse", False, False, False)
        self.assertTrue(res2["eligible"])  # 900만 ≤ 1,000만 → 합산 제외
        self.assertEqual(res2["status"], "warn")  # 고재산 구간 → 주의
        res3 = ph.calc_health(11_000_000, 0, 0, 0, 0, 550_000_000, "spouse", False, False, False)
        self.assertFalse(res3["eligible"])  # 1,100만 > 1,000만 → 전액 합산 → 1,000만 초과
        # 보수적 가정에서도 900만은 1,000만 이하라 통과(총 허용 한도 1,000만원)
        res4 = ph.calc_health(9_000_000, 0, 0, 0, 0, 550_000_000, "spouse", False, False, True)
        self.assertTrue(res4["eligible"])
        self.assertAlmostEqual(res4["financial_income_limit"]["total_limit"], 10_000_000)
        self.assertAlmostEqual(res4["financial_income_limit"]["additional"], 1_000_000)
        # 일반 재산 구간: 연금 1,500만 + 금융 900만 → 기본(금융 미합산) 통과 / 보수적(2,400만) 탈락
        res5 = ph.calc_health(9_000_000, 15_000_000, 0, 0, 0, 400_000_000, "spouse", False, False, False)
        self.assertTrue(res5["eligible"])
        res6 = ph.calc_health(9_000_000, 15_000_000, 0, 0, 0, 400_000_000, "spouse", False, False, True)
        self.assertFalse(res6["eligible"])
        self.assertAlmostEqual(res6["financial_income_limit"]["total_limit"], 5_000_000)
        self.assertAlmostEqual(res6["financial_income_limit"]["excess"], 4_000_000)

    def test_financial_limit_required_example(self):
        # 검증 예시: 국민연금 600만 + 금융소득 1,200만 → 총 허용 1,400만, 추가 가능 200만, 초과 0
        res = ph.calc_health(12_000_000, 6_000_000, 0, 0, 0, 400_000_000, "parent", False, False, False)
        self.assertTrue(res["eligible"])
        fl = res["financial_income_limit"]
        self.assertTrue(fl["available"])
        self.assertAlmostEqual(fl["total_limit"], 14_000_000)
        self.assertAlmostEqual(fl["current"], 12_000_000)
        self.assertAlmostEqual(fl["additional"], 2_000_000)
        self.assertAlmostEqual(fl["excess"], 0)
        self.assertEqual(res["status"], "ok")

    def test_conservative_option_required_example(self):
        # 검증 예시: 국민연금 1,800만 + 금융 900만 + 보수적 합산 → 총 허용 200만, 초과 700만
        res = ph.calc_health(9_000_000, 18_000_000, 0, 0, 0, 400_000_000, "parent", False, False, True)
        self.assertFalse(res["eligible"])
        fl = res["financial_income_limit"]
        self.assertTrue(fl["conservative"])
        self.assertAlmostEqual(fl["total_limit"], 2_000_000)
        self.assertAlmostEqual(fl["current"], 9_000_000)
        self.assertAlmostEqual(fl["additional"], 0)
        self.assertAlmostEqual(fl["excess"], 7_000_000)
        self.assertIn("보수적", fl["note"])

    def test_business_failure_hides_financial_limit(self):
        # 사업자등록 + 사업소득 → 사업소득 요건 미충족 → 금융소득 허용 한도 미표시(None)
        res = ph.calc_health(6_000_000, 0, 0, 3_000_000, 0, 400_000_000, "spouse", True, False, False)
        self.assertFalse(res["eligible"])
        self.assertFalse(res["business_ok"])
        fl = res["financial_income_limit"]
        self.assertFalse(fl["available"])
        self.assertIsNone(fl["total_limit"])
        self.assertIsNone(fl["additional"])
        self.assertIsNone(fl["excess"])
        self.assertIsNone(res["max_financial_income_for_dependent"])
        self.assertIn("사업소득 요건", fl["unavailable_reason"])
        # 주택임대소득도 동일
        res2 = ph.calc_health(0, 0, 0, 0, 0, 400_000_000, "spouse", False, True, False)
        self.assertFalse(res2["financial_income_limit"]["available"])
        # 미등록 사업소득 500만원 초과도 동일
        res3 = ph.calc_health(0, 0, 0, 5_000_001, 0, 400_000_000, "spouse", False, False, False)
        self.assertFalse(res3["financial_income_limit"]["available"])

    def test_business_exception_disabled_or_veteran(self):
        # 사업자등록 + 사업소득 300만 + 장애인 → 500만원 이하 예외로 충족
        res = ph.calc_health(0, 0, 0, 3_000_000, 0, 400_000_000, "spouse", True, False, False, True)
        self.assertTrue(res["business_ok"])
        self.assertTrue(res["business_exception"])
        self.assertTrue(res["eligible"])
        self.assertEqual(res["status"], "warn")
        self.assertTrue(res["financial_income_limit"]["available"])
        # 사업소득 500만원은 충족, 501만원은 미충족
        res2 = ph.calc_health(0, 0, 0, 5_000_000, 0, 400_000_000, "spouse", True, False, False, True)
        self.assertTrue(res2["business_ok"])
        res3 = ph.calc_health(0, 0, 0, 5_000_001, 0, 400_000_000, "spouse", True, False, False, True)
        self.assertFalse(res3["business_ok"])
        # 장애인이 아니면 사업자등록자 사업소득은 1원도 불가, 미등록은 500만원 이하 허용
        res4 = ph.calc_health(0, 0, 0, 3_000_000, 0, 400_000_000, "spouse", True, False, False, False)
        self.assertFalse(res4["business_ok"])
        res5 = ph.calc_health(0, 0, 0, 5_000_000, 0, 400_000_000, "spouse", False, False, False)
        self.assertTrue(res5["business_ok"])
        res6 = ph.calc_health(0, 0, 0, 5_000_000, 0, 400_000_000, "spouse", False, False, False, True)
        self.assertTrue(res6["business_ok"])
        # 주택임대소득이 있으면 장애인 예외도 적용하지 않음(공단 실무)
        res7 = ph.calc_health(0, 0, 0, 3_000_000, 0, 400_000_000, "spouse", False, True, False, True)
        self.assertFalse(res7["business_ok"])

    def test_health_property_over_9eok(self):
        res = ph.calc_health(0, 0, 0, 0, 0, 950_000_000, "spouse", False, False, False)
        self.assertFalse(res["eligible"])
        self.assertIsNone(res["max_financial_income_for_dependent"])
        self.assertFalse(res["financial_income_limit"]["available"])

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
        # 20,160 + 144,031.5 = 164,191.5 → 10원 미만 절사 164,190원
        self.assertEqual(rp["health_premium"], 164_190)
        # 장기요양: 2026년 11월분부터 13.14% 적용, 10원 미만 절사
        # 164,190 × 0.1314 = 21,574.566 → 21,570원
        self.assertEqual(rp["ltc_premium"], 21_570)
        self.assertEqual(rp["total_month"], 185_760)
        self.assertEqual(rp["total_year"], 2_229_120)

    def test_regional_premium_income_50pct(self):
        # 공적연금 1,200만 → 50% = 600만 평가 → 소득월액 50만 → 50만 × 7.19% = 35,950원
        res = ph.calc_health(0, 12_000_000, 0, 0, 0, 0, "spouse", False, False, False)
        rp = res["regional_premium"]
        self.assertAlmostEqual(rp["assessed_income_annual"], 6_000_000, places=4)
        self.assertAlmostEqual(rp["income_monthly"], 500_000, places=4)
        self.assertAlmostEqual(rp["income_premium"], 500_000 * 0.0719, places=4)
        self.assertAlmostEqual(rp["property_premium"], 0, places=4)
        self.assertEqual(rp["health_premium"], 35_950)
        self.assertEqual(rp["ltc_premium"], 4_720)  # 35,950 × 0.1314 = 4,723.83 → 10원 미만 절사
        self.assertEqual(rp["total_month"], 40_670)

    def test_regional_premium_2026_official_examples(self):
        # 예시 1: 소득·재산 없음 → 건강보험료 20,160원, 장기요양 2,640원, 합계 22,800원
        res = ph.calc_health(0, 0, 0, 0, 0, 0, "spouse", False, False, False)
        rp = res["regional_premium"]
        self.assertEqual(rp["health_premium"], 20_160)
        self.assertEqual(rp["ltc_premium"], 2_640)
        self.assertEqual(rp["total_month"], 22_800)
        # 예시 2: 금융소득 1,200만 + 재산 과세표준 2억 → 164,740 / 21,640 / 186,380
        res2 = ph.calc_health(12_000_000, 0, 0, 0, 0, 200_000_000, "spouse", False, False, False)
        rp2 = res2["regional_premium"]
        self.assertEqual(rp2["property_grade"], 18)
        self.assertEqual(rp2["property_points"], 439)
        self.assertEqual(rp2["health_premium"], 164_740)
        self.assertEqual(rp2["ltc_premium"], 21_640)
        self.assertEqual(rp2["total_month"], 186_380)
        # 예시 3: 소득 없음 + 재산 과세표준 2억 → 113,000 / 14,840 / 127,840
        res3 = ph.calc_health(0, 0, 0, 0, 0, 200_000_000, "spouse", False, False, False)
        rp3 = res3["regional_premium"]
        self.assertEqual(rp3["health_premium"], 113_000)
        self.assertEqual(rp3["ltc_premium"], 14_840)
        self.assertEqual(rp3["total_month"], 127_840)
        # 예시 4: 사업소득 2,000만 + 공적연금 1,200만 + 재산 과세표준 3억 → 279,720 / 36,750 / 316,470
        res4 = ph.calc_health(0, 12_000_000, 0, 20_000_000, 0, 300_000_000, "spouse", False, False, False)
        rp4 = res4["regional_premium"]
        self.assertEqual(rp4["health_premium"], 279_720)
        self.assertEqual(rp4["ltc_premium"], 36_750)
        self.assertEqual(rp4["total_month"], 316_470)

    def test_regional_premium_boundaries(self):
        # 소득월액 정확히 28만원 → 하한 20,160원 적용 (280,000 × 7.19% = 20,132 < 20,160)
        res = ph.calc_health(0, 6_720_000, 0, 0, 0, 0, "spouse", False, False, False)
        rp = res["regional_premium"]
        self.assertAlmostEqual(rp["income_monthly"], 280_000, places=4)
        self.assertEqual(rp["income_premium"], 20_160)
        # 28만원 초과(280,001원) → 280,001 × 7.19% = 20,132.07 → 재산 없음 → 하한 20,160 적용
        res2 = ph.calc_health(0, 6_720_024, 0, 0, 0, 0, "spouse", False, False, False)
        self.assertEqual(res2["regional_premium"]["health_premium"], 20_160)
        # 과세표준 정확히 1억원 → 공제 후 0원 → 재산분 0
        res3 = ph.calc_health(0, 0, 0, 0, 0, 100_000_000, "spouse", False, False, False)
        self.assertEqual(res3["regional_premium"]["property_grade"], 0)
        self.assertEqual(res3["regional_premium"]["health_premium"], 20_160)
        # 1억원 + 1원 → 1등급 22점 → 재산분 4,653원
        res4 = ph.calc_health(0, 0, 0, 0, 0, 100_000_001, "spouse", False, False, False)
        self.assertEqual(res4["regional_premium"]["property_grade"], 1)
        self.assertEqual(res4["regional_premium"]["health_premium"], 24_810)  # 20,160+4,653=24,813 → 24,810

    def test_years_and_warn_status(self):
        # 2026년 확정값
        r26 = ph.load_rates(2026)
        self.assertEqual(r26["health"]["health_rate_pct"], 7.19)
        self.assertEqual(r26["health"]["ltc_rate_pct"], 0.9448)
        self.assertEqual(r26["health"]["ltc_ratio_pct"], 13.14)
        self.assertEqual(r26["health"]["point_value"], 211.5)
        self.assertEqual(r26["health"]["min_premium"], 20_160)
        self.assertEqual(r26["health"]["max_premium"], 4_591_740)
        # 2027년: 건강보험료율·부과점수당 금액 확정(동결), 장기요양 0.9994%·13.90% 의결, 상·하한 미확정
        r27 = ph.load_rates(2027)
        self.assertEqual(r27["health"]["health_rate_pct"], 7.19)
        self.assertEqual(r27["health"]["point_value"], 211.5)
        self.assertEqual(r27["health"]["ltc_rate_pct"], 0.9994)
        self.assertEqual(r27["health"]["ltc_ratio_pct"], 13.90)
        self.assertEqual(r27["health"]["item_status"]["health_rate_pct"]["status"], "confirmed")
        self.assertEqual(r27["health"]["item_status"]["ltc_rate_pct"]["status"], "decided")
        self.assertEqual(r27["health"]["item_status"]["min_premium"]["status"], "unconfirmed")
        # 2027년 계산: 소득 0, 재산 2억 → 113,000 / 15,700 (113,000 × 13.90% = 15,707 → 절사)
        res27 = ph.calc_health(0, 0, 0, 0, 0, 200_000_000, "spouse", False, False, False, False, 2027)
        self.assertEqual(res27["year"], 2027)
        self.assertEqual(res27["regional_premium"]["health_premium"], 113_000)
        self.assertEqual(res27["regional_premium"]["ltc_premium"], 15_700)
        self.assertEqual(res27["regional_premium"]["total_month"], 128_700)

    def test_couple_calculator(self):
        # 예시 1: 배우자 공적연금 2,100만(>2,000만) → 부부 동반 탈락 + 동일 세대 합산 보험료
        a = dict(public_pension=6_000_000, financial_income=9_000_000, property_tax_base=300_000_000)
        b = dict(public_pension=21_000_000, property_tax_base=200_000_000)
        res = ph.calc_health_couple(a, b)
        self.assertFalse(res["shared_income_ok"])
        self.assertFalse(res["a_eligible"])
        self.assertFalse(res["b_eligible"])
        self.assertTrue(res["both_drop"])
        self.assertIn("동반 탈락", res["shared_income_reason"])
        hp = res["household_premium"]
        # 평가소득 = 본인 300만(연금 600만×50%) + 배우자 1,050만(2,100만×50%) = 1,350만
        self.assertAlmostEqual(hp["assessed_income_annual"], 13_500_000)
        # 재산 합계 5억 → 공제 후 4억 → 31등급 757점 → 160,105.5원
        self.assertEqual(hp["property_grade"], 31)
        self.assertEqual(hp["property_points"], 757)
        # 1,125,000 × 7.19% = 80,887.5 + 160,105.5 = 240,993 → 240,990 / LTC 31,660 / 합계 272,650
        self.assertEqual(hp["health_premium"], 240_990)
        self.assertEqual(hp["ltc_premium"], 31_660)
        self.assertEqual(hp["total_month"], 272_650)
        self.assertEqual(res["actual_premium"]["total_month"], 272_650)
        self.assertEqual(res["status"], "bad")
        # 예시 2: 본인만 재산요건 미충족(재산 6억·금융 1,200만 → 소득 1,200만 > 1,000만) → 본인만 탈락
        a2 = dict(financial_income=12_000_000, property_tax_base=600_000_000)
        b2 = dict(financial_income=6_000_000, property_tax_base=200_000_000)
        res2 = ph.calc_health_couple(a2, b2)
        self.assertTrue(res2["shared_income_ok"])
        self.assertFalse(res2["a_eligible"])
        self.assertTrue(res2["b_eligible"])
        self.assertFalse(res2["both_drop"])
        self.assertEqual(res2["actual_premium"]["total_month"], res2["a"]["regional_premium"]["total_month"])
        # 본인: 12M/12×7.19%=71,900 + 6억→공제 5억 33등급 812점 171,738 = 243,638 → 243,630 / LTC 32,010 / 275,640
        self.assertEqual(res2["actual_premium"]["health_premium"], 243_630)
        self.assertEqual(res2["actual_premium"]["ltc_premium"], 32_010)
        self.assertEqual(res2["actual_premium"]["total_month"], 275_640)
        # 예시 3: 부부 모두 유지 → 전환 시 참고용 부부 합산 세대 보험료
        a3 = dict(public_pension=6_000_000, financial_income=9_000_000, property_tax_base=400_000_000)
        b3 = dict(public_pension=6_000_000, financial_income=9_000_000, property_tax_base=200_000_000)
        res3 = ph.calc_health_couple(a3, b3)
        self.assertTrue(res3["a_eligible"] and res3["b_eligible"])
        self.assertFalse(res3["any_drop"])
        self.assertEqual(res3["household_premium"]["assessed_income_annual"], 6_000_000)
        # 재산 6억 → 공제 5억 → 33등급 812점 → 171,738; 35,950 + 171,738 = 207,688 → 207,680 / LTC 27,290 / 234,970
        self.assertEqual(res3["household_premium"]["health_premium"], 207_680)
        self.assertEqual(res3["household_premium"]["ltc_premium"], 27_290)
        self.assertEqual(res3["household_premium"]["total_month"], 234_970)
        # 부부 동반 탈락은 재산요건이 아니라 소득요건 때문임을 명시
        a4 = dict(public_pension=6_000_000)
        b4 = dict(business_income=3_000_000, registered=True)
        res4 = ph.calc_health_couple(a4, b4)
        self.assertFalse(res4["shared_income_ok"])
        self.assertFalse(res4["a_eligible"] and res4["b_eligible"])

    def test_financial_reverse_calculator(self):
        # 연금 600만 + 현재 금융 1,200만 + 재산 4억, 분배율 12%, 과세비율 100%, 세율 15.4%
        res = ph.calc_financial_reverse(
            financial_income=12_000_000, public_pension=6_000_000, property_tax_base=400_000_000,
            etf_yield_pct=12, taxable_ratio_pct=100, dividend_tax_pct=15.4,
        )
        self.assertTrue(res["limit_available"])
        self.assertAlmostEqual(res["total_limit"], 14_000_000)
        self.assertAlmostEqual(res["additional"], 2_000_000)
        self.assertAlmostEqual(res["max_monthly_distribution"], 14_000_000 / 12)
        self.assertAlmostEqual(res["current_monthly_distribution"], 1_000_000)
        self.assertAlmostEqual(res["additional_investment_capacity"], 2_000_000 / 0.12)
        self.assertAlmostEqual(res["total_investment_capacity"], 14_000_000 / 0.12)
        sc = res["scenarios"]
        self.assertAlmostEqual(sc["max"]["monthly_net"], 14_000_000 / 12 * (1 - 0.154))
        self.assertTrue(sc["current"]["eligible"])
        self.assertAlmostEqual(sc["current"]["monthly_net"], 1_000_000 * 0.846)
        self.assertEqual(sc["current"]["monthly_health"], 0)
        # 과세 대상 분배금 비율 50% → 허용 분배금·투자 한도 2배
        res2 = ph.calc_financial_reverse(
            financial_income=12_000_000, public_pension=6_000_000, property_tax_base=400_000_000,
            etf_yield_pct=12, taxable_ratio_pct=50, dividend_tax_pct=15.4,
        )
        self.assertAlmostEqual(res2["max_monthly_distribution"], 14_000_000 / 0.5 / 12)
        self.assertAlmostEqual(res2["additional_investment_capacity"], 2_000_000 / (0.12 * 0.5))
        # 추가 투자 2,000만원 → 금융소득 1,440만(한도 1,400만 초과) → 지역가입자 전환·건보료 차감
        res3 = ph.calc_financial_reverse(
            financial_income=12_000_000, public_pension=6_000_000, property_tax_base=400_000_000,
            etf_yield_pct=12, taxable_ratio_pct=100, dividend_tax_pct=15.4,
            additional_invest=20_000_000,
        )
        p = res3["scenarios"]["projected"]
        self.assertFalse(p["eligible"])
        self.assertAlmostEqual(p["financial_income"], 14_400_000)
        self.assertEqual(p["monthly_health"], 280_900)  # 248,280 + 32,620
        self.assertAlmostEqual(p["monthly_net"], 1_200_000 - 184_800 - 280_900)
        # 한도 산정 불가(사업자등록+사업소득) 시
        res4 = ph.calc_financial_reverse(business_income=3_000_000, registered=True)
        self.assertFalse(res4["limit_available"])
        self.assertIsNone(res4["scenarios"])

    def test_financial_reverse_dividend_tax_uses_taxable_ratio(self):
        # 검증: 투자금 1억원, 연 분배율 12%, 과세 대상 비율 50%, 세율 15.4%
        # → 월 분배금 1,000,000 / 월 배당소득세 77,000 / 월 실수령액 923,000 / 연 실수령액 11,076,000
        res = ph.calc_financial_reverse(
            financial_income=0, property_tax_base=400_000_000,
            etf_yield_pct=12, taxable_ratio_pct=50, dividend_tax_pct=15.4,
            additional_invest=100_000_000,
        )
        p = res["scenarios"]["projected"]
        self.assertTrue(p["eligible"])
        self.assertAlmostEqual(p["financial_income"], 6_000_000)
        self.assertAlmostEqual(p["monthly_gross"], 1_000_000)
        self.assertAlmostEqual(p["monthly_taxable"], 500_000)
        self.assertAlmostEqual(p["monthly_tax"], 77_000)
        self.assertAlmostEqual(p["monthly_health"], 0)
        self.assertAlmostEqual(p["monthly_net"], 923_000)
        self.assertAlmostEqual(p["annual_net"], 11_076_000)
        # 한도 내 최대 시나리오도 과세 대상 비율 50%를 반영해 세금 계산
        mx = res["scenarios"]["max"]
        self.assertAlmostEqual(mx["monthly_gross"], res["total_limit"] / 0.5 / 12)
        self.assertAlmostEqual(mx["monthly_tax"], mx["monthly_gross"] * 0.5 * 0.154)
        self.assertTrue(mx["eligible"])  # 실제 자격 재판정 결과
        self.assertEqual(mx["monthly_health"], 0)

    def test_financial_reverse_unrecoverable_cases(self):
        # ① 국민연금 2,100만(금융소득 0) → 다른 소득만으로 소득기준 초과 → 한도 산정 불가
        res = ph.calc_financial_reverse(financial_income=0, public_pension=21_000_000, property_tax_base=400_000_000)
        self.assertFalse(res["limit_available"])
        self.assertEqual(res["recovery_status"], "unrecoverable")
        self.assertEqual(res["recovery_label"], "자격 회복 불가")
        self.assertIsNone(res["scenarios"])
        self.assertEqual(res["unavailable_code"], "other_income")
        self.assertIn("다른 소득", res["unavailable_reason"])
        self.assertIn("산정할 수 없습니다", res["unavailable_reason"])
        self.assertNotIn("0원", res["note"] or "")
        fl = res["base"]["financial_income_limit"]
        self.assertFalse(fl["available"])
        self.assertIsNone(fl["total_limit"])
        self.assertIsNone(fl["additional"])
        self.assertIsNone(fl["excess"])
        # ② 고재산 구간(5.5억)에서 다른 소득 1,200만 > 별도 소득기준 1,000만 → 자격 회복 불가
        res2 = ph.calc_financial_reverse(financial_income=0, public_pension=12_000_000, property_tax_base=550_000_000)
        self.assertFalse(res2["limit_available"])
        self.assertEqual(res2["recovery_status"], "unrecoverable")
        self.assertEqual(res2["unavailable_code"], "other_income")
        # ③ 재산 9억 초과 → 자격 회복 불가
        res3 = ph.calc_financial_reverse(property_tax_base=900_000_001)
        self.assertFalse(res3["limit_available"])
        self.assertEqual(res3["recovery_status"], "unrecoverable")
        self.assertEqual(res3["unavailable_code"], "property")
        # ④ 사업소득 탈락 → 자격 회복 불가
        res4 = ph.calc_financial_reverse(business_income=3_000_000, registered=True)
        self.assertFalse(res4["limit_available"])
        self.assertEqual(res4["recovery_status"], "unrecoverable")
        self.assertEqual(res4["unavailable_code"], "business")
        # ⑤ 경계값: 국민연금 정확히 2,000만 → 한도 산정 가능(총 허용 1,000만), 20,000,001원은 불가
        ok = ph.calc_health(0, 20_000_000, 0, 0, 0, 400_000_000, "parent", False, False, False)
        self.assertTrue(ok["eligible"])
        self.assertTrue(ok["financial_income_limit"]["available"])
        self.assertAlmostEqual(ok["financial_income_limit"]["total_limit"], 10_000_000)
        ng = ph.calc_health(0, 20_000_001, 0, 0, 0, 400_000_000, "parent", False, False, False)
        self.assertFalse(ng["financial_income_limit"]["available"])
        self.assertEqual(ng["recovery_status"], "unrecoverable")
        # ⑥ 경계값: 고재산 구간에서 다른 소득 1,000만은 가능, 10,000,001원은 불가
        h1 = ph.calc_health(0, 10_000_000, 0, 0, 0, 540_000_001, "parent", False, False, False)
        self.assertTrue(h1["eligible"])
        self.assertTrue(h1["financial_income_limit"]["available"])
        h2 = ph.calc_health(0, 10_000_001, 0, 0, 0, 900_000_000, "parent", False, False, False)
        self.assertFalse(h2["financial_income_limit"]["available"])
        self.assertEqual(h2["recovery_status"], "unrecoverable")
        # 재산 경계: 5.4억까지 일반 구간, 5.4억+1원부터 고재산 구간
        p1 = ph.calc_health(12_000_000, 0, 0, 0, 0, 540_000_000, "parent", False, False, False)
        self.assertTrue(p1["eligible"])
        self.assertFalse(p1["high_property_zone"])
        p2 = ph.calc_health(12_000_000, 0, 0, 0, 0, 540_000_001, "parent", False, False, False)
        self.assertFalse(p2["eligible"])
        self.assertTrue(p2["high_property_zone"])
        self.assertEqual(p2["recovery_status"], "recoverable")

    def test_financial_reverse_existing_income_separation(self):
        # 기존 금융소득 연 600만(예금이자), 신규 ETF 과세비율 50% → 기존 월 이자 500,000 유지
        for ratio in (50, 100):
            res = ph.calc_financial_reverse(
                financial_income=6_000_000, property_tax_base=400_000_000,
                etf_yield_pct=12, taxable_ratio_pct=ratio, dividend_tax_pct=15.4,
            )
            cur = res["scenarios"]["current"]
            self.assertAlmostEqual(cur["monthly_gross"], 500_000)
            self.assertAlmostEqual(cur["monthly_existing"], 500_000)
            self.assertAlmostEqual(cur["monthly_etf_gross"], 0)
            self.assertAlmostEqual(cur["monthly_tax"], 500_000 * 0.154)
            self.assertAlmostEqual(cur["monthly_net"], 500_000 - 77_000)
            self.assertAlmostEqual(res["current_monthly_distribution"], 500_000)
        # 추가 투자 2,000만(분배율 12%, 과세비율 50%): 신규 ETF 월 분배금 200,000, 과세분 100,000
        res = ph.calc_financial_reverse(
            financial_income=6_000_000, property_tax_base=400_000_000,
            etf_yield_pct=12, taxable_ratio_pct=50, dividend_tax_pct=15.4,
            additional_invest=20_000_000,
        )
        p = res["scenarios"]["projected"]
        self.assertAlmostEqual(p["financial_income"], 6_000_000 + 20_000_000 * 0.12 * 0.5)
        self.assertAlmostEqual(p["monthly_gross"], 500_000 + 200_000)
        self.assertAlmostEqual(p["monthly_tax"], (500_000 + 100_000) * 0.154)
        self.assertTrue(p["eligible"])
        self.assertAlmostEqual(p["monthly_net"], 700_000 - 92_400)

    def test_financial_reverse_zero_taxable_ratio(self):
        # 과세 대상 비율 0% → 0으로 나누지 않고 제한 없음으로 안전 처리
        res = ph.calc_financial_reverse(
            financial_income=0, property_tax_base=400_000_000,
            etf_yield_pct=12, taxable_ratio_pct=0, dividend_tax_pct=15.4,
            additional_invest=100_000_000,
        )
        self.assertTrue(res["limit_available"])
        self.assertTrue(res["taxable_zero"])
        self.assertTrue(res["unlimited_tax_free"])
        self.assertIsNone(res["additional_investment_capacity"])
        self.assertIsNone(res["total_investment_capacity"])
        self.assertIsNone(res["max_monthly_distribution"])
        self.assertIsNone(res["scenarios"]["max"])
        dumped = json.dumps(res, ensure_ascii=False, allow_nan=False)
        self.assertNotIn("Infinity", dumped)
        self.assertNotIn("NaN", dumped)
        p = res["scenarios"]["projected"]
        self.assertAlmostEqual(p["financial_income"], 0)
        self.assertAlmostEqual(p["monthly_gross"], 1_000_000)
        self.assertAlmostEqual(p["monthly_tax"], 0)
        self.assertAlmostEqual(p["monthly_net"], 1_000_000)
        self.assertAlmostEqual(p["annual_net"], 12_000_000)
        # r=0이어도 현재 금융소득의 월 환산은 연간 ÷ 12 유지
        res2 = ph.calc_financial_reverse(
            financial_income=6_000_000, property_tax_base=400_000_000,
            etf_yield_pct=12, taxable_ratio_pct=0, dividend_tax_pct=15.4,
        )
        cur = res2["scenarios"]["current"]
        self.assertAlmostEqual(cur["monthly_gross"], 500_000)
        self.assertAlmostEqual(cur["monthly_tax"], 500_000 * 0.154)

    def test_financial_reverse_recovery_status(self):
        # 정상: 자격 유지
        res = ph.calc_financial_reverse(financial_income=12_000_000, public_pension=6_000_000, property_tax_base=400_000_000)
        self.assertEqual(res["recovery_status"], "ok")
        self.assertEqual(res["recovery_label"], "정상")
        # 탈락(금융소득 조정 회복 가능): 금융소득 2,200만 → 전액 합산 2,200만 > 2,000만, 총 허용 2,000만
        res2 = ph.calc_financial_reverse(financial_income=22_000_000, property_tax_base=400_000_000)
        self.assertFalse(res2["base"]["eligible"])
        self.assertTrue(res2["limit_available"])
        self.assertEqual(res2["recovery_status"], "recoverable")
        self.assertIn("회복 가능", res2["recovery_label"])
        self.assertAlmostEqual(res2["total_limit"], 20_000_000)
        self.assertAlmostEqual(res2["excess"], 2_000_000)
        # 한도 내 최대 시나리오는 실제 자격 재판정 결과(유지)를 사용
        self.assertTrue(res2["scenarios"]["max"]["eligible"])
        self.assertEqual(res2["scenarios"]["max"]["monthly_health"], 0)
        # 탈락(회복 불가): 국민연금 2,100만
        res3 = ph.calc_financial_reverse(public_pension=21_000_000, property_tax_base=400_000_000)
        self.assertEqual(res3["recovery_status"], "unrecoverable")
        self.assertEqual(res3["recovery_label"], "자격 회복 불가")

    def test_ltc_premium_uses_official_rate_ratio(self):
        # 공식 보험료율(장기요양 0.9448% ÷ 건강보험 7.19%) 사용 → 반올림 13.14%와 차이 나는 지점
        rp = ph.calc_regional_premium(120_000_000, 0)  # 소득월액 1,000만 → 건강보험료 719,000
        self.assertEqual(rp["health_premium"], 719_000)
        # 719,000 × 0.9448 ÷ 7.19 = 94,480 (13.14% 적용 시 94,470)
        self.assertEqual(rp["ltc_premium"], 94_480)
        self.assertAlmostEqual(rp["ltc_effective_ratio_pct"], 0.9448 / 7.19 * 100, places=10)
        self.assertNotEqual(rp["ltc_premium"], ph.floor10(rp["health_premium"] * 0.1314))
        # 2027년: 0.9994% ÷ 7.19%
        rp27 = ph.calc_regional_premium(120_000_000, 0, ph.load_rates(2027))
        self.assertEqual(rp27["health_premium"], 719_000)
        self.assertEqual(rp27["ltc_premium"], ph.floor10(719_000 * 0.9994 / 7.19))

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

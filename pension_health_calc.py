#!/usr/bin/env python3
"""연금 세액공제 & 은퇴 후 건보료 시뮬레이터 (상한가와 무한루프, 2026년 기준).

하위 명령:
1) pension : 연금저축·IRP·ISA 만기 전환 세액공제 계산
   python3 pension_health_calc.py pension --salary 5000만원 --pension 600만원 --irp 300만원

2) health  : 피부양자 자격 체크 + 금융소득 허용 한도 + 지역가입자 예상 월 건보료
   python3 pension_health_calc.py health --financial-income 1200만원 \\
       --public-pension 600만원 --property-tax-base 4억

3) couple  : 부부 피부양자 동반 탈락 판정 + 동일 세대 지역가입자 보험료
   python3 pension_health_calc.py couple --a-public 600만원 --a-property 3억 \\
       --b-public 2100만원 --b-property 2억

4) reverse : 금융소득 역산(유지 가능 금융소득·추가 투자 가능 금액·월 분배금·실질 현금흐름)
   python3 pension_health_calc.py reverse --public-pension 600만원 --financial-income 1200만원 \\
       --property-tax-base 4억 --etf-yield 12 --taxable-ratio 100

기준 데이터는 같은 폴더의 rates-2026.json / rates-2027.json 에서 읽습니다(--year 2026|2027).
2026년 기준(기준일 2026-12-21)
- 건강보험료율 7.19%, 장기요양보험료율 0.9448%(장기요양보험료 = 건강보험료 × 0.9448% ÷ 7.19%),
  재산보험료부과점수당 금액 211.5원, 지역가입자 월 보험료 하한 20,160원 / 상한 4,591,740원
- 보험료는 건강보험료·장기요양보험료 각각 10원 미만 절사
- 피부양자: 소득 합계 연 2,000만원 이하, 재산세 과세표준 5.4억원 이하
  (5.4억 초과~9억 이하이면 소득 1,000만원 이하), 형제자매는 재산 1.8억원 이하
- 사업소득 예외: 사업자등록이 없는 경우(주택임대소득 제외), 등록 장애인,
  국가유공자·보훈보상대상자 상이자는 사업소득 연 500만원 이하이면 사업소득이 없는 것으로 봄
- 기혼 피부양자 후보는 부부 모두 소득요건 충족 필요(시행규칙 별표 1의2 제1호 라목)
- 금융소득 1,000만원 초과 시 전액 합산(이하 미합산, 시행규칙 제44조① 단서)
- 연금계좌 세액공제: 연금저축 600만원, 연금저축+IRP 합산 900만원,
  공제율 16.5%(총급여 5,500만원 이하) / 13.2%(초과) — 지방소득세 포함
- ISA 만기 전환 추가 공제: 전환금액의 10%, 최대 300만원

주의: 간이 계산용 참고 자료이며 실제 자격·보험료·세액은 국민건강보험공단·
국세청·세무 전문가 확인이 필요합니다.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

from calc_common import (
    fmt_eok,
    fmt_num,
    fmt_pct,
    fmt_won,
    parse_percent,
    parse_won,
    print_json,
    render_table,
)

_HERE = os.path.dirname(os.path.abspath(__file__))
_RATE_CACHE: dict[int, dict] = {}


def load_rates(year: int = 2026) -> dict:
    """rates-2026.json / rates-2027.json 로드."""
    year = 2027 if int(year) == 2027 else 2026
    if year not in _RATE_CACHE:
        with open(os.path.join(_HERE, f"rates-{year}.json"), encoding="utf-8") as f:
            _RATE_CACHE[year] = json.load(f)
    return _RATE_CACHE[year]


YEAR = 2026
_R26 = load_rates(2026)
_H26 = _R26["health"]
_D26 = _R26["dependent"]
_P26 = _R26["pension"]

# 2026년 기준 상수 (기존 코드 호환용)
HEALTH_RATE = _H26["health_rate_pct"] / 100.0          # 7.19%
LTC_RATE = _H26["ltc_rate_pct"] / 100.0                # 0.9448%
LTC_RATIO = _H26["ltc_ratio_pct"] / 100.0              # 13.14% (2026.11월분부터 반올림)
POINT_VALUE = _H26["point_value"]                      # 211.5
REGIONAL_MIN = _H26["min_premium"]                     # 20,160
REGIONAL_MAX = _H26["max_premium"]                     # 4,591,740
INCOME_FLOOR_MONTHLY = _H26["income_floor_monthly"]    # 280,000
PROPERTY_DEDUCTION = _H26["property_deduction"]        # 100,000,000
ROUNDING_UNIT = _H26.get("rounding_unit", 10)

# 피부양자 기준
DEPENDENT_INCOME_LIMIT = _D26["income_limit"]
DEPENDENT_INCOME_LIMIT_HIGH_PROPERTY = _D26["income_limit_high_property"]
PROPERTY_BASE_LIMIT = _D26["property_limit"]
PROPERTY_BASE_LIMIT_HIGH = _D26["property_limit_high"]
SIBLING_PROPERTY_LIMIT = _D26["sibling_property_limit"]
FINANCIAL_INCOME_THRESHOLD = _D26["financial_threshold"]
BUSINESS_EXCEPTION_LIMIT = _D26["business_exception_limit"]

# 연금계좌 세액공제
PENSION_SUB_LIMIT = _P26["sub_limit"]
PENSION_TOTAL_LIMIT = _P26["total_limit"]
PENSION_PAID_LIMIT = _P26["paid_limit"]
ISA_TRANSFER_RATE = _P26["isa_transfer_rate"]
ISA_TRANSFER_CAP = _P26["isa_transfer_cap"]
SALARY_THRESHOLD_LOW = _P26["salary_threshold_low"]
TOTAL_INCOME_THRESHOLD_LOW = _P26["total_income_threshold_low"]

PROPERTY_GRADES = [tuple(g) for g in _H26["property_grades"]]
PROPERTY_LAST_POINTS = _H26["property_last_points"]


def floor10(x: float, unit: int = 10) -> int:
    """10원 미만 절사 (국고금관리법 제47조·국민건강보험법 제107조)."""
    if x is None or not math.isfinite(x):
        return 0
    return int(math.floor((x + 1e-7) / unit) * unit)


def property_points(net_property_won: float, rates: dict | None = None):
    """재산 공제 후 금액(원) → (등급, 점수). 0 이하면 (0, 0)."""
    if net_property_won <= 0:
        return 0, 0
    if rates is None:
        grades, last_points = PROPERTY_GRADES, PROPERTY_LAST_POINTS
    else:
        h = rates["health"]
        grades = [tuple(g) for g in h["property_grades"]]
        last_points = h["property_last_points"]
    man = net_property_won / 10_000.0
    for idx, (upper_man, points) in enumerate(grades, start=1):
        if man <= upper_man:
            return idx, points
    return len(grades) + 1, last_points


# ---------------------------------------------------------------------------
# 1) 연금 세액공제
# ---------------------------------------------------------------------------
def calc_pension(
    income: float,
    income_basis: str,
    pension: float,
    irp: float,
    isa_transfer: float,
    rates: dict | None = None,
) -> dict:
    year = 2026
    if rates is None:
        P = _P26
    else:
        P = rates["pension"]
        year = int(rates.get("year", 2026))
    if income_basis == "salary":
        threshold = P["salary_threshold_low"]
        basis_label = "총급여"
    else:
        threshold = P["total_income_threshold_low"]
        basis_label = "종합소득금액"

    low_bracket = income <= threshold
    rate = (P["rate_low_pct"] if low_bracket else P["rate_high_pct"]) / 100.0
    rate_income_tax = (P["income_tax_low_pct"] if low_bracket else P["income_tax_high_pct"]) / 100.0
    rate_local = (P["local_tax_low_pct"] if low_bracket else P["local_tax_high_pct"]) / 100.0

    sub_limit = P["sub_limit"]
    total_limit = P["total_limit"]
    paid_limit = P["paid_limit"]
    isa_rate = P["isa_transfer_rate"]
    isa_cap = P["isa_transfer_cap"]

    # 연금저축 단독 600만, 연금저축+IRP 합산 900만
    pension_eligible = min(pension, sub_limit)
    combined_cap = total_limit
    base_eligible = min(pension_eligible + irp, combined_cap)
    total_paid = pension + irp
    base_excluded = max(0.0, total_paid - base_eligible)
    if pension > sub_limit and irp == 0:
        base_excluded = max(0.0, pension - sub_limit)

    # ISA 만기 전환 추가 공제 (전환금액의 10%, 최대 300만원)
    isa_extra = min(isa_transfer * isa_rate, isa_cap) if isa_transfer > 0 else 0.0
    eligible_total = base_eligible + isa_extra

    credit_total = eligible_total * rate
    credit_income_tax = eligible_total * rate_income_tax
    credit_local = eligible_total * rate_local

    max_base_credit = total_limit * rate
    max_total_credit = (total_limit + isa_cap) * rate

    return {
        "year": year,
        "income_basis": income_basis,
        "basis_label": basis_label,
        "income": income,
        "threshold": threshold,
        "low_bracket": low_bracket,
        "rate_pct": rate * 100,
        "rate_income_tax_pct": rate_income_tax * 100,
        "rate_local_pct": rate_local * 100,
        "pension": pension,
        "irp": irp,
        "isa_transfer": isa_transfer,
        "pension_eligible": pension_eligible,
        "irp_eligible": max(0.0, base_eligible - pension_eligible),
        "base_eligible": base_eligible,
        "base_excluded": base_excluded,
        "isa_extra_eligible": isa_extra,
        "eligible_total": eligible_total,
        "credit_total": credit_total,
        "credit_income_tax": credit_income_tax,
        "credit_local": credit_local,
        "max_base_credit": max_base_credit,
        "max_total_credit": max_total_credit,
        "monthly_to_fill_base": total_limit / 12.0,
        "paid_limit": paid_limit,
        "paid_remaining": max(0.0, paid_limit - total_paid),
    }


def run_pension(args) -> int:
    rates = load_rates(getattr(args, "year", 2026))
    res = calc_pension(
        args.salary, args.income_basis, args.pension, args.irp, args.isa_transfer, rates
    )
    if args.json:
        print_json({"calculator": "pension_health_calc", "mode": "pension", **res})
        return 0

    year = res["year"]
    print("=" * 78)
    print(f"연금계좌 세액공제 계산 ({year}년 귀속)  |  상한가와 무한루프")
    print("=" * 78)
    print(
        f"입력: {res['basis_label']} {fmt_won(res['income'])} → "
        f"{fmt_eok(res['threshold'])} 이하 {'적용' if res['low_bracket'] else '초과'} "
        f"→ 공제율 {res['rate_pct']:.1f}% (지방소득세 포함)"
    )
    print()

    rows = [
        ["연금저축", fmt_num(res["pension"]), fmt_num(res["pension_eligible"]), "단독 한도 600만원"],
        ["IRP·DC(퇴직연금)", fmt_num(res["irp"]), fmt_num(res["irp_eligible"]), "연금저축과 합산 900만원 한도"],
        ["ISA 만기 전환 추가", fmt_num(res["isa_transfer"]), fmt_num(res["isa_extra_eligible"]), "전환금액의 10%, 최대 300만원"],
    ]
    print("■ 납입액과 세액공제 대상 금액")
    print(render_table(["구분", "납입액(원)", "공제 대상 인정액(원)", "비고"], rows, ["left", "right", "right", "left"]))
    print()

    print("■ 세액공제 효과")
    detail = [
        ["공제 대상 합계", fmt_num(res["eligible_total"]) + "원", f"기본 {fmt_num(res['base_eligible'])}원 + ISA 전환 {fmt_num(res['isa_extra_eligible'])}원"],
        [f"소득세 공제 ({res['rate_income_tax_pct']:.0f}%)", fmt_num(res["credit_income_tax"]) + "원", ""],
        [f"지방소득세 공제 ({res['rate_local_pct']:.1f}%)", fmt_num(res["credit_local"]) + "원", ""],
        ["합계 세액공제", fmt_num(res["credit_total"]) + "원", f"= 공제 대상 × {res['rate_pct']:.1f}%"],
    ]
    print(render_table(["구분", "금액", "산식"], detail, ["left", "right", "left"]))
    print()
    print(f"  · 한도 적용 후 세액공제에서 제외된 납입액: {fmt_won(res['base_excluded'])} (과세이연 혜택은 유지)")
    print(f"  · 기본 한도(900만원)를 채우려면 월 {fmt_won(res['monthly_to_fill_base'])}씩 납입")
    print(f"  · 최대 세액공제: 기본 900만원 기준 {fmt_won(res['max_base_credit'])} / ISA 전환 300만원 포함 시 {fmt_won(res['max_total_credit'])}")
    print(f"  · 연금계좌 연간 납입 한도 1,800만원(ISA 전환금 별도)까지 남은 여력: {fmt_won(res['paid_remaining'])}")
    print("  ※ 실제 환급액은 산출세액과 다른 세액공제에 따라 달라질 수 있습니다.")
    print("  ※ 55세 이전 중도해지 시 세액공제 받은 금액과 운용수익에 16.5% 기타소득세가 부과됩니다.")
    return 0


# ---------------------------------------------------------------------------
# 2) 피부양자 자격 + 금융소득 허용 한도 + 지역가입자 건보료
# ---------------------------------------------------------------------------
def calc_regional_premium(assessed_annual: float, property_tax_base: float, rates: dict | None = None) -> dict:
    """지역가입자 건강보험료·장기요양보험료 (세대 합산 소득·재산 기준)."""
    if rates is None:
        rates = _R26
    H = rates["health"]
    prob = float(property_tax_base or 0)
    assessed = float(assessed_annual or 0)
    income_monthly = assessed / 12.0
    health_rate = H["health_rate_pct"] / 100.0
    ltc_rate_over_health = H["ltc_rate_pct"] / H["health_rate_pct"]
    min_premium = H["min_premium"]
    max_premium = H["max_premium"]
    floor_monthly = H["income_floor_monthly"]
    deduction = H["property_deduction"]
    point_value = H["point_value"]
    unit = H.get("rounding_unit", 10)

    if income_monthly <= floor_monthly:
        income_premium = float(min_premium)
        income_premium_note = f"소득월액 {floor_monthly:,}원 이하 → 소득분 하한 {min_premium:,}원"
    else:
        income_premium = income_monthly * health_rate
        income_premium_note = f"소득월액 × {H['health_rate_pct']}%"

    net_property = max(0.0, prob - deduction)
    grade, points = property_points(net_property, rates)
    property_premium = points * point_value
    health_raw = income_premium + property_premium
    health_premium = floor10(min(max(health_raw, min_premium), max_premium), unit)
    # 장기요양보험료 = 건강보험료 × 장기요양보험료율 ÷ 건강보험료율 (연도별 JSON의 공식 보험료율 사용) → 10원 미만 절사
    ltc_premium = floor10(health_premium * ltc_rate_over_health, unit)
    total_month = health_premium + ltc_premium

    return {
        "assessed_income_annual": assessed,
        "income_monthly": income_monthly,
        "income_premium": income_premium,
        "income_premium_note": income_premium_note,
        "property_tax_base": prob,
        "property_deduction": deduction,
        "net_property": net_property,
        "property_grade": grade,
        "property_points": points,
        "property_premium": property_premium,
        "health_raw": health_raw,
        "health_premium": health_premium,
        "ltc_rate_pct": H["ltc_rate_pct"],
        "ltc_ratio_pct": H["ltc_ratio_pct"],
        "ltc_effective_ratio_pct": ltc_rate_over_health * 100.0,
        "health_rate_pct": H["health_rate_pct"],
        "ltc_premium": ltc_premium,
        "total_month": total_month,
        "total_year": total_month * 12.0,
        "min_premium": min_premium,
        "max_premium": max_premium,
        "rounding_unit": unit,
    }


def calc_health(
    financial_income: float,
    public_pension: float,
    earned_income: float,
    business_income: float,
    other_income: float,
    property_tax_base: float,
    relation: str,
    registered: bool,
    rental_income: bool,
    include_financial_under_10m: bool,
    disabled_or_veteran: bool = False,
    year: int = 2026,
    rates: dict | None = None,
) -> dict:
    if rates is None:
        rates = load_rates(year)
    H = rates["health"]
    D = rates["dependent"]
    year = int(rates.get("year", year))

    financial = float(financial_income)
    public_pension = float(public_pension)
    earned = float(earned_income)
    business = float(business_income)
    other = float(other_income)
    prop = float(property_tax_base)

    # 금융소득 합산 여부: 1,000만원 이하 미합산, 초과 시 전액 합산 (시행규칙 제44조① 단서)
    if include_financial_under_10m:
        fin_included = True
        fin_reason = "보수적 합산 선택: 1,000만원 이하 금융소득도 합산"
    elif financial > D["financial_threshold"]:
        fin_included = True
        fin_reason = f"금융소득 {fmt_won(financial)} > 1,000만원 → 전액 합산"
    else:
        fin_included = False
        fin_reason = f"금융소득 {fmt_won(financial)} ≤ 1,000만원 → 합산 제외"

    financial_counted = financial if fin_included else 0.0
    other_total = public_pension + earned + business + other
    income_total = other_total + financial_counted

    checks = []

    # (1) 소득요건 2,000만원
    income_ok = income_total <= D["income_limit"]
    checks.append({
        "name": f"소득요건 (연 {D['income_limit']:,}원 이하)",
        "pass": income_ok,
        "tone": "ok" if income_ok else "bad",
        "detail": (
            f"합산 소득 {fmt_won(income_total)} " + ("≤" if income_ok else ">")
            + f" 기준 {fmt_won(D['income_limit'])}"
            + ("" if income_ok else f" ({fmt_won(income_total - D['income_limit'])} 초과)")
            + f" · 금융소득: {fin_reason}"
        ),
    })

    # (2) 사업소득 요건 (장애인·국가유공자·보훈보상대상자 예외 반영)
    business_exception = False
    if rental_income:
        business_ok = False
        business_detail = "주택임대소득 있음 → 사업소득 요건 미충족 (사업자등록 여부와 관계없이 제외; 공단 실무상 장애인·보훈대상자도 예외 없음)"
    elif business <= 0:
        business_ok = True
        business_detail = "사업소득 없음" + (" (사업자등록자로서 사업소득 없음)" if registered else "")
    elif disabled_or_veteran:
        business_exception = True
        who = "등록 장애인·국가유공자(보훈보상대상자) 상이자"
        if business <= D["business_exception_limit"]:
            business_ok = True
            business_detail = (
                f"{who} + 사업소득 {fmt_won(business)} ≤ 500만원 → 충족 "
                "(사업자등록 여부 무관, 시행규칙 별표 1의2 제1호 나목 2)~4))"
            )
        else:
            business_ok = False
            business_detail = f"{who} + 사업소득 {fmt_won(business)} > 500만원 → 미충족"
    elif registered:
        business_ok = False
        business_detail = (
            f"사업자등록자 + 사업소득 있음({fmt_won(business)}) → 요건 미충족 "
            "(연 500만원 예외는 등록 장애인·국가유공자 등만 적용)"
        )
    elif business <= D["business_exception_limit"]:
        business_ok = True
        business_detail = f"사업자 미등록 + 사업소득 {fmt_won(business)} ≤ 500만원 → 충족 (주택임대소득 없음)"
    else:
        business_ok = False
        business_detail = f"사업자 미등록 + 사업소득 {fmt_won(business)} > 500만원 → 미충족"
    checks.append({
        "name": "사업소득 요건",
        "pass": business_ok,
        "tone": ("warn" if (business_ok and business_exception) else ("ok" if business_ok else "bad")),
        "detail": business_detail,
    })

    # (3) 재산요건
    high_property_zone = False
    if relation == "sibling":
        property_ok = prop <= D["sibling_property_limit"]
        property_detail = (
            f"형제자매 재산세 과세표준 {fmt_won(prop)} "
            f"{'≤' if property_ok else '>'} 1.8억원" + ("" if property_ok else " → 재산요건 미충족")
        )
        income_threshold = D["income_limit"]
    elif prop <= D["property_limit"]:
        property_ok = True
        income_threshold = D["income_limit"]
        property_detail = f"재산세 과세표준 {fmt_won(prop)} ≤ 5.4억원"
    elif prop <= D["property_limit_high"]:
        high_property_zone = True
        income_threshold = D["income_limit_high_property"]
        property_ok = income_total <= D["income_limit_high_property"]
        property_detail = (
            f"재산세 과세표준 {fmt_won(prop)} (5.4억 초과~9억 이하) → "
            f"합산 소득 1,000만원 이하 필요 (현재 {fmt_won(income_total)}) → "
            + ("충족" if property_ok else "미충족")
        )
    else:
        property_ok = False
        income_threshold = D["income_limit_high_property"]
        property_detail = f"재산세 과세표준 {fmt_won(prop)} > 9억원 → 재산요건 미충족"
    checks.append({
        "name": "재산요건",
        "pass": property_ok,
        "tone": "ok" if property_ok else "bad",
        "detail": property_detail,
    })

    eligible = income_ok and business_ok and property_ok

    # ---------- 금융소득 허용 한도: 총 허용 / 현재 / 추가 가능 / 초과 ----------
    # 금융소득을 조정해도 자격을 회복할 수 없는 경우(사업소득 탈락, 재산 9억 초과·형제자매 1.8억 초과,
    # 다른 소득만으로 소득기준 초과)는 허용 한도를 '산정 불가'로 처리합니다.
    limit_available = True
    unavailable_reason = None
    unavailable_code = None
    unavailable_short = None
    total_limit = None
    additional = None
    excess = None
    limit_note = ""
    if not business_ok:
        limit_available = False
        unavailable_code = "business"
        unavailable_short = "사업소득 요건 미충족"
        unavailable_reason = f"사업소득 요건을 충족하지 못해 금융소득 허용 한도를 산정할 수 없습니다(자격 회복 불가). ({business_detail})"
    elif (relation == "sibling" and prop > D["sibling_property_limit"]) or (
        relation != "sibling" and prop > D["property_limit_high"]
    ):
        limit_available = False
        unavailable_code = "property"
        unavailable_short = "형제자매 재산요건 미충족" if relation == "sibling" else "재산 9억원 초과"
        unavailable_reason = f"재산요건을 충족하지 못해 금융소득 허용 한도를 산정할 수 없습니다(자격 회복 불가). ({property_detail})"
    elif other_total > income_threshold:
        limit_available = False
        unavailable_code = "other_income"
        unavailable_short = (
            "다른 소득만으로 고재산 구간 소득기준 초과" if high_property_zone else "다른 소득만으로 소득기준 초과"
        )
        threshold_label = "고재산 구간(5.4억 초과~9억 이하) 소득기준" if high_property_zone else "소득기준"
        unavailable_reason = (
            f"다른 소득({fmt_won(other_total)})만으로 이미 {threshold_label}({fmt_won(income_threshold)})을 "
            f"{fmt_won(other_total - income_threshold)} 초과해 금융소득을 조정해도 자격을 회복할 수 없습니다. "
            "금융소득 허용 한도를 산정할 수 없습니다."
        )
    else:
        T = income_threshold
        O = other_total
        if include_financial_under_10m:
            total_limit = max(0.0, T - O)
            additional = max(0.0, total_limit - financial)
            excess = max(0.0, financial - total_limit)
            limit_note = (
                "보수적 합산 선택: 금융소득 1,000만원 이하도 전액 합산해 허용 한도를 계산했습니다. "
                f"(별표 1의2 제1호 가목 기준 {fmt_won(T)} − 다른 소득 {fmt_won(O)} = {fmt_won(total_limit)})"
            )
        else:
            room = T - O
            total_limit = room if room >= D["financial_threshold"] else float(D["financial_threshold"])
            additional = max(0.0, total_limit - financial)
            excess = max(0.0, financial - total_limit)
            if room < D["financial_threshold"]:
                limit_note = (
                    "금융소득 1,000만원 이하 미합산 규정(시행규칙 제44조① 단서): "
                    f"다른 소득 여유({fmt_won(room)})가 1,000만원보다 작아도 금융소득 1,000만원까지는 "
                    "합산 제외되어 유지됩니다. 1,000만원을 1원이라도 넘으면 전액 합산되어 탈락합니다."
                )
            else:
                limit_note = (
                    "금융소득 1,000만원 초과 시 전액 합산하는 규정(시행규칙 제44조① 단서)을 반영했습니다. "
                    f"총 허용 한도 = 기준 {fmt_won(T)} − 다른 소득 {fmt_won(O)} = {fmt_won(total_limit)}."
                )

    # ---------- 지역가입자 예상 월 건보료 ----------
    ev = H.get("income_eval", {
        "public_pension": 0.5, "earned": 0.5, "business": 1.0, "other": 1.0, "financial": 1.0
    })
    assessed = (
        public_pension * ev["public_pension"]
        + earned * ev["earned"]
        + business * ev["business"]
        + other * ev["other"]
        + financial_counted * ev["financial"]
    )
    rp = calc_regional_premium(assessed, prop, rates)

    # ---------- 상태(색상) 판정 ----------
    warn_reasons = []
    status = "ok"
    if not eligible:
        status = "bad"
    else:
        if limit_available:
            if additional == 0:
                warn_reasons.append("추가 가능 금융소득이 0원(한도 소진)")
            elif total_limit and total_limit > 0 and additional <= total_limit * 0.1:
                warn_reasons.append("추가 가능 금융소득이 총 허용 한도의 10% 이하")
        if income_total >= D["income_limit"] * 0.95:
            warn_reasons.append("합산 소득이 기준의 95% 이상")
        if high_property_zone:
            warn_reasons.append("고재산 구간(5.4억 초과~9억 이하): 합산 소득 1,000만원 이하 조건 적용")
        if business_exception:
            warn_reasons.append("장애인·국가유공자 등 사업소득 500만원 예외 기준 적용")
        if warn_reasons:
            status = "warn"

    if eligible:
        verdict = (
            "피부양자 요건 충족(유지 가능) · 주의: 한도 근접/특례 적용"
            if status == "warn" else "피부양자 요건 충족(유지 가능)"
        )
        verdict_short = "⚠ 유지 가능 · 주의" if status == "warn" else "✓ 유지 가능"
    else:
        verdict = "피부양자 요건 미충족(지역가입자 전환 예상)"
        verdict_short = "✕ 탈락 · 지역가입자 전환 예상"

    # ---------- 상태 구분: 정상 / 탈락(금융소득 조정 회복 가능) / 자격 회복 불가 ----------
    if eligible:
        recovery_status = "ok"
        recovery_label = "정상(주의)" if status == "warn" else "정상"
    elif limit_available:
        recovery_status = "recoverable"
        recovery_label = "탈락(금융소득 조정 회복 가능)"
    else:
        recovery_status = "unrecoverable"
        recovery_label = "자격 회복 불가"

    return {
        "year": year,
        "relation": relation,
        "inputs": {
            "financial_income": financial,
            "public_pension": public_pension,
            "earned_income": earned,
            "business_income": business,
            "other_income": other,
            "property_tax_base": prop,
            "registered": registered,
            "rental_income": rental_income,
            "include_financial_under_10m": include_financial_under_10m,
            "disabled_or_veteran": disabled_or_veteran,
        },
        "financial_income_included": fin_included,
        "financial_income_reason": fin_reason,
        "financial_income_counted": financial_counted,
        "other_income_total": other_total,
        "income_total": income_total,
        "income_threshold_for_income_test": D["income_limit"],
        "income_threshold_applied": income_threshold,
        "income_ok": income_ok,
        "business_ok": business_ok,
        "business_exception": business_exception,
        "business_detail": business_detail,
        "property_ok": property_ok,
        "property_detail": property_detail,
        "high_property_zone": high_property_zone,
        "checks": checks,
        "eligible": eligible,
        "status": status,
        "warn_reasons": warn_reasons,
        "verdict": verdict,
        "verdict_short": verdict_short,
        "recovery_status": recovery_status,
        "recovery_label": recovery_label,
        # 금융소득 한도 (총 허용 / 현재 / 추가 가능 / 초과)
        "financial_income_limit": {
            "available": limit_available,
            "unavailable_code": unavailable_code,
            "unavailable_short": unavailable_short,
            "unavailable_reason": unavailable_reason,
            "total_limit": total_limit,
            "current": financial,
            "additional": additional,
            "excess": excess,
            "other_income": other_total,
            "income_threshold": income_threshold,
            "conservative": bool(include_financial_under_10m),
            "note": limit_note,
        },
        # 기존 키 호환: max_financial_income_for_dependent 는 '총 허용 한도'(추가 가능 금액 아님)
        "max_financial_income_for_dependent": total_limit,
        "financial_income_additional_available": additional,
        "financial_income_excess": excess,
        "regional_premium": rp,
        "rates": {
            "health_rate_pct": H["health_rate_pct"],
            "ltc_rate_pct": H["ltc_rate_pct"],
            "ltc_ratio_pct": H["ltc_ratio_pct"],
            "point_value": H["point_value"],
            "min_premium": H["min_premium"],
            "max_premium": H["max_premium"],
        },
    }


# ---------------------------------------------------------------------------
# 3) 부부 피부양자 판정 + 동일 세대 지역가입자 보험료
# ---------------------------------------------------------------------------
def _spouse_inputs(d: dict) -> dict:
    return {
        "financial_income": float(d.get("financial_income", 0) or 0),
        "public_pension": float(d.get("public_pension", 0) or 0),
        "earned_income": float(d.get("earned_income", 0) or 0),
        "business_income": float(d.get("business_income", 0) or 0),
        "other_income": float(d.get("other_income", 0) or 0),
        "property_tax_base": float(d.get("property_tax_base", 0) or 0),
        "registered": bool(d.get("registered", False)),
        "rental_income": bool(d.get("rental_income", False)),
        "disabled_or_veteran": bool(d.get("disabled_or_veteran", False)),
    }


def calc_health_couple(
    a: dict,
    b: dict,
    include_financial_under_10m: bool = False,
    year: int = 2026,
    rates: dict | None = None,
) -> dict:
    """부부 모두 같은 직장가입자의 피부양자 후보인 경우.

    시행규칙 별표 1의2 제1호 라목: 기혼자인 피부양자 후보는 부부 모두
    소득요건(가~다목: 합산소득 2,000만원 이하, 사업소득 요건)을 충족해야 함.
    재산요건은 개인별 판정.
    """
    if rates is None:
        rates = load_rates(year)
    pa, pb = _spouse_inputs(a), _spouse_inputs(b)
    A = calc_health(
        relation="parent", include_financial_under_10m=include_financial_under_10m,
        rates=rates, **pa
    )
    B = calc_health(
        relation="parent", include_financial_under_10m=include_financial_under_10m,
        rates=rates, **pb
    )

    a_income_req = A["income_ok"] and A["business_ok"]
    b_income_req = B["income_ok"] and B["business_ok"]
    shared_income_ok = a_income_req and b_income_req
    a_eligible = shared_income_ok and A["property_ok"]
    b_eligible = shared_income_ok and B["property_ok"]

    if shared_income_ok:
        shared_income_reason = "부부 모두 소득요건(소득 2,000만원 이하·사업소득 요건) 충족"
    else:
        parts = []
        if not a_income_req:
            parts.append("본인 " + ("소득 2,000만원 초과" if not A["income_ok"] else "사업소득 요건 미충족"))
        if not b_income_req:
            parts.append("배우자 " + ("소득 2,000만원 초과" if not B["income_ok"] else "사업소득 요건 미충족"))
        shared_income_reason = (
            ", ".join(parts)
            + " → 시행규칙 별표 1의2 제1호 라목에 따라 부부 동반 탈락"
        )

    if a_eligible:
        a_reason = "유지 가능"
    elif not shared_income_ok:
        a_reason = "부부 소득요건 미충족으로 동반 탈락"
    else:
        a_reason = "본인 재산요건 미충족(재산요건은 개인별 판정)"
    if b_eligible:
        b_reason = "유지 가능"
    elif not shared_income_ok:
        b_reason = "부부 소득요건 미충족으로 동반 탈락"
    else:
        b_reason = "배우자 재산요건 미충족(재산요건은 개인별 판정)"

    assessed_both = A["regional_premium"]["assessed_income_annual"] + B["regional_premium"]["assessed_income_annual"]
    property_both = pa["property_tax_base"] + pb["property_tax_base"]
    household_premium = calc_regional_premium(assessed_both, property_both, rates)

    both_drop = (not a_eligible) and (not b_eligible)
    any_drop = (not a_eligible) or (not b_eligible)
    if both_drop:
        actual_premium = household_premium
        premium_basis = "부부 모두 지역가입자로 전환 → 같은 세대 소득·재산 합산 1건 부과"
    elif not a_eligible:
        actual_premium = A["regional_premium"]
        premium_basis = "본인만 지역가입자로 전환(재산요건 미충족) → 본인 소득·재산 기준"
    elif not b_eligible:
        actual_premium = B["regional_premium"]
        premium_basis = "배우자만 지역가입자로 전환(재산요건 미충족) → 배우자 소득·재산 기준"
    else:
        actual_premium = household_premium
        premium_basis = "부부 모두 피부양자 유지 → 전환 시 참고용(부부 합산 세대 기준)"

    status = "ok"
    deal = "부부 모두 유지"
    if both_drop or not shared_income_ok:
        status = "bad"
        deal = "부부 동반 탈락 · 모두 지역가입자 전환"
    elif any_drop:
        status = "bad"
        deal = ("본인만 탈락" if not a_eligible else "배우자만 탈락") + " · 1명 지역가입자 전환"
    elif A["status"] == "warn" or B["status"] == "warn":
        status = "warn"
        deal = "부부 모두 유지 · 주의(한도 근접/특례)"

    return {
        "year": int(rates.get("year", year)),
        "conservative": bool(include_financial_under_10m),
        "a": A,
        "b": B,
        "shared_income_ok": shared_income_ok,
        "shared_income_reason": shared_income_reason,
        "a_income_req": a_income_req,
        "b_income_req": b_income_req,
        "a_eligible": a_eligible,
        "b_eligible": b_eligible,
        "a_reason": a_reason,
        "b_reason": b_reason,
        "both_drop": both_drop,
        "any_drop": any_drop,
        "actual_premium": actual_premium,
        "household_premium": household_premium,
        "premium_basis": premium_basis,
        "status": status,
        "deal": deal,
    }


# ---------------------------------------------------------------------------
# 공통 도우미: 개인·부부·역산 계산기가 같은 방식으로 calc_health 입력을 구성
# ---------------------------------------------------------------------------
def _health_kwargs(*, financial_income=0, public_pension=0, earned_income=0, business_income=0,
                   other_income=0, property_tax_base=0, relation="parent", registered=False,
                   rental_income=False, include_financial_under_10m=False,
                   disabled_or_veteran=False) -> dict:
    return {
        "financial_income": float(financial_income or 0),
        "public_pension": float(public_pension or 0),
        "earned_income": float(earned_income or 0),
        "business_income": float(business_income or 0),
        "other_income": float(other_income or 0),
        "property_tax_base": float(property_tax_base or 0),
        "relation": relation,
        "registered": bool(registered),
        "rental_income": bool(rental_income),
        "include_financial_under_10m": bool(include_financial_under_10m),
        "disabled_or_veteran": bool(disabled_or_veteran),
    }


# ---------------------------------------------------------------------------
# 4) 금융소득 역산 계산기
# ---------------------------------------------------------------------------
def calc_financial_reverse(
    financial_income: float = 0,
    public_pension: float = 0,
    earned_income: float = 0,
    business_income: float = 0,
    other_income: float = 0,
    property_tax_base: float = 0,
    relation: str = "parent",
    registered: bool = False,
    rental_income: bool = False,
    include_financial_under_10m: bool = False,
    disabled_or_veteran: bool = False,
    etf_yield_pct: float = 12.0,
    taxable_ratio_pct: float = 100.0,
    dividend_tax_pct: float = 15.4,
    additional_invest: float | None = None,
    year: int = 2026,
    rates: dict | None = None,
) -> dict:
    if rates is None:
        rates = load_rates(year)
    year = int(rates.get("year", year))
    base_kw = _health_kwargs(
        financial_income=financial_income,
        public_pension=public_pension,
        earned_income=earned_income,
        business_income=business_income,
        other_income=other_income,
        property_tax_base=property_tax_base,
        relation=relation,
        registered=registered,
        rental_income=rental_income,
        include_financial_under_10m=include_financial_under_10m,
        disabled_or_veteran=disabled_or_veteran,
    )
    base = calc_health(**base_kw, year=year, rates=rates)
    y = float(etf_yield_pct) / 100.0
    r = float(taxable_ratio_pct) / 100.0
    tax_rate = float(dividend_tax_pct) / 100.0
    fl = base["financial_income_limit"]
    taxable_zero = r == 0.0

    out = {
        "year": year,
        "base": base,
        "etf_yield_pct": float(etf_yield_pct),
        "taxable_ratio_pct": float(taxable_ratio_pct),
        "dividend_tax_pct": float(dividend_tax_pct),
        "limit_available": fl["available"],
        "unavailable_code": fl["unavailable_code"],
        "unavailable_reason": fl["unavailable_reason"],
        "total_limit": fl["total_limit"],
        "current": fl["current"],
        "additional": fl["additional"],
        "excess": fl["excess"],
        "conservative": bool(include_financial_under_10m),
        "note": fl["note"],
        "taxable_zero": taxable_zero,
        "unlimited_tax_free": bool(taxable_zero and y > 0),
        "recovery_status": base["recovery_status"],
        "recovery_label": base["recovery_label"],
        "additional_invest": additional_invest,
        "total_investment_capacity": None,
        "additional_investment_capacity": None,
        "current_investment_equivalent": None,
        "max_annual_distribution": None,
        "max_monthly_distribution": None,
        "current_monthly_distribution": None,
        "additional_monthly_distribution": None,
        "scenarios": None,
    }
    if not fl["available"]:
        return out

    # 과세 대상 분배금 비율 0%이면 0으로 나누지 않고 '제한 없음' 상태로 둡니다.
    div = y * r
    if div > 0:
        out["total_investment_capacity"] = fl["total_limit"] / div
        out["additional_investment_capacity"] = fl["additional"] / div
        out["current_investment_equivalent"] = fl["current"] / div
    if r > 0:
        out["max_annual_distribution"] = fl["total_limit"] / r
        out["max_monthly_distribution"] = out["max_annual_distribution"] / 12.0
        out["additional_monthly_distribution"] = fl["additional"] / r / 12.0
    # 기존 금융소득(예금이자·일반 배당 등)의 월 환산은 신규 ETF 과세비율 r과 무관하게 연간 ÷ 12
    out["current_monthly_distribution"] = fl["current"] / 12.0

    # 한도 내 최대 시나리오는 실제 피부양자 자격을 재판정(무조건 True로 두지 않음)
    max_base = calc_health(**dict(base_kw, financial_income=fl["total_limit"]), year=year, rates=rates)
    if base["eligible"]:
        out["recovery_status"] = "ok"
        out["recovery_label"] = "정상(주의)" if base["status"] == "warn" else "정상"
    elif max_base["eligible"]:
        out["recovery_status"] = "recoverable"
        out["recovery_label"] = "탈락(금융소득 조정 회복 가능)"
    else:
        out["recovery_status"] = "unrecoverable"
        out["recovery_label"] = "자격 회복 불가"

    def scenario(existing_annual: float, etf_gross_annual: float, health_res: dict) -> dict:
        """기존 금융소득(existing_annual)과 신규 ETF 세전 분배금(etf_gross_annual)을 분리한 월 현금흐름.

        배당소득세 = (기존 금융소득 + 신규 ETF 분배금 × 과세 대상 비율 r) × 세율.
        기존 금융소득의 월 환산은 r과 무관하게 연간 ÷ 12.
        """
        monthly_existing = existing_annual / 12.0
        monthly_etf_gross = etf_gross_annual / 12.0
        monthly_gross = monthly_existing + monthly_etf_gross
        monthly_taxable = monthly_existing + etf_gross_annual * r / 12.0
        monthly_tax = monthly_taxable * tax_rate
        eligible = bool(health_res["eligible"])
        monthly_health = 0.0 if eligible else health_res["regional_premium"]["total_month"]
        monthly_net = monthly_gross - monthly_tax - monthly_health
        return {
            "financial_income": existing_annual + etf_gross_annual * r,
            "eligible": eligible,
            "recovery_status": health_res["recovery_status"],
            "recovery_label": health_res["recovery_label"],
            "monthly_existing": monthly_existing,
            "monthly_etf_gross": monthly_etf_gross,
            "monthly_gross": monthly_gross,
            "monthly_taxable": monthly_taxable,
            "monthly_tax": monthly_tax,
            "monthly_health": monthly_health,
            "monthly_net": monthly_net,
            "annual_gross": monthly_gross * 12.0,
            "annual_tax": monthly_tax * 12.0,
            "annual_health": monthly_health * 12.0,
            "annual_net": monthly_net * 12.0,
        }

    max_sc = None
    if r > 0:
        max_sc = scenario(0.0, fl["total_limit"] / r, max_base)
        max_sc["status"] = max_base["status"]
    cur_sc = scenario(fl["current"], 0.0, base)
    cur_sc["excess"] = fl["excess"]
    cur_sc["status"] = base["status"]
    cur_sc["eligible"] = base["eligible"]

    proj_sc = None
    if additional_invest is not None and float(additional_invest) > 0:
        etf_gross_annual = float(additional_invest) * y
        projected_fin = fl["current"] + etf_gross_annual * r
        proj_base = calc_health(**dict(base_kw, financial_income=projected_fin), year=year, rates=rates)
        proj_sc = scenario(fl["current"], etf_gross_annual, proj_base)
        proj_sc["additional_invest"] = float(additional_invest)
        proj_sc["excess"] = proj_base["financial_income_limit"]["excess"]
        proj_sc["status"] = proj_base["status"]

    out["scenarios"] = {"max": max_sc, "current": cur_sc, "projected": proj_sc}
    return out


# ---------------------------------------------------------------------------
# CLI 출력
# ---------------------------------------------------------------------------
def run_health(args) -> int:
    rates = load_rates(getattr(args, "year", 2026))
    res = calc_health(
        args.financial_income,
        args.public_pension,
        args.earned_income,
        args.business_income,
        args.other_income,
        args.property_tax_base,
        args.relation,
        args.registered,
        args.rental_income,
        args.include_financial_under_10m,
        getattr(args, "disabled_or_veteran", False),
        getattr(args, "year", 2026),
        rates,
    )
    if args.json:
        print_json({"calculator": "pension_health_calc", "mode": "health", **res})
        return 0

    rp = res["regional_premium"]
    fl = res["financial_income_limit"]
    year = res["year"]
    rel_label = {
        "spouse": "배우자", "parent": "직계존속(부모)", "child": "직계비속(자녀)", "sibling": "형제자매",
    }[res["relation"]]

    print("=" * 78)
    print(f"피부양자 자격 체크 & 지역가입자 예상 건보료 ({year}년 기준)  |  상한가와 무한루프")
    print("=" * 78)
    print(f"관계: {rel_label}")
    print(f"금융소득 처리: {res['financial_income_reason']}")
    print()

    print("■ 피부양자 요건 체크")
    rows = [
        [c["name"], "충족" if c["pass"] else "미충족", c["detail"]]
        for c in res["checks"]
    ]
    print(render_table(["요건", "판정", "내용"], rows, ["left", "center", "left"]))
    print()
    print(f"  ▶ 판정: {res['verdict']}")
    if res["warn_reasons"]:
        print(f"     주의: {' / '.join(res['warn_reasons'])}")
    print()

    print("■ 금융소득 한도 (총 허용 / 현재 / 추가 가능 / 초과)")
    if not fl["available"]:
        print(f"  · {fl['unavailable_reason']}")
    else:
        limit_rows = [
            ["총 허용 한도", fmt_num(fl["total_limit"]) + "원", fmt_eok(fl["total_limit"])],
            ["현재 금융소득", fmt_num(fl["current"]) + "원", "합산" if res["financial_income_included"] else "합산 제외"],
            ["추가 가능 금액", fmt_num(fl["additional"]) + "원", fmt_eok(fl["additional"])],
            ["초과 금액", fmt_num(fl["excess"]) + "원", fmt_eok(fl["excess"])],
        ]
        print(render_table(["구분", "금액", "비고"], limit_rows, ["left", "right", "left"]))
        print(f"  · {fl['note']}")
    print()

    print("■ 지역가입자 전환 시 예상 월 건보료 (간이)")
    prem_rows = [
        ["① 연간 평가소득", fmt_num(rp["assessed_income_annual"]) + "원", "연금·근로 50% + 사업·기타·금융 100%"],
        ["② 소득월액 (① ÷ 12)", fmt_num(rp["income_monthly"]) + "원", ""],
        ["③ 소득분 보험료", fmt_num(rp["income_premium"]) + "원", rp["income_premium_note"]],
        ["④ 재산 과세표준", fmt_num(rp["property_tax_base"]) + "원", f"− {fmt_num(rp['property_deduction'])}원 공제 = {fmt_num(rp['net_property'])}원"],
        ["⑤ 재산등급·점수", f"{rp['property_grade']}등급 / {rp['property_points']}점", f"점수 × {rates['health']['point_value']}원"],
        ["⑥ 재산분 보험료", fmt_num(rp["property_premium"]) + "원", "⑤ × 점수당 금액"],
        ["⑦ 건강보험료 (③+⑥)", fmt_num(rp["health_premium"]) + "원", f"합계 {rp['health_raw']:,.1f}원 → 10원 미만 절사 · 하한 {fmt_num(rp['min_premium'])}원 / 상한 {fmt_num(rp['max_premium'])}원"],
        ["⑧ 장기요양보험료", fmt_num(rp["ltc_premium"]) + "원", f"⑦ × 장기요양보험료율 {rp['ltc_rate_pct']}% ÷ 건강보험료율 {rates['health']['health_rate_pct']}% (약 {rp['ltc_effective_ratio_pct']:.4f}%) → 10원 미만 절사"],
        ["⑨ 월 합계 (⑦+⑧)", fmt_num(rp["total_month"]) + "원", fmt_eok(rp["total_month"])],
        ["⑩ 연간 합계 (⑨ × 12)", fmt_num(rp["total_year"]) + "원", f"약 {fmt_eok(rp['total_year'])}"],
    ]
    print(render_table(["구분", "금액", "산식·비고"], prem_rows, ["left", "right", "left"]))
    print()
    if res["eligible"]:
        print("  ▶ 피부양자 자격을 유지하면 월 건보료는 0원(직장가입자 보험료에 포함)입니다.")
        print("     위 금액은 자격을 잃었을 때를 가정한 참고용 추정치입니다.")
    else:
        print("  ▶ 피부양자에서 탈락하면 위 금액이 매달 본인 부담으로 부과될 수 있습니다.")
    print()
    print("주의사항")
    print("  · 금융소득 1,000만원 이하 미합산은 시행규칙 제44조① 단서에 따른 것으로, 공단 실무·해석에")
    print("    따라 달라질 수 있습니다. 경계값은 --include-financial-under-10m 로 보수적 계산 후 공단에 확인하세요.")
    print("  · 공적연금은 피부양자 소득 판정에 100% 반영되지만, 지역보험료 소득월액에서는 50%만 반영됩니다.")
    print("  · 건강보험료·장기요양보험료는 각각 10원 미만 절사하며, 장기요양보험료는")
    print("    건강보험료 × 장기요양보험료율 0.9448% ÷ 건강보험료율 7.19%로 계산합니다(반올림 비율 13.14%).")
    print("  · 사적연금(연금저축·IRP) 수령액과 ISA 운용수익은 현행 실무상 미반영(제도 변경 논의 있음)입니다.")
    print("  · 전월세 평가액, 주택금융부채 공제, 경감·감액은 반영하지 않은 간이 계산입니다.")
    print("  · 실제 자격과 보험료는 국민건강보험공단(1577-1000)에서 확인하세요.")
    return 0


def run_couple(args) -> int:
    rates = load_rates(getattr(args, "year", 2026))
    a = {
        "financial_income": args.a_financial_income,
        "public_pension": args.a_public_pension,
        "earned_income": args.a_earned_income,
        "business_income": args.a_business_income,
        "other_income": args.a_other_income,
        "property_tax_base": args.a_property_tax_base,
        "registered": args.a_registered,
        "rental_income": args.a_rental_income,
        "disabled_or_veteran": args.a_disabled_or_veteran,
    }
    b = {
        "financial_income": args.b_financial_income,
        "public_pension": args.b_public_pension,
        "earned_income": args.b_earned_income,
        "business_income": args.b_business_income,
        "other_income": args.b_other_income,
        "property_tax_base": args.b_property_tax_base,
        "registered": args.b_registered,
        "rental_income": args.b_rental_income,
        "disabled_or_veteran": args.b_disabled_or_veteran,
    }
    res = calc_health_couple(a, b, args.include_financial_under_10m, getattr(args, "year", 2026), rates)
    if args.json:
        print_json({"calculator": "pension_health_calc", "mode": "couple", **res})
        return 0

    print("=" * 78)
    print(f"부부 피부양자 판정 & 동일 세대 지역가입자 보험료 ({res['year']}년 기준)  |  상한가와 무한루프")
    print("=" * 78)
    print(f"배우자 소득요건: {res['shared_income_reason']}")
    print(f"  · 본인: {'유지' if res['a_eligible'] else '탈락'} — {res['a_reason']}")
    print(f"  · 배우자: {'유지' if res['b_eligible'] else '탈락'} — {res['b_reason']}")
    print(f"  ▶ 판정: {res['deal']}")
    ap = res["actual_premium"]
    print(f"  보험료 기준: {res['premium_basis']}")
    print(f"  · 월 건강보험료 {fmt_num(ap['health_premium'])}원 / 장기요양보험료 {fmt_num(ap['ltc_premium'])}원 / 월 합계 {fmt_num(ap['total_month'])}원 / 연간 {fmt_num(ap['total_year'])}원")
    print()
    print("주의: 실제 자격·보험료는 국민건강보험공단(1577-1000)에서 확인하세요.")
    return 0


def run_reverse(args) -> int:
    rates = load_rates(getattr(args, "year", 2026))
    res = calc_financial_reverse(
        args.financial_income, args.public_pension, args.earned_income, args.business_income,
        args.other_income, args.property_tax_base, args.relation, args.registered,
        args.rental_income, args.include_financial_under_10m, args.disabled_or_veteran,
        args.etf_yield * 100.0, args.taxable_ratio * 100.0, args.dividend_tax * 100.0,
        args.additional_invest, getattr(args, "year", 2026), rates,
    )
    if args.json:
        print_json({"calculator": "pension_health_calc", "mode": "reverse", **res})
        return 0

    print("=" * 78)
    print(f"금융소득 역산 계산기 ({res['year']}년 기준)  |  상한가와 무한루프")
    print("=" * 78)
    if not res["limit_available"]:
        print(f"  · 상태: {res['recovery_label']} — 금융소득 허용 한도 산정 불가")
        print(f"  · {res['unavailable_reason']}")
        return 0
    print(f"  · 상태: {res['recovery_label']}")
    print(f"  · 피부양자 유지 가능 금융소득(총 허용): {fmt_num(res['total_limit'])}원")
    print(f"  · 현재 금융소득: {fmt_num(res['current'])}원 / 추가 가능 금융소득: {fmt_num(res['additional'])}원 / 초과: {fmt_num(res['excess'])}원")
    if res["taxable_zero"]:
        print("  · 추가 투자 가능 금액: 제한 없음 (과세 대상 분배금 비율 0% → 과세 대상 분배금 없음)")
        print(f"  · 월 분배금 허용 범위(세전): 제한 없음 (현재 월 {fmt_num(res['current_monthly_distribution'])}원)")
    else:
        print(f"  · 추가 투자 가능 금액: {fmt_num(res['additional_investment_capacity'])}원 (총 투자 한도 {fmt_num(res['total_investment_capacity'])}원)")
        print(f"  · 월 분배금 허용 범위(세전): 0원 ~ {fmt_num(res['max_monthly_distribution'])}원 (현재 월 {fmt_num(res['current_monthly_distribution'])}원)")
    sc = res["scenarios"]
    if sc.get("max"):
        print(f"  · 한도 내 최대 월 실질 현금흐름: {fmt_num(sc['max']['monthly_net'])}원 (연 {fmt_num(sc['max']['annual_net'])}원)")
    print(f"  · 현재 기준 월 실질 현금흐름: {fmt_num(sc['current']['monthly_net'])}원 (건보료 {fmt_num(sc['current']['monthly_health'])}원, {'유지' if sc['current']['eligible'] else '탈락'})")
    if sc.get("projected"):
        p = sc["projected"]
        print(f"  · 추가 투자 반영 시 월 실질 현금흐름: {fmt_num(p['monthly_net'])}원 (건보료 {fmt_num(p['monthly_health'])}원, {'유지' if p['eligible'] else '탈락'})")
    print()
    print("주의: 가정 기반 간이 계산이며 실제 자격·보험료는 국민건강보험공단(1577-1000)에서 확인하세요.")
    return 0


def _add_income_args(p, prefix: str, label: str):
    p.add_argument(f"--{prefix}financial-income", type=parse_won, default=0, help=f"{label} 연간 이자+배당 소득")
    p.add_argument(f"--{prefix}public-pension", type=parse_won, default=0, help=f"{label} 공적연금 연 수령액")
    p.add_argument(f"--{prefix}earned-income", type=parse_won, default=0, help=f"{label} 근로소득(총급여)")
    p.add_argument(f"--{prefix}business-income", type=parse_won, default=0, help=f"{label} 사업소득금액")
    p.add_argument(f"--{prefix}other-income", type=parse_won, default=0, help=f"{label} 기타소득금액")
    p.add_argument(f"--{prefix}property-tax-base", type=parse_won, default=0, help=f"{label} 재산세 과세표준 합계")
    p.add_argument(f"--{prefix}registered", action="store_true", help=f"{label} 사업자등록자")
    p.add_argument(f"--{prefix}rental-income", action="store_true", help=f"{label} 주택임대소득 있음")
    p.add_argument(f"--{prefix}disabled-or-veteran", action="store_true", help=f"{label} 등록 장애인 또는 국가유공자·보훈보상대상자 상이자")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="연금 세액공제 & 은퇴 후 건보료 시뮬레이터 (2026년 기준, rates-*.json 로드)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = p.add_subparsers(dest="mode", required=True)

    pp = sub.add_parser("pension", help="연금저축·IRP·ISA 전환 세액공제 계산")
    pp.add_argument("--salary", type=parse_won, default=50_000_000,
                    help="총급여(또는 종합소득금액, 원). 기본 5,000만원")
    pp.add_argument("--income-basis", choices=["salary", "total"], default="salary",
                    help="salary=총급여(기준 5,500만원) / total=종합소득금액(기준 4,500만원)")
    pp.add_argument("--pension", type=parse_won, default=6_000_000,
                    help="연금저축 연간 납입액(원). 기본 600만원")
    pp.add_argument("--irp", type=parse_won, default=3_000_000,
                    help="IRP·DC 퇴직연금 본인 추가납입액(원). 기본 300만원")
    pp.add_argument("--isa-transfer", type=parse_won, default=0,
                    help="ISA 만기 후 연금계좌로 옮긴 금액(원). 전환액의 10%(최대 300만원) 추가 공제")
    pp.add_argument("--year", type=int, choices=[2026, 2027], default=2026, help="기준 연도 (기본 2026)")
    pp.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    pp.set_defaults(func=run_pension)

    hp = sub.add_parser("health", help="피부양자 자격 체크 및 지역가입자 건보료 간이 산출")
    hp.add_argument("--financial-income", type=parse_won, default=0,
                    help="연간 이자+배당 소득(세전, 원). 합계 1,000만원 초과 시 전액 합산")
    hp.add_argument("--public-pension", type=parse_won, default=0,
                    help="국민연금 등 공적연금 연 수령액(원)")
    hp.add_argument("--earned-income", type=parse_won, default=0,
                    help="근로소득(총급여, 원)")
    hp.add_argument("--business-income", type=parse_won, default=0,
                    help="사업소득금액(필요경비 차감 후, 원)")
    hp.add_argument("--other-income", type=parse_won, default=0,
                    help="기타소득금액(원)")
    hp.add_argument("--property-tax-base", type=parse_won, default=0,
                    help="재산세 과세표준 합계(원). 공시가격·시가가 아님")
    hp.add_argument("--relation", choices=["spouse", "parent", "child", "sibling"], default="spouse",
                    help="직장가입자와의 관계 (기본 spouse)")
    hp.add_argument("--registered", action="store_true",
                    help="사업자등록자 (사업소득이 있으면 자격 미충족)")
    hp.add_argument("--rental-income", action="store_true",
                    help="주택임대소득 있음 (사업소득 요건 미충족)")
    hp.add_argument("--include-financial-under-10m", action="store_true",
                    help="1,000만원 이하 금융소득도 합산하는 보수적 가정으로 계산")
    hp.add_argument("--disabled-or-veteran", action="store_true",
                    help="등록 장애인 또는 국가유공자·보훈보상대상자 상이자 (사업소득 연 500만원 이하 예외, 사업자등록 여부 무관)")
    hp.add_argument("--year", type=int, choices=[2026, 2027], default=2026, help="기준 연도 (기본 2026)")
    hp.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    hp.set_defaults(func=run_health)

    cp = sub.add_parser("couple", help="부부 피부양자 동반 탈락 판정 및 동일 세대 지역가입자 보험료")
    _add_income_args(cp, "a-", "[본인]")
    _add_income_args(cp, "b-", "[배우자]")
    cp.add_argument("--include-financial-under-10m", action="store_true",
                    help="1,000만원 이하 금융소득도 합산하는 보수적 가정")
    cp.add_argument("--year", type=int, choices=[2026, 2027], default=2026, help="기준 연도 (기본 2026)")
    cp.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    cp.set_defaults(func=run_couple)

    rp = sub.add_parser("reverse", help="금융소득 역산: 유지 가능 금융소득·추가 투자 가능 금액·월 분배금·실질 현금흐름")
    rp.add_argument("--financial-income", type=parse_won, default=0, help="현재 연간 금융소득(이자+배당)")
    rp.add_argument("--public-pension", type=parse_won, default=0, help="공적연금 연 수령액")
    rp.add_argument("--earned-income", type=parse_won, default=0, help="근로소득(총급여)")
    rp.add_argument("--business-income", type=parse_won, default=0, help="사업소득금액")
    rp.add_argument("--other-income", type=parse_won, default=0, help="기타소득금액")
    rp.add_argument("--property-tax-base", type=parse_won, default=0, help="재산세 과세표준 합계")
    rp.add_argument("--relation", choices=["spouse", "parent", "child", "sibling"], default="parent")
    rp.add_argument("--registered", action="store_true")
    rp.add_argument("--rental-income", action="store_true")
    rp.add_argument("--include-financial-under-10m", action="store_true")
    rp.add_argument("--disabled-or-veteran", action="store_true")
    rp.add_argument("--etf-yield", type=parse_percent, default=0.12, help="ETF 예상 연 분배율 %% (기본 12)")
    rp.add_argument("--taxable-ratio", type=parse_percent, default=1.0,
                    help="분배금 중 과세 대상(금융소득) 비율 %% (기본 100)")
    rp.add_argument("--dividend-tax", type=parse_percent, default=0.154, help="분배금 세율 %% (기본 15.4)")
    rp.add_argument("--additional-invest", type=parse_won, default=None, help="추가 투자 예정 금액(원, 선택)")
    rp.add_argument("--year", type=int, choices=[2026, 2027], default=2026, help="기준 연도 (기본 2026)")
    rp.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    rp.set_defaults(func=run_reverse)

    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""연금 세액공제 & 은퇴 후 건보료 시뮬레이터 (상한가와 무한루프, 2026년 기준).

두 가지 하위 명령을 제공합니다.

1) pension : 연금저축·IRP·ISA 만기 전환 세액공제 계산
   python3 pension_health_calc.py pension --salary 5000만원 --pension 600만원 --irp 300만원

2) health : 피부양자 자격 체크 + 지역가입자 예상 월 건보료 간이 산출
   python3 pension_health_calc.py health --financial-income 1200만원 \\
       --public-pension 600만원 --property-tax-base 4억

2026년 기준(기준일 2026-12-19) 주요 수치
- 건강보험료율 7.19%, 장기요양보험료율 0.9448%, 재산보험료부과점수당 금액 211.5원
- 지역가입자 월 보험료 하한 20,160원 / 상한 4,591,740원
- 피부양자: 소득 합계 연 2,000만원 이하, 재산세 과세표준 5.4억원 이하
  (5.4억 초과~9억 이하이면 소득 1,000만원 이하), 형제자매는 재산 1.8억원 이하
- 연금계좌 세액공제: 연금저축 600만원, 연금저축+IRP 합산 900만원,
  공제율 16.5%(총급여 5,500만원 이하) / 13.2%(초과) — 지방소득세 포함
- ISA 만기 전환 추가 공제: 전환금액의 10%, 최대 300만원

주의: 간이 계산용 참고 자료이며 실제 자격·보험료·세액은 국민건강보험공단·
국세청·세무 전문가 확인이 필요합니다.
"""
from __future__ import annotations

import argparse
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

# ---------------------------------------------------------------------------
# 2026년 기준 상수
# ---------------------------------------------------------------------------
YEAR = 2026
HEALTH_RATE = 0.0719             # 건강보험료율 7.19%
LTC_RATE = 0.009448              # 장기요양보험료율 0.9448%
POINT_VALUE = 211.5              # 재산보험료부과점수당 금액(원)
REGIONAL_MIN = 20_160            # 지역가입자 월 보험료 하한(원)
REGIONAL_MAX = 4_591_740         # 지역가입자 월 보험료 상한(원)
INCOME_FLOOR_MONTHLY = 280_000   # 소득월액 28만원 이하 → 하한보험료 적용
PROPERTY_DEDUCTION = 100_000_000  # 재산 과세표준에서 1억원 공제

# 피부양자 기준
DEPENDENT_INCOME_LIMIT = 20_000_000
DEPENDENT_INCOME_LIMIT_HIGH_PROPERTY = 10_000_000
PROPERTY_BASE_LIMIT = 540_000_000
PROPERTY_BASE_LIMIT_HIGH = 900_000_000
SIBLING_PROPERTY_LIMIT = 180_000_000
FINANCIAL_INCOME_THRESHOLD = 10_000_000  # 이자·배당 합계 1,000만원 기준

# 연금계좌 세액공제
PENSION_SUB_LIMIT = 6_000_000    # 연금저축 단독 한도
PENSION_TOTAL_LIMIT = 9_000_000  # 연금저축+IRP 합산 한도
PENSION_PAID_LIMIT = 18_000_000  # 연금계좌 총 납입 한도
ISA_TRANSFER_RATE = 0.10
ISA_TRANSFER_CAP = 3_000_000
SALARY_THRESHOLD_LOW = 55_000_000
TOTAL_INCOME_THRESHOLD_LOW = 45_000_000

# 재산등급별 점수 (국민건강보험법 시행령 별표 4)
# (재산금액 상한, 만원, 점수)
PROPERTY_GRADES = [
    (450, 22), (900, 44), (1350, 66), (1800, 97), (2250, 122),
    (2700, 146), (3150, 171), (3600, 195), (4050, 219), (4500, 244),
    (5020, 268), (5590, 294), (6220, 320), (6930, 344), (7710, 365),
    (8590, 386), (9570, 412), (10700, 439), (11900, 465), (13300, 490),
    (14800, 516), (16400, 535), (18300, 559), (20400, 586), (22700, 611),
    (25300, 637), (28100, 659), (31300, 681), (34900, 706), (38800, 731),
    (43200, 757), (48100, 785), (53600, 812), (59700, 841), (66500, 881),
    (74000, 921), (82400, 961), (91800, 1001), (103000, 1041), (114000, 1091),
    (127000, 1141), (142000, 1191), (158000, 1241), (176000, 1291), (196000, 1341),
    (218000, 1391), (242000, 1451), (270000, 1511), (300000, 1571), (330000, 1641),
    (363000, 1711), (399300, 1781), (439230, 1851), (483153, 1921), (531468, 1991),
    (584615, 2061), (643077, 2131), (707385, 2201), (778124, 2271),
]
PROPERTY_LAST_POINTS = 2341  # 60등급 (778,124만원 초과)


def property_points(net_property_won: float):
    """재산 공제 후 금액(원) → (등급, 점수). 0 이하면 (0, 0)."""
    if net_property_won <= 0:
        return 0, 0
    man = net_property_won / 10_000.0
    for idx, (upper_man, points) in enumerate(PROPERTY_GRADES, start=1):
        if man <= upper_man:
            return idx, points
    return 60, PROPERTY_LAST_POINTS


# ---------------------------------------------------------------------------
# 1) 연금 세액공제
# ---------------------------------------------------------------------------
def calc_pension(
    income: float,
    income_basis: str,
    pension: float,
    irp: float,
    isa_transfer: float,
) -> dict:
    if income_basis == "salary":
        threshold = SALARY_THRESHOLD_LOW
        basis_label = "총급여"
    else:
        threshold = TOTAL_INCOME_THRESHOLD_LOW
        basis_label = "종합소득금액"

    low_bracket = income <= threshold
    rate = 0.165 if low_bracket else 0.132      # 지방소득세 포함
    rate_income_tax = 0.15 if low_bracket else 0.12
    rate_local = 0.015 if low_bracket else 0.012

    # 연금저축 단독 600만, 연금저축+IRP 합산 900만
    pension_eligible = min(pension, PENSION_SUB_LIMIT)
    combined_cap = PENSION_TOTAL_LIMIT
    base_eligible = min(pension_eligible + irp, combined_cap)
    total_paid = pension + irp
    base_excluded = max(0.0, total_paid - base_eligible)
    if pension > PENSION_SUB_LIMIT and irp == 0:
        base_excluded = max(0.0, pension - PENSION_SUB_LIMIT)

    # ISA 만기 전환 추가 공제 (전환금액의 10%, 최대 300만원)
    isa_extra = min(isa_transfer * ISA_TRANSFER_RATE, ISA_TRANSFER_CAP) if isa_transfer > 0 else 0.0
    eligible_total = base_eligible + isa_extra

    credit_total = eligible_total * rate
    credit_income_tax = eligible_total * rate_income_tax
    credit_local = eligible_total * rate_local

    max_base_credit = PENSION_TOTAL_LIMIT * rate
    max_total_credit = (PENSION_TOTAL_LIMIT + ISA_TRANSFER_CAP) * rate

    return {
        "year": YEAR,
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
        "monthly_to_fill_base": PENSION_TOTAL_LIMIT / 12.0,
        "paid_limit": PENSION_PAID_LIMIT,
        "paid_remaining": max(0.0, PENSION_PAID_LIMIT - total_paid),
    }


def run_pension(args) -> int:
    res = calc_pension(
        args.salary, args.income_basis, args.pension, args.irp, args.isa_transfer
    )
    if args.json:
        print_json({"calculator": "pension_health_calc", "mode": "pension", **res})
        return 0

    print("=" * 78)
    print(f"연금계좌 세액공제 계산 ({YEAR}년 귀속)  |  상한가와 무한루프")
    print("=" * 78)
    print(
        f"입력: {res['basis_label']} {fmt_won(res['income'])} → "
        f"{fmt_eok(res['threshold'])} 이하 {'적용' if res['low_bracket'] else '초과'} "
        f"→ 공제율 {res['rate_pct']:.1f}% (지방소득세 포함)"
    )
    print()

    rows = [
        [
            "연금저축",
            fmt_num(res["pension"]),
            fmt_num(res["pension_eligible"]),
            "단독 한도 600만원",
        ],
        [
            "IRP·DC(퇴직연금)",
            fmt_num(res["irp"]),
            fmt_num(res["irp_eligible"]),
            "연금저축과 합산 900만원 한도",
        ],
        [
            "ISA 만기 전환 추가",
            fmt_num(res["isa_transfer"]),
            fmt_num(res["isa_extra_eligible"]),
            "전환금액의 10%, 최대 300만원",
        ],
    ]
    print("■ 납입액과 세액공제 대상 금액")
    print(render_table(
        ["구분", "납입액(원)", "공제 대상 인정액(원)", "비고"],
        rows,
        ["left", "right", "right", "left"],
    ))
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
# 2) 피부양자 자격 + 지역가입자 건보료
# ---------------------------------------------------------------------------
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
) -> dict:
    # 금융소득 합산 여부: 1,000만원 이하 미합산, 초과 시 전액 합산 (시행규칙 제44조① 단서)
    if include_financial_under_10m:
        fin_included = True
        fin_reason = "보수적 가정: 1,000만원 이하도 합산"
    elif financial_income > FINANCIAL_INCOME_THRESHOLD:
        fin_included = True
        fin_reason = f"금융소득 {fmt_won(financial_income)} > 1,000만원 → 전액 합산"
    else:
        fin_included = False
        fin_reason = f"금융소득 {fmt_won(financial_income)} ≤ 1,000만원 → 합산 제외"

    financial_counted = float(financial_income) if fin_included else 0.0
    other_total = float(public_pension) + float(earned_income) + float(business_income) + float(other_income)
    income_total = other_total + financial_counted

    # ---------- 피부양자 요건 판정 ----------
    checks = []

    # (1) 소득요건 2,000만원
    income_ok = income_total <= DEPENDENT_INCOME_LIMIT
    checks.append({
        "name": "소득요건 (연 2,000만원 이하)",
        "pass": income_ok,
        "detail": f"합산 소득 {fmt_won(income_total)}",
    })

    # (2) 사업소득 요건
    if rental_income:
        business_ok = False
        business_detail = "주택임대소득 있음 → 사업소득 요건 미충족"
    elif business_income <= 0:
        business_ok = True
        business_detail = "사업소득 없음"
    elif registered:
        business_ok = False
        business_detail = "사업자등록자 + 사업소득 있음 → 요건 미충족"
    elif business_income <= 5_000_000:
        business_ok = True
        business_detail = "사업자 미등록 + 사업소득 500만원 이하 → 충족"
    else:
        business_ok = False
        business_detail = f"사업자 미등록 + 사업소득 {fmt_won(business_income)} > 500만원 → 미충족"
    checks.append({"name": "사업소득 요건", "pass": business_ok, "detail": business_detail})

    # (3) 재산요건
    prop = float(property_tax_base)
    if relation == "sibling":
        property_ok = prop <= SIBLING_PROPERTY_LIMIT
        property_detail = (
            f"형제자매 재산세 과세표준 {fmt_won(prop)} "
            f"{'≤' if property_ok else '>'} 1.8억원"
        )
        income_threshold = DEPENDENT_INCOME_LIMIT
    elif prop <= PROPERTY_BASE_LIMIT:
        property_ok = True
        income_threshold = DEPENDENT_INCOME_LIMIT
        property_detail = f"재산세 과세표준 {fmt_won(prop)} ≤ 5.4억원"
    elif prop <= PROPERTY_BASE_LIMIT_HIGH:
        income_threshold = DEPENDENT_INCOME_LIMIT_HIGH_PROPERTY
        property_ok = income_total <= DEPENDENT_INCOME_LIMIT_HIGH_PROPERTY
        property_detail = (
            f"재산세 과세표준 {fmt_won(prop)} (5.4억 초과~9억 이하) → "
            f"소득 1,000만원 이하 필요 (현재 {fmt_won(income_total)})"
        )
    else:
        property_ok = False
        income_threshold = DEPENDENT_INCOME_LIMIT_HIGH_PROPERTY
        property_detail = f"재산세 과세표준 {fmt_won(prop)} > 9억원 → 재산요건 미충족"
    checks.append({"name": "재산요건", "pass": property_ok, "detail": property_detail})

    # (4) 재산 5.4억 초과~9억 이하 구간의 '소득 1,000만원 이하' 추가 조건
    if relation != "sibling" and PROPERTY_BASE_LIMIT < prop <= PROPERTY_BASE_LIMIT_HIGH:
        income_10m_ok = income_total <= DEPENDENT_INCOME_LIMIT_HIGH_PROPERTY
        checks.append({
            "name": "고재산 구간 소득요건 (연 1,000만원 이하)",
            "pass": income_10m_ok,
            "detail": f"합산 소득 {fmt_won(income_total)}",
        })

    eligible = all(c["pass"] for c in checks)

    # ---------- 피부양자 유지 가능 금융소득 한도 ----------
    if relation == "sibling" and prop > SIBLING_PROPERTY_LIMIT:
        max_financial = None
    elif prop > PROPERTY_BASE_LIMIT_HIGH and relation != "sibling":
        max_financial = None
    else:
        T = income_threshold
        if other_total > T:
            max_financial = 0.0
        else:
            room = T - other_total
            # 금융소득 ≤1,000만원은 미합산, >1,000만원은 전액 합산
            max_financial = room if room >= FINANCIAL_INCOME_THRESHOLD else float(FINANCIAL_INCOME_THRESHOLD)

    # ---------- 지역가입자 예상 월 건보료 ----------
    # 소득월액: 연금·근로 50%, 사업·기타·이자·배당 100%
    assessed_income = (
        float(public_pension) * 0.5
        + float(earned_income) * 0.5
        + float(business_income)
        + float(other_income)
        + financial_counted
    )
    income_monthly = assessed_income / 12.0
    if income_monthly <= INCOME_FLOOR_MONTHLY:
        income_premium = float(REGIONAL_MIN)
        income_premium_note = "소득월액 28만원 이하 → 하한보험료 20,160원 적용"
    else:
        income_premium = income_monthly * HEALTH_RATE
        income_premium_note = f"소득월액 × 7.19%"

    net_property = max(0.0, prop - PROPERTY_DEDUCTION)
    grade, points = property_points(net_property)
    property_premium = points * POINT_VALUE

    health_premium = income_premium + property_premium
    if health_premium < REGIONAL_MIN:
        health_premium = float(REGIONAL_MIN)
    if health_premium > REGIONAL_MAX:
        health_premium = float(REGIONAL_MAX)
    ltc_premium = health_premium * LTC_RATE / HEALTH_RATE
    total_month = health_premium + ltc_premium

    return {
        "year": YEAR,
        "relation": relation,
        "inputs": {
            "financial_income": financial_income,
            "public_pension": public_pension,
            "earned_income": earned_income,
            "business_income": business_income,
            "other_income": other_income,
            "property_tax_base": property_tax_base,
            "registered": registered,
            "rental_income": rental_income,
            "include_financial_under_10m": include_financial_under_10m,
        },
        "financial_income_included": fin_included,
        "financial_income_reason": fin_reason,
        "financial_income_counted": financial_counted,
        "income_total": income_total,
        "income_threshold_for_income_test": DEPENDENT_INCOME_LIMIT,
        "income_threshold_applied": income_threshold,
        "checks": checks,
        "eligible": eligible,
        "verdict": "피부양자 요건 충족(유지 가능)" if eligible else "피부양자 요건 미충족(지역가입자 전환 예상)",
        "max_financial_income_for_dependent": max_financial,
        "regional_premium": {
            "assessed_income_annual": assessed_income,
            "income_monthly": income_monthly,
            "income_premium": income_premium,
            "income_premium_note": income_premium_note,
            "property_tax_base": prop,
            "property_deduction": PROPERTY_DEDUCTION,
            "net_property": net_property,
            "property_grade": grade,
            "property_points": points,
            "property_premium": property_premium,
            "health_premium": health_premium,
            "ltc_premium": ltc_premium,
            "total_month": total_month,
            "total_year": total_month * 12.0,
        },
        "rates": {
            "health_rate_pct": HEALTH_RATE * 100,
            "ltc_rate_pct": LTC_RATE * 100,
            "point_value": POINT_VALUE,
            "min_premium": REGIONAL_MIN,
            "max_premium": REGIONAL_MAX,
        },
    }


def run_health(args) -> int:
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
    )
    if args.json:
        print_json({"calculator": "pension_health_calc", "mode": "health", **res})
        return 0

    rp = res["regional_premium"]
    rel_label = {
        "spouse": "배우자", "parent": "직계존속(부모)", "child": "직계비속(자녀)", "sibling": "형제자매",
    }[res["relation"]]

    print("=" * 78)
    print(f"피부양자 자격 체크 & 지역가입자 예상 건보료 ({YEAR}년 기준)  |  상한가와 무한루프")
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
    mf = res["max_financial_income_for_dependent"]
    if mf is None:
        print("  ▶ 재산요건 때문에 소득과 무관하게 피부양자 유지가 어렵습니다.")
    else:
        print(f"  ▶ 현재 다른 소득 기준, 피부양자 유지가 가능한 금융소득(이자+배당) 한도: 약 {fmt_won(mf)}")
        print("     (금융소득 1,000만원 이하 미합산·초과 시 전액 합산 규정 반영)")
    print()

    print("■ 지역가입자 전환 시 예상 월 건보료 (간이)")
    prem_rows = [
        ["① 연간 평가소득", fmt_num(rp["assessed_income_annual"]) + "원", "연금·근로 50% + 사업·기타·금융 100%"],
        ["② 소득월액 (① ÷ 12)", fmt_num(rp["income_monthly"]) + "원", ""],
        ["③ 소득보험료", fmt_num(rp["income_premium"]) + "원", rp["income_premium_note"]],
        ["④ 재산 과세표준", fmt_num(rp["property_tax_base"]) + "원", f"− 1억원 공제 = {fmt_num(rp['net_property'])}원"],
        ["⑤ 재산등급·점수", f"{rp['property_grade']}등급 / {rp['property_points']}점", f"점수 × {POINT_VALUE}원"],
        ["⑥ 재산보험료", fmt_num(rp["property_premium"]) + "원", "⑤ × 211.5원"],
        ["⑦ 건강보험료 (③+⑥)", fmt_num(rp["health_premium"]) + "원", "하한 20,160원 / 상한 4,591,740원 적용"],
        ["⑧ 장기요양보험료", fmt_num(rp["ltc_premium"]) + "원", "⑦ × 0.9448% ÷ 7.19%"],
        ["⑨ 월 합계 (⑦+⑧)", fmt_num(rp["total_month"]) + "원", ""],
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
    print("  · 사적연금(연금저축·IRP) 수령액과 ISA 운용수익은 현행 실무상 미반영(제도 변경 논의 있음)입니다.")
    print("  · 전월세 평가액, 주택금융부채 공제, 경감·감액, 부부 동반 판정은 반영하지 않은 간이 계산입니다.")
    print("  · 실제 자격과 보험료는 국민건강보험공단(1577-1000)에서 확인하세요.")
    return 0


# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="연금 세액공제 & 은퇴 후 건보료 시뮬레이터 (2026년 기준)",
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
    hp.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    hp.set_defaults(func=run_health)

    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

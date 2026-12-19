#!/usr/bin/env python3
"""부동산 대출(DSR)·취득세 간이 계산기 (상한가와 무한루프, 2026년 기준).

두 가지 하위 명령을 제공합니다.

1) dsr : 스트레스 DSR 반영 최대 대출 가능 금액과 월 원리금 계산
   python3 realestate_calc.py dsr --income 6000만원 --rate 4.5 --years 30 \\
       --region metro --rate-type variable

2) acq-tax : 주택 수·조정대상지역·면적을 반영한 취득세 간이 계산
   python3 realestate_calc.py acq-tax --price 8억 --existing-homes 0 --area-over-85

2026년 기준(기준일 2026-12-19) 주요 수치
- DSR 규제비율: 은행 40%, 2금융권 50% (총대출 1억원 초과 차주)
- 스트레스 금리: 수도권·규제지역 주담대 3.0%p(3단계), 지방 주담대 1.5%×50%=0.75%p
  (지방 2단계 적용은 2026.12.31까지 유효, 2027.1.1~6.30 연장 예고)
  금리유형별 반영비율(30년 만기 예시): 수도권 변동 100%, 혼합(5년 고정) 80%,
  주기(5년 변동) 40%, 만기까지 고정 미적용 / 지방은 2단계 비율(변동 100%, 혼합 60%,
  주기 30%, 만기 고정 미적용)
- 취득세(지방세법 §11·§13의2): 1주택 6억 이하 1%, 6억 초과~9억 이하
  (취득가액(억)×2/3−3)%, 9억 초과 3%
  다주택 중과: 조정대상지역 2주택 8%·3주택 이상 12%, 비조정 3주택 8%·4주택 이상 12%,
  법인 12%
- 부가세목: 지방교육세는 표준세율분의 10%(중과는 0.4%), 농어촌특별세는 전용 85㎡ 초과 시
  표준세율 구간 0.2%, 8% 중과 0.6%, 12% 중과 1.0%

주의: LTV·주택가격별 대출 한도·신용대출 만기 산정·감면·일시적 2주택 요건 등은
별도 확인이 필요한 간이 계산입니다.
"""
from __future__ import annotations

import argparse
import sys
from decimal import Decimal, ROUND_HALF_UP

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

# DSR 관련
METRO_STRESS_RATE = 0.0300       # 수도권·규제지역 주담대 3.0%p
LOCAL_STRESS_RATE = 0.0150       # 지방 기본 스트레스 금리 1.5%
LOCAL_APPLY_RATIO = 0.50         # 지방 2단계 기본 적용비율 50% → 0.75%p
DEFAULT_DSR_LIMIT = 0.40         # 은행권 40%

# 금리유형별 대출유형 적용비율: (만기 대비 고정기간 비율 상한, 반영비율)
METRO_TYPE_RATIOS = {
    "mixed": [(0.30, 0.80), (0.50, 0.60), (0.70, 0.40), (float("inf"), 0.0)],
    "periodic": [(0.30, 0.40), (0.50, 0.30), (0.70, 0.20), (float("inf"), 0.0)],
}
LOCAL_TYPE_RATIOS = {
    "mixed": [(0.30, 0.60), (0.50, 0.40), (0.70, 0.20), (float("inf"), 0.0)],
    "periodic": [(0.30, 0.30), (0.50, 0.20), (0.70, 0.10), (float("inf"), 0.0)],
}

# 취득세 관련
BASIC_BRACKET_1 = 600_000_000
BASIC_BRACKET_2 = 900_000_000


def annuity_payment(principal: float, annual_rate: float, years: int) -> float:
    """원리금균등 월 상환액."""
    n = years * 12
    if n <= 0:
        return 0.0
    r = annual_rate / 12.0
    if r == 0:
        return principal / n
    return principal * r / (1.0 - (1.0 + r) ** (-n))


def max_loan_from_payment(monthly_payment: float, annual_rate: float, years: int) -> float:
    """월 상환 가능액 역산 최대 대출 원금."""
    n = years * 12
    if monthly_payment <= 0 or n <= 0:
        return 0.0
    r = annual_rate / 12.0
    if r == 0:
        return monthly_payment * n
    return monthly_payment * (1.0 - (1.0 + r) ** (-n)) / r


def stress_addon(region: str, rate_type: str, fixed_years: int, maturity: int,
                 override=None) -> float:
    """최종 적용 스트레스 가산금리(소수)."""
    if override is not None:
        return override
    if region == "none" or rate_type == "fixed":
        return 0.0
    if rate_type == "variable":
        return METRO_STRESS_RATE if region == "metro" else LOCAL_STRESS_RATE * LOCAL_APPLY_RATIO
    if maturity <= 0:
        return 0.0
    share = fixed_years / maturity
    table = METRO_TYPE_RATIOS if region == "metro" else LOCAL_TYPE_RATIOS
    for upper, ratio in table[rate_type]:
        if share < upper:
            factor = ratio
            break
    else:
        factor = 0.0
    if region == "metro":
        return METRO_STRESS_RATE * factor
    return LOCAL_STRESS_RATE * LOCAL_APPLY_RATIO * factor


def dsr_scenario(income: float, rate: float, years: int, limit: float,
                 existing_annual: float, addon: float, loan_amount=None) -> dict:
    applied_rate = rate + addon
    annual_limit = income * limit
    annual_available = max(0.0, annual_limit - existing_annual)
    monthly_available = annual_available / 12.0
    max_loan = max_loan_from_payment(monthly_available, applied_rate, years)
    monthly_repay_actual = annuity_payment(max_loan, rate, years)
    annual_repay_actual = monthly_repay_actual * 12.0
    dsr_actual = (annual_repay_actual + existing_annual) / income if income > 0 else 0.0
    monthly_repay_stress = annuity_payment(max_loan, applied_rate, years)
    dsr_stress = (monthly_repay_stress * 12.0 + existing_annual) / income if income > 0 else 0.0
    total_interest = monthly_repay_actual * years * 12.0 - max_loan

    result = {
        "addon_pct": addon * 100.0,
        "applied_rate_pct": applied_rate * 100.0,
        "annual_limit": annual_limit,
        "annual_available": annual_available,
        "monthly_available": monthly_available,
        "max_loan": max_loan,
        "monthly_repayment_actual": monthly_repay_actual,
        "annual_repayment_actual": annual_repay_actual,
        "dsr_actual": dsr_actual,
        "dsr_stress": dsr_stress,
        "total_interest": total_interest,
        "limit": limit,
    }
    if loan_amount is not None:
        m_actual = annuity_payment(loan_amount, rate, years)
        m_stress = annuity_payment(loan_amount, applied_rate, years)
        result["loan_check"] = {
            "loan_amount": loan_amount,
            "monthly_actual": m_actual,
            "annual_actual": m_actual * 12.0,
            "dsr_actual": (m_actual * 12.0 + existing_annual) / income if income > 0 else 0.0,
            "monthly_stress": m_stress,
            "annual_stress": m_stress * 12.0,
            "dsr_stress": (m_stress * 12.0 + existing_annual) / income if income > 0 else 0.0,
            "pass": ((m_stress * 12.0 + existing_annual) / income if income > 0 else 1.0) <= limit,
            "total_interest": m_actual * years * 12.0 - loan_amount,
        }
    return result


def run_dsr(args) -> int:
    if args.income <= 0:
        print("오류: --income 은 0보다 커야 합니다.", file=sys.stderr)
        return 2
    if args.years <= 0:
        print("오류: --years 는 1 이상이어야 합니다.", file=sys.stderr)
        return 2

    addon = stress_addon(
        args.region, args.rate_type, args.fixed_years, args.years, args.stress_rate
    )
    base = dsr_scenario(
        args.income, args.rate, args.years, args.dsr_limit,
        args.existing_annual_payment, addon, args.loan_amount,
    )

    region_label = {"none": "미적용", "metro": "수도권·규제지역", "local": "지방(비규제)"}[args.region]
    type_label = {"variable": "변동형", "mixed": "혼합형", "periodic": "주기형", "fixed": "만기 고정"}[args.rate_type]

    # 주요 시나리오 비교 (같은 소득·약정금리·만기 기준)
    compare_rows = []
    scenarios = [
        ("스트레스 미적용", 0.0),
        ("지방 · 변동형", stress_addon("local", "variable", 0, args.years)),
        ("수도권 · 주기형(5년 변동)", stress_addon("metro", "periodic", min(5, args.years), args.years)),
        ("수도권 · 혼합형(5년 고정)", stress_addon("metro", "mixed", min(5, args.years), args.years)),
        ("수도권 · 변동형", stress_addon("metro", "variable", 0, args.years)),
        ("만기까지 고정", 0.0),
    ]
    seen = set()
    for label, sc_addon in scenarios:
        key = round(sc_addon, 5)
        if key in seen:
            continue
        seen.add(key)
        sc = dsr_scenario(args.income, args.rate, args.years, args.dsr_limit,
                          args.existing_annual_payment, sc_addon)
        compare_rows.append([
            label,
            f"+{sc_addon * 100:.3f}%p",
            f"{(args.rate + sc_addon) * 100:.3f}%",
            fmt_num(sc["max_loan"]),
            fmt_num(sc["dsr_actual"] * 100, 2) + "%",
        ])

    payload = {
        "calculator": "realestate_calc",
        "mode": "dsr",
        "inputs": {
            "income": args.income,
            "rate_pct": args.rate * 100,
            "years": args.years,
            "dsr_limit_pct": args.dsr_limit * 100,
            "existing_annual_payment": args.existing_annual_payment,
            "region": args.region,
            "rate_type": args.rate_type,
            "fixed_years": args.fixed_years,
            "stress_rate_override_pct": args.stress_rate * 100 if args.stress_rate is not None else None,
        },
        "result": base,
    }
    if args.json:
        print_json(payload)
        return 0

    print("=" * 78)
    print("DSR(총부채원리금상환비율) 최대 대출 한도 계산  |  상한가와 무한루프")
    print("=" * 78)
    print(
        f"입력: 연소득 {fmt_won(args.income)} ({fmt_eok(args.income)}), 약정금리 {args.rate * 100:.2f}%, "
        f"만기 {args.years}년, DSR 한도 {args.dsr_limit * 100:.1f}%, "
        f"기존 연 원리금 {fmt_won(args.existing_annual_payment)}"
    )
    if args.stress_rate is not None:
        print(f"스트레스 금리: 직접 지정 +{addon * 100:.2f}%p → 심사금리 {(args.rate + addon) * 100:.2f}%")
    else:
        print(
            f"스트레스 금리: {region_label} · {type_label}"
            + (f"(고정 {args.fixed_years}년)" if args.rate_type in ("mixed", "periodic") else "")
            + f" → +{addon * 100:.2f}%p → 심사금리 {(args.rate + addon) * 100:.2f}%"
        )
    print()

    print("■ 최대 대출 가능 금액 (DSR 기준)")
    rows = [
        ["연간 원리금 상환 한도 (소득 × DSR)", fmt_num(base["annual_limit"]) + "원", f"{fmt_eok(base['annual_limit'])}"],
        ["기존 대출 연 원리금", fmt_num(args.existing_annual_payment) + "원", ""],
        ["신규 대출 연 상환 여력", fmt_num(base["annual_available"]) + "원", ""],
        ["월 상환 여력", fmt_num(base["monthly_available"]) + "원", ""],
        ["심사 적용금리 (약정 + 스트레스)", f"{base['applied_rate_pct']:.2f}%", f"약정 {args.rate * 100:.2f}% + {addon * 100:.2f}%p"],
        ["최대 대출 가능 금액", fmt_num(base["max_loan"]) + "원", f"약 {fmt_eok(base['max_loan'])}"],
        ["해당 대출의 실제 월 원리금 (약정금리)", fmt_num(base["monthly_repayment_actual"]) + "원", "원리금균등"],
        ["실제 DSR (약정금리 기준)", f"{base['dsr_actual'] * 100:.2f}%", f"한도 {args.dsr_limit * 100:.1f}% 이내"],
        ["심사 DSR (스트레스 금리 기준)", f"{base['dsr_stress'] * 100:.2f}%", "한도에 딱 맞게 산출"],
        ["만기까지 총 이자 (약정금리)", fmt_num(base["total_interest"]) + "원", f"약 {fmt_eok(base['total_interest'])}"],
    ]
    print(render_table(["구분", "금액·비율", "비고"], rows, ["left", "right", "left"]))
    print()

    if args.loan_amount is not None and "loan_check" in base:
        lc = base["loan_check"]
        print(f"■ 입력한 대출금 {fmt_won(args.loan_amount)} ({fmt_eok(args.loan_amount)})의 DSR 판정")
        lrows = [
            ["약정금리 기준", f"{args.rate * 100:.2f}%", fmt_num(lc["monthly_actual"]) + "원",
             fmt_num(lc["annual_actual"]) + "원", f"{lc['dsr_actual'] * 100:.2f}%", "-"],
            ["스트레스 심사금리 기준", f"{(args.rate + addon) * 100:.2f}%", fmt_num(lc["monthly_stress"]) + "원",
             fmt_num(lc["annual_stress"]) + "원", f"{lc['dsr_stress'] * 100:.2f}%",
             "한도 이내(가능)" if lc["pass"] else "한도 초과(불가)"],
        ]
        print(render_table(
            ["구분", "적용금리", "월 원리금", "연 원리금", "DSR", "판정"],
            lrows, ["left", "right", "right", "right", "right", "center"],
        ))
        print(f"  → 만기까지 총 이자(약정금리): {fmt_won(lc['total_interest'])}")
        if not lc["pass"]:
            print(
                f"  → 한도 내로 들이려면 약 {fmt_eok(args.loan_amount - base['max_loan'])} 줄이거나 "
                f"만기 연장·금리유형(고정) 변경을 검토해야 합니다."
            )
        print()

    print(f"■ 주요 시나리오별 최대 대출 한도 비교 (연소득 {fmt_eok(args.income)}, 약정 {args.rate * 100:.2f}%, {args.years}년)")
    print(render_table(
        ["시나리오", "스트레스 가산", "심사금리", "최대 대출(원)", "실제 DSR"],
        compare_rows, ["left", "right", "right", "right", "right"],
    ))
    print()
    print("가정·주의")
    print("  · DSR = (신규 대출 연 원리금 + 기존 대출 연 원리금) ÷ 연소득. 원리금균등·거치 없는 상환 가정.")
    print("  · 스트레스 금리는 대출 한도 심사에만 쓰이며 실제 납부 이자에는 붙지 않습니다.")
    print("  · 2026-12 기준: 수도권·규제지역 주담대 3.0%p(3단계), 지방 주담대 0.75%p(2단계, 2026.12.31까지;")
    print("    2027.1.1~6.30 연장 예고). 금리유형별 반영비율은 30년 만기·5년 고정/주기 예시입니다.")
    print("  · LTV, 주택가격별 대출 한도(수도권 6억·4억·2억원 등), 은행 자체 심사, 신용대출 만기 산정은 미반영.")
    return 0


# ---------------------------------------------------------------------------
# 취득세
# ---------------------------------------------------------------------------
def basic_acq_rate_pct(price: float) -> float:
    """1~3% 표준세율(퍼센트, 소수점 넷째자리까지)."""
    if price <= BASIC_BRACKET_1:
        return 1.0
    if price <= BASIC_BRACKET_2:
        eok = price / 100_000_000.0
        raw = eok * 2.0 / 3.0 - 3.0
        return float(Decimal(str(raw)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
    return 3.0


def acq_rate_and_kind(price: float, homes_after: int, adjust: bool,
                      corporate: bool, temporary_2: bool) -> tuple:
    """(취득세율 %, 구분: basic|mid8|high12, 설명)."""
    if corporate:
        return 12.0, "high12", "법인 주택 취득(주택 수 무관 12%)"
    base = basic_acq_rate_pct(price)
    if homes_after <= 1:
        return base, "basic", "1세대 1주택 기본세율(1~3%)"
    if temporary_2 and homes_after == 2:
        return base, "basic", "일시적 2주택(기한 내 종전주택 처분 시 기본세율)"
    if homes_after == 2:
        if adjust:
            return 8.0, "mid8", "조정대상지역 1세대 2주택 중과 8%"
        return base, "basic", "비조정대상지역 1세대 2주택 기본세율(1~3%)"
    if homes_after == 3:
        if adjust:
            return 12.0, "high12", "조정대상지역 1세대 3주택 이상 중과 12%"
        return 8.0, "mid8", "비조정대상지역 1세대 3주택 중과 8%"
    return 12.0, "high12", "1세대 4주택 이상 중과 12%"


def calc_acq(price: float, homes_after: int, adjust: bool, corporate: bool,
             temporary_2: bool, area_over_85: bool) -> dict:
    rate, kind, desc = acq_rate_and_kind(price, homes_after, adjust, corporate, temporary_2)
    if kind == "basic":
        edu_pct = rate * 0.10
        farm_pct = 0.2 if area_over_85 else 0.0
    elif kind == "mid8":
        edu_pct = 0.4
        farm_pct = 0.6 if area_over_85 else 0.0
    else:  # high12
        edu_pct = 0.4
        farm_pct = 1.0 if area_over_85 else 0.0

    acq_tax = price * rate / 100.0
    edu_tax = price * edu_pct / 100.0
    farm_tax = price * farm_pct / 100.0
    total = acq_tax + edu_tax + farm_tax
    total_pct = rate + edu_pct + farm_pct
    return {
        "price": price,
        "homes_after": homes_after,
        "adjust": adjust,
        "corporate": corporate,
        "temporary_2": temporary_2,
        "area_over_85": area_over_85,
        "rate_pct": rate,
        "kind": kind,
        "description": desc,
        "edu_rate_pct": edu_pct,
        "farm_rate_pct": farm_pct,
        "acq_tax": acq_tax,
        "edu_tax": edu_tax,
        "farm_tax": farm_tax,
        "total": total,
        "total_rate_pct": total_pct,
    }


def run_acq(args) -> int:
    if args.price <= 0:
        print("오류: --price 는 0보다 커야 합니다.", file=sys.stderr)
        return 2
    if args.existing_homes < 0:
        print("오류: --existing-homes 는 0 이상이어야 합니다.", file=sys.stderr)
        return 2
    homes_after = args.existing_homes + 1

    res = calc_acq(
        args.price, homes_after, args.adjust, args.corporate,
        args.temporary_2, args.area_over_85,
    )

    compare_specs = [
        ("1주택 (무주택→1주택)", 1, False, False, False),
        ("2주택 · 비조정", 2, False, False, False),
        ("2주택 · 조정대상", 2, True, False, False),
        ("3주택 · 비조정", 3, False, False, False),
        ("3주택 · 조정대상", 3, True, False, False),
        ("4주택 이상", 4, False, False, False),
        ("법인", 1, False, True, False),
    ]
    compare = []
    for label, h, adj, corp, temp in compare_specs:
        c = calc_acq(args.price, h, adj, corp, temp, args.area_over_85)
        compare.append({
            "label": label,
            "rate_pct": c["rate_pct"],
            "acq_tax": c["acq_tax"],
            "edu_tax": c["edu_tax"],
            "farm_tax": c["farm_tax"],
            "total": c["total"],
            "total_rate_pct": c["total_rate_pct"],
        })

    payload = {
        "calculator": "realestate_calc",
        "mode": "acq-tax",
        "result": res,
        "comparison": compare,
    }
    if args.json:
        print_json(payload)
        return 0

    print("=" * 78)
    print("주택 취득세 간이 계산기 (2026년 기준)  |  상한가와 무한루프")
    print("=" * 78)
    print(
        f"입력: 매수가 {fmt_won(args.price)} ({fmt_eok(args.price)}), "
        f"취득 후 {homes_after}주택(보유 {args.existing_homes}채), "
        f"{'조정대상지역' if args.adjust else '비조정대상지역'}, "
        f"전용 {'85㎡ 초과(농특세 대상)' if args.area_over_85 else '85㎡ 이하(농특세 비과세)'}"
        + (", 법인" if args.corporate else "")
        + (", 일시적 2주택" if args.temporary_2 else "")
    )
    print(f"적용: {res['description']}")
    print()
    print("■ 예상 취득세")
    rows = [
        ["취득세", f"{res['rate_pct']:.4f}%".replace(".0000%", "%"), fmt_num(res["acq_tax"]) + "원", fmt_eok(res["acq_tax"])],
        ["지방교육세", f"{res['edu_rate_pct']:.4f}%".replace(".0000%", "%"), fmt_num(res["edu_tax"]) + "원", fmt_eok(res["edu_tax"])],
        ["농어촌특별세", (f"{res['farm_rate_pct']:.1f}%" if res["farm_rate_pct"] > 0 else "비과세"),
         fmt_num(res["farm_tax"]) + "원" if res["farm_tax"] > 0 else "0원", fmt_eok(res["farm_tax"])],
        ["합계", f"{res['total_rate_pct']:.4f}%".replace(".0000%", "%"), fmt_num(res["total"]) + "원", fmt_eok(res["total"])],
    ]
    print(render_table(["세목", "세율", "세액", "요약"], rows, ["left", "right", "right", "right"]))
    print()
    print("  ※ 신고·납부 기한: 취득일부터 60일 이내 (상속은 6개월 이내 등 별도)")
    print("  ※ 지방교육세: 표준세율 구간은 취득세율의 10%, 중과 구간은 0.4%")
    print("  ※ 농어촌특별세: 전용 85㎡ 초과 시 표준 0.2% / 8% 중과 0.6% / 12% 중과 1.0%")
    print()

    print(f"■ 주택 수·지역별 취득세 비교 (매수가 {fmt_eok(args.price)}, 전용 {'85㎡ 초과' if args.area_over_85 else '85㎡ 이하'})")
    crows = []
    for c in compare:
        marker = ""
        if (c["label"].startswith(f"{homes_after}주택") or (homes_after == 1 and c["label"].startswith("1주택"))
                or (homes_after >= 4 and c["label"] == "4주택 이상") or (args.corporate and c["label"] == "법인")):
            if (args.adjust and "조정대상" in c["label"]) or (not args.adjust and "비조정" in c["label"]) \
                    or homes_after == 1 or homes_after >= 4 or args.corporate:
                marker = " ★"
        crows.append([
            c["label"] + marker,
            f"{c['rate_pct']:.4f}%".replace(".0000%", "%"),
            fmt_num(c["acq_tax"]),
            fmt_num(c["edu_tax"]),
            fmt_num(c["farm_tax"]),
            fmt_num(c["total"]),
            f"{c['total_rate_pct']:.2f}%",
        ])
    print(render_table(
        ["구분", "취득세율", "취득세(원)", "지방교육세(원)", "농특세(원)", "총액(원)", "총부담률"],
        crows, ["left", "right", "right", "right", "right", "right", "right"],
    ))
    print("  ★ = 현재 입력 조건과 같은 구분 (일시적 2주택·법인은 별도 표기)")
    print()
    print("가정·주의")
    print("  · 1세대 1주택 6억 초과~9억 이하 세율 = (취득가액(억)×2/3−3)%, 소수점 넷째자리까지.")
    print("  · 다주택 중과는 조정대상지역 2주택 8%·3주택 이상 12%, 비조정 3주택 8%·4주택 이상 12%, 법인 12%.")
    print("  · 조정대상지역은 2025.10.16부터 서울 전역·경기 12개 지역 등이 다시 지정되어 있습니다.")
    print("  · 일시적 2주택은 3년(둘 다 조정대상지역이면 2년) 내 종전주택 처분 시 중과 배제(2026.10.1 이후 취득분 기준).")
    print("  · 주택 수 제외(상속 5년 내·저가주택·농어촌주택 등), 감면, 고급주택 중과, 증여·상속 취득세는 미반영.")
    return 0


# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="부동산 대출(DSR)·취득세 간이 계산기 (2026년 기준)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = p.add_subparsers(dest="mode", required=True)

    dp = sub.add_parser("dsr", help="스트레스 DSR 반영 최대 대출 한도 계산")
    dp.add_argument("--income", type=parse_won, default=60_000_000,
                    help="연소득(원). 기본 6,000만원")
    dp.add_argument("--rate", type=parse_percent, default=0.045,
                    help="약정 대출금리 %% (기본 4.5)")
    dp.add_argument("--years", type=int, default=30, help="만기(년) (기본 30)")
    dp.add_argument("--dsr-limit", type=parse_percent, default=DEFAULT_DSR_LIMIT,
                    help="DSR 한도 %% (은행 40, 2금융 50). 기본 40")
    dp.add_argument("--existing-annual-payment", type=parse_won, default=0,
                    help="기존 대출의 연간 원리금 상환액(원)")
    dp.add_argument("--loan-amount", type=parse_won, default=None,
                    help="특정 대출금액(원)을 입력하면 그 대출의 DSR도 판정")
    dp.add_argument("--region", choices=["none", "metro", "local"], default="none",
                    help="none=스트레스 미적용, metro=수도권·규제지역(3.0%%p), local=지방(0.75%%p)")
    dp.add_argument("--rate-type", choices=["variable", "mixed", "periodic", "fixed"], default="variable",
                    help="variable=변동형, mixed=혼합형, periodic=주기형, fixed=만기까지 고정")
    dp.add_argument("--fixed-years", type=int, default=0,
                    help="혼합형의 고정금리 기간 또는 주기형의 금리변동주기(년)")
    dp.add_argument("--stress-rate", type=parse_percent, default=None,
                    help="스트레스 가산금리 %%p 를 직접 지정(예: 1.8). 지정 시 --region 계산보다 우선")
    dp.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    dp.set_defaults(func=run_dsr)

    ap = sub.add_parser("acq-tax", help="주택 취득세 간이 계산")
    ap.add_argument("--price", type=parse_won, required=True,
                    help="취득가액(매수가, 원). '8억', '850000000' 형식 가능")
    ap.add_argument("--existing-homes", type=int, default=0,
                    help="취득 전 보유 주택 수 (0이면 무주택→1주택). 기본 0")
    ap.add_argument("--adjust", action="store_true", help="조정대상지역 여부")
    ap.add_argument("--corporate", action="store_true", help="법인 취득(12%)")
    ap.add_argument("--temporary-2", action="store_true",
                    help="일시적 2주택(기한 내 종전주택 처분 시 중과 배제)")
    ap.add_argument("--area-over-85", action="store_true",
                    help="전용면적 85㎡ 초과(농어촌특별세 대상)")
    ap.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    ap.set_defaults(func=run_acq)

    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

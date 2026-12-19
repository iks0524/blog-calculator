#!/usr/bin/env python3
"""커버드콜 ETF 복리·분배금 시뮬레이터 (상한가와 무한루프).

입력한 초기 투자금·월 추가 납입액·가격 성장률·연 분배율·세율로
연도별 누적 원금, 평가자산, 연/월 분배금(세전·세후), 총수익률을 계산합니다.
분배금 재투자 ON / OFF 를 비교할 수 있습니다.

예시)
  python3 covered_call_calc.py --initial 1억 --monthly 50만원 \\
      --price-growth 2 --yield-rate 8 --years 10 --tax-rate 15.4

계산 가정
- 연 분배율(--yield-rate)은 매월 말 평가자산에 연율 1/12로 적용합니다.
- --price-growth 는 분배금 지급(분배락)을 반영한 뒤의 연간 NAV 성장률입니다.
  즉 총기대수익 = 가격 성장률 + 분배율(세전) 구조로 봅니다.
- 월 추가 납입은 매월 말 납입하며, 납입한 달부터 분배금 산정에 포함합니다.
- 세금은 분배금(배당소득)에만 부과합니다. 일반계좌 국내 ETF 배당소득세는
  15.4%(소득세 14% + 지방소득세 1.4%)이며, 과세이연 계좌(연금저축·IRP 등)는
  0, ISA 초과분 분리과세는 9.9 등을 --tax-rate 로 지정합니다.
- 가격 상승분에 대한 양도소득세·해외주식 과세·수수료 등은 반영하지 않습니다.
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

ASSUMPTIONS = (
    "분배율은 매월 말 평가자산에 연율 1/12 적용, 월납입은 월말 납입 가정, "
    "가격성장률은 분배락 반영 후 NAV 성장률, 세금은 분배금에만 부과"
)


def simulate(
    initial: float,
    monthly: float,
    price_growth: float,
    yield_rate: float,
    years: int,
    tax_rate: float,
    reinvest: bool,
) -> dict:
    """월 단위 복리 시뮬레이션. 연도별 행과 최종 요약을 반환."""
    monthly_growth = (1.0 + price_growth) ** (1.0 / 12.0) - 1.0 if price_growth else 0.0
    monthly_yield = yield_rate / 12.0

    value = float(initial)            # 펀드 평가자산
    principal = float(initial)        # 누적 납입 원금
    cash = 0.0                        # 비재투자 시 누적 세후 분배금(현금)
    cum_gross = 0.0
    cum_net = 0.0
    cum_tax = 0.0

    rows = [
        {
            "year": 0,
            "principal": principal,
            "asset": value,
            "cash": cash,
            "total_assets": value + cash,
            "annual_dist_gross": 0.0,
            "annual_dist_net": 0.0,
            "monthly_dist_gross": 0.0,
            "monthly_dist_net": 0.0,
            "cum_dist_gross": 0.0,
            "cum_dist_net": 0.0,
            "cum_tax": 0.0,
            "total_return_pct": 0.0,
        }
    ]

    for year in range(1, years + 1):
        year_gross = 0.0
        year_net = 0.0
        for _month in range(12):
            value *= 1.0 + monthly_growth
            if monthly:
                value += monthly
                principal += monthly

            gross = value * monthly_yield
            tax = gross * tax_rate
            net = gross - tax

            year_gross += gross
            year_net += net
            cum_gross += gross
            cum_tax += tax
            cum_net += net

            if reinvest:
                value += net
            else:
                cash += net

        total_assets = value + cash
        total_return_pct = (
            (total_assets - principal) / principal * 100.0 if principal > 0 else 0.0
        )
        rows.append(
            {
                "year": year,
                "principal": principal,
                "asset": value,
                "cash": cash,
                "total_assets": total_assets,
                "annual_dist_gross": year_gross,
                "annual_dist_net": year_net,
                "monthly_dist_gross": year_gross / 12.0,
                "monthly_dist_net": year_net / 12.0,
                "cum_dist_gross": cum_gross,
                "cum_dist_net": cum_net,
                "cum_tax": cum_tax,
                "total_return_pct": total_return_pct,
            }
        )

    final = rows[-1]
    return {
        "reinvest": reinvest,
        "rows": rows,
        "final": {
            "principal": final["principal"],
            "asset": final["asset"],
            "cash": final["cash"],
            "total_assets": final["total_assets"],
            "annual_dist_gross": final["annual_dist_gross"],
            "annual_dist_net": final["annual_dist_net"],
            "monthly_dist_gross": final["monthly_dist_gross"],
            "monthly_dist_net": final["monthly_dist_net"],
            "cum_dist_gross": final["cum_dist_gross"],
            "cum_dist_net": final["cum_dist_net"],
            "cum_tax": cum_tax,
            "total_return_pct": final["total_return_pct"],
        },
    }


def _print_mode(title: str, result: dict) -> str:
    lines = [f"■ {title}"]
    headers = [
        "연차",
        "누적원금(원)",
        "평가자산(원)",
        "연분배금 세전(원)",
        "월분배금 세전(원)",
        "월분배금 세후(원)",
        "누적분배 세후(원)",
        "총수익률",
    ]
    aligns = ["center"] + ["right"] * 6 + ["right"]
    rows = []
    for r in result["rows"]:
        rows.append(
            [
                f"{r['year']}년차",
                fmt_num(r["principal"]),
                fmt_num(r["asset"]),
                fmt_num(r["annual_dist_gross"]),
                fmt_num(r["monthly_dist_gross"]),
                fmt_num(r["monthly_dist_net"]),
                fmt_num(r["cum_dist_net"]),
                f"{r['total_return_pct']:,.2f}%",
            ]
        )
    lines.append(render_table(headers, rows, aligns))
    f = result["final"]
    lines.append(
        f"  → 최종 평가자산 {fmt_won(f['asset'])} ({fmt_eok(f['asset'])})"
        + (f", 누적 현금분배금 {fmt_won(f['cash'])} ({fmt_eok(f['cash'])})" if not result["reinvest"] else "")
    )
    lines.append(
        f"  → 최종 연 분배금 세전 {fmt_won(f['annual_dist_gross'])} / 월 세전 {fmt_won(f['monthly_dist_gross'])}"
        f" / 월 세후 {fmt_won(f['monthly_dist_net'])}"
    )
    lines.append(
        f"  → 누적 원금 {fmt_won(f['principal'])}, 누적 세전 분배금 {fmt_won(f['cum_dist_gross'])},"
        f" 누적 세후 분배금 {fmt_won(f['cum_dist_net'])}, 총 세금 {fmt_won(f['cum_tax'])}"
    )
    lines.append(
        f"  → 총자산 {fmt_won(f['total_assets'])} ({fmt_eok(f['total_assets'])}),"
        f" 총수익률 {f['total_return_pct']:,.2f}% (평가손익 {fmt_eok(f['total_assets'] - f['principal'])})"
    )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="커버드콜 ETF 복리·분배금 시뮬레이터 (상한가와 무한루프)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--initial", type=parse_won, default=10_000_000,
                   help="초기 투자금(원). '1억', '5000만원' 형식도 가능 (기본 10,000,000)")
    p.add_argument("--monthly", type=parse_won, default=0,
                   help="매월 추가 납입액(원). 월말 납입 가정 (기본 0)")
    p.add_argument("--price-growth", type=parse_percent, default=0.0,
                   help="연간 가격(NAV) 성장률 %%. 분배락 반영 후 (기본 0)")
    p.add_argument("--yield-rate", type=parse_percent, default=0.08,
                   help="연간 분배율 %%. 매월 평가자산에 1/12 적용 (기본 8)")
    p.add_argument("--years", type=int, default=10, help="시뮬레이션 기간(년) (기본 10)")
    p.add_argument("--tax-rate", type=parse_percent, default=0.154,
                   help="분배금 세율 %%. 일반계좌 15.4, 연금·IRP 0, ISA 초과분 9.9 등 (기본 15.4)")
    p.add_argument("--reinvest", choices=["on", "off", "both"], default="both",
                   help="분배금 재투자 여부. on/off/both (기본 both: 둘 다 비교)")
    p.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    if args.years < 1:
        print("오류: --years 는 1 이상이어야 합니다.", file=sys.stderr)
        return 2
    if not (0.0 <= args.tax_rate <= 1.0):
        print("오류: --tax-rate 는 0~100% 범위여야 합니다.", file=sys.stderr)
        return 2
    if args.price_growth <= -1.0:
        print("오류: --price-growth 는 -100% 보다 커야 합니다.", file=sys.stderr)
        return 2
    if args.yield_rate < 0:
        print("오류: --yield-rate 는 0 이상이어야 합니다.", file=sys.stderr)
        return 2
    principal_check = args.initial + args.monthly * args.years * 12
    if principal_check <= 0:
        print("오류: 초기 투자금 또는 월 납입액이 0보다 커야 합니다.", file=sys.stderr)
        return 2

    modes = []
    if args.reinvest in ("on", "both"):
        modes.append(("재투자 ON (분배금 세후 재투자)", True))
    if args.reinvest in ("off", "both"):
        modes.append(("재투자 OFF (분배금 세후 현금 수령)", False))

    results = {}
    for _title, flag in modes:
        results["on" if flag else "off"] = simulate(
            args.initial,
            args.monthly,
            args.price_growth,
            args.yield_rate,
            args.years,
            args.tax_rate,
            flag,
        )

    payload = {
        "calculator": "covered_call_calc",
        "assumptions": ASSUMPTIONS,
        "inputs": {
            "initial": args.initial,
            "monthly": args.monthly,
            "price_growth_pct": args.price_growth * 100,
            "yield_rate_pct": args.yield_rate * 100,
            "years": args.years,
            "tax_rate_pct": args.tax_rate * 100,
            "reinvest": args.reinvest,
        },
        "results": results,
    }
    if args.reinvest == "both":
        on, off = results["on"]["final"], results["off"]["final"]
        payload["comparison"] = {
            "total_assets_diff_on_minus_off": on["total_assets"] - off["total_assets"],
            "total_return_pct_diff": on["total_return_pct"] - off["total_return_pct"],
        }

    if args.json:
        print_json(payload)
        return 0

    print("=" * 78)
    print("커버드콜 ETF 복리·분배금 시뮬레이터  |  상한가와 무한루프")
    print("=" * 78)
    print(
        f"입력: 초기 {fmt_won(args.initial)}, 월 납입 {fmt_won(args.monthly)}, "
        f"가격성장 {fmt_pct(args.price_growth, 2)}/년, 분배율 {fmt_pct(args.yield_rate, 2)}/년, "
        f"{args.years}년, 세율 {fmt_pct(args.tax_rate, 1)}"
    )
    print(f"가정: {ASSUMPTIONS}")
    print()

    for title, flag in modes:
        print(_print_mode(title, results["on" if flag else "off"]))
        print()

    if args.reinvest == "both":
        on, off = results["on"]["final"], results["off"]["final"]
        print("■ 재투자 ON vs OFF 비교 (최종)")
        rows = [
            ["누적 원금", fmt_num(on["principal"]), fmt_num(off["principal"]), "0"],
            ["최종 평가자산", fmt_num(on["asset"]), fmt_num(off["asset"]), fmt_num(on["asset"] - off["asset"])],
            ["누적 세후 분배금(참고)", fmt_num(on["cum_dist_net"]), fmt_num(off["cum_dist_net"]), fmt_num(on["cum_dist_net"] - off["cum_dist_net"])],
            ["최종 총자산", fmt_num(on["total_assets"]), fmt_num(off["total_assets"]), fmt_num(on["total_assets"] - off["total_assets"])],
            ["누적 세금", fmt_num(on["cum_tax"]), fmt_num(off["cum_tax"]), fmt_num(on["cum_tax"] - off["cum_tax"])],
            ["총수익률", f"{on['total_return_pct']:,.2f}%", f"{off['total_return_pct']:,.2f}%", f"{on['total_return_pct'] - off['total_return_pct']:+,.2f}%p"],
        ]
        print(
            render_table(
                ["항목", "재투자 ON(원)", "재투자 OFF(원)", "차이(ON−OFF)"],
                rows,
                ["left", "right", "right", "right"],
            )
        )
        print()
        print(
            f"총평: {args.years}년 후 재투자 ON이 OFF보다 총자산 기준 "
            f"{fmt_eok(on['total_assets'] - off['total_assets'])} "
            f"(총수익률 {on['total_return_pct'] - off['total_return_pct']:+.2f}%p) 더 많습니다."
        )
        print("※ 세금·수수료·시장 변동을 반영한 예측이 아닌 가정 기반 시뮬레이션입니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""일반 주식 밸류에이션 & 배당 복리 계산기 (상한가와 무한루프).

현재 주가와 EPS/BPS/ROE 또는 예상 순이익·발행주식수로 PER·PBR·ROE를 계산하고,
목표 PER·PBR·요구수익률(ROE-적정PBR) 기준 적정주가 범위를 산출합니다.
배당금(DPS)과 배당성장률·주가성장률을 반영해 배당 재투자 복리도 시뮬레이션합니다.

예시)
  python3 stock_val_calc.py --price 50000 --eps 4000 --bps 30000 \\
      --target-per 12 --target-pbr 1.5 --required-return 8 \\
      --dps 1200 --dividend-growth 5 --price-growth 3 --years 10 \\
      --shares-held 100 --tax-rate 15.4

계산 가정
- PER = 주가 ÷ EPS, PBR = 주가 ÷ BPS, ROE = EPS ÷ BPS
- 적정주가 = 목표 PER × EPS / 목표 PBR × BPS / (ROE ÷ 요구수익률) × BPS
- 적정주가 범위는 각 방식 기준값의 ±(--margin, 기본 20%) 구간으로 표시
- 배당은 연 1회, 연말 지급 가정. 재투자는 세후 배당금으로 연말 주가에 매수
- 배당소득세 기본 15.4%(일반계좌). ISA·연금계좌 등은 --tax-rate 조정 (과세이연 0 등)
- 배당성장률·주가성장률은 사용자가 입력한 가정이며 미래 수익을 보장하지 않습니다.
"""
from __future__ import annotations

import argparse
import statistics
import sys

from calc_common import (
    fmt_eok,
    fmt_num,
    fmt_pct,
    fmt_won,
    parse_float,
    parse_percent,
    parse_won,
    print_json,
    render_table,
)


def simulate_dividends(
    price: float,
    dps: float,
    dividend_growth: float,
    price_growth: float,
    years: int,
    tax_rate: float,
    shares_held: float,
    reinvest: bool,
) -> dict:
    shares = float(shares_held)
    cash = 0.0
    cum_gross = 0.0
    cum_net = 0.0
    initial_value = shares * price
    rows = [
        {
            "year": 0,
            "price": price,
            "dps": dps,
            "current_yield_pct": dps / price * 100.0 if price else 0.0,
            "yoc_pct": dps / price * 100.0 if price else 0.0,
            "dividend_gross": 0.0,
            "dividend_net": 0.0,
            "cum_dividend_gross": 0.0,
            "cum_dividend_net": 0.0,
            "shares": shares,
            "value": initial_value,
            "total_assets": initial_value,
            "total_return_pct": 0.0,
        }
    ]
    for year in range(1, years + 1):
        price_t = price * (1.0 + price_growth) ** year
        dps_t = dps * (1.0 + dividend_growth) ** year
        gross = shares * dps_t
        net = gross * (1.0 - tax_rate)
        cum_gross += gross
        cum_net += net
        if reinvest and price_t > 0:
            shares += net / price_t
        else:
            cash += net
        value = shares * price_t
        total_assets = value + (0.0 if reinvest else cash)
        total_return_pct = (
            (total_assets - initial_value) / initial_value * 100.0 if initial_value > 0 else 0.0
        )
        rows.append(
            {
                "year": year,
                "price": price_t,
                "dps": dps_t,
                "current_yield_pct": dps_t / price_t * 100.0 if price_t else 0.0,
                "yoc_pct": dps_t / price * 100.0 if price else 0.0,
                "dividend_gross": gross,
                "dividend_net": net,
                "cum_dividend_gross": cum_gross,
                "cum_dividend_net": cum_net,
                "shares": shares,
                "value": value,
                "total_assets": total_assets,
                "total_return_pct": total_return_pct,
            }
        )
    final = rows[-1]
    cagr = 0.0
    if initial_value > 0 and years > 0 and final["total_assets"] > 0:
        cagr = ((final["total_assets"] / initial_value) ** (1.0 / years) - 1.0) * 100.0
    return {
        "reinvest": reinvest,
        "rows": rows,
        "final": {
            "price": final["price"],
            "dps": final["dps"],
            "current_yield_pct": final["current_yield_pct"],
            "yoc_pct": final["yoc_pct"],
            "annual_dividend_gross": final["dividend_gross"],
            "annual_dividend_net": final["dividend_net"],
            "cum_dividend_gross": final["cum_dividend_gross"],
            "cum_dividend_net": final["cum_dividend_net"],
            "shares": final["shares"],
            "value": final["value"],
            "cash": cash,
            "total_assets": final["total_assets"],
            "initial_value": initial_value,
            "total_return_pct": final["total_return_pct"],
            "cagr_pct": cagr,
        },
    }


def calc_valuation(args) -> dict:
    price = float(args.price)
    eps = args.eps
    bps = args.bps
    roe = args.roe
    notes = []

    if eps is None and args.net_income is not None and args.shares_outstanding:
        eps = args.net_income / args.shares_outstanding
        notes.append("EPS = 예상 순이익 ÷ 발행주식수로 산출")
    if eps is None and bps is not None and roe is not None:
        eps = bps * roe
        notes.append("EPS = BPS × ROE로 산출")
    if bps is None and eps is not None and roe is not None and roe > 0:
        bps = eps / roe
        notes.append("BPS = EPS ÷ ROE로 추정")
    if roe is None and eps is not None and bps is not None and bps > 0:
        roe = eps / bps
        notes.append("ROE = EPS ÷ BPS로 산출")

    per = price / eps if eps and eps > 0 else None
    pbr = price / bps if bps and bps > 0 else None
    market_cap = price * args.shares_outstanding if args.shares_outstanding else None

    eps_forward = None
    forward_per = None
    if eps is not None and args.eps_growth is not None:
        eps_forward = eps * (1.0 + args.eps_growth)
        if eps_forward > 0:
            forward_per = price / eps_forward

    dps = args.dps
    payout_ratio_derived = None
    if dps is None and args.payout_ratio is not None and eps is not None and eps > 0:
        dps = eps * args.payout_ratio
        notes.append("DPS = EPS × 배당성향으로 산출")
    if dps is not None and eps is not None and eps > 0:
        payout_ratio_derived = dps / eps
    dividend_yield = dps / price if dps is not None and price > 0 else None

    margin = args.margin
    methods = []
    if args.target_per is not None and eps is not None and eps > 0:
        base = eps * args.target_per
        methods.append({
            "name": "PER 방식 (현재 EPS)",
            "basis": f"EPS {fmt_won(eps)} × 목표 PER {args.target_per:g}배",
            "fair": base,
            "low": base * (1.0 - margin),
            "high": base * (1.0 + margin),
        })
        if eps_forward is not None and eps_forward > 0:
            fbase = eps_forward * args.target_per
            methods.append({
                "name": "PER 방식 (예상 EPS)",
                "basis": f"예상 EPS {fmt_won(eps_forward)} × 목표 PER {args.target_per:g}배",
                "fair": fbase,
                "low": fbase * (1.0 - margin),
                "high": fbase * (1.0 + margin),
            })
    if args.target_pbr is not None and bps is not None and bps > 0:
        base = bps * args.target_pbr
        methods.append({
            "name": "PBR 방식",
            "basis": f"BPS {fmt_won(bps)} × 목표 PBR {args.target_pbr:g}배",
            "fair": base,
            "low": base * (1.0 - margin),
            "high": base * (1.0 + margin),
        })
    if args.required_return is not None and roe is not None and bps is not None and bps > 0 and args.required_return > 0:
        implied_pbr = roe / args.required_return
        base = bps * implied_pbr
        methods.append({
            "name": "ROE-적정PBR 방식",
            "basis": f"적정 PBR {implied_pbr:.2f}배 (ROE {roe * 100:.2f}% ÷ 요구수익률 {args.required_return * 100:.2f}%) × BPS",
            "fair": base,
            "low": base * (1.0 - margin),
            "high": base * (1.0 + margin),
        })

    composite = None
    if methods:
        low = min(m["low"] for m in methods)
        high = max(m["high"] for m in methods)
        fair_avg = statistics.mean(m["fair"] for m in methods)
        if price < low:
            position = "저평가 구간"
        elif price > high:
            position = "고평가 구간"
        else:
            position = "적정 범위 내"
        composite = {
            "low": low,
            "high": high,
            "fair_avg": fair_avg,
            "position": position,
            "upside_to_avg_pct": (fair_avg / price - 1.0) * 100.0 if price else 0.0,
            "upside_to_low_pct": (low / price - 1.0) * 100.0 if price else 0.0,
            "upside_to_high_pct": (high / price - 1.0) * 100.0 if price else 0.0,
        }

    base_metrics = {
        "price": price,
        "eps": eps,
        "bps": bps,
        "roe": roe,
        "per": per,
        "pbr": pbr,
        "market_cap": market_cap,
        "eps_forward": eps_forward,
        "forward_per": forward_per,
        "dps": dps,
        "dividend_yield": dividend_yield,
        "payout_ratio": payout_ratio_derived,
        "net_income": args.net_income,
        "shares_outstanding": args.shares_outstanding,
    }

    simulations = {}
    if dps is not None:
        modes = []
        if args.reinvest in ("on", "both"):
            modes.append(("on", True))
        if args.reinvest in ("off", "both"):
            modes.append(("off", False))
        for key, flag in modes:
            simulations[key] = simulate_dividends(
                price, dps, args.dividend_growth, args.price_growth,
                args.years, args.tax_rate, args.shares_held, flag,
            )

    return {
        "inputs": {
            "price": price,
            "eps": args.eps,
            "bps": args.bps,
            "roe_pct": args.roe * 100 if args.roe is not None else None,
            "net_income": args.net_income,
            "shares_outstanding": args.shares_outstanding,
            "eps_growth_pct": args.eps_growth * 100 if args.eps_growth is not None else None,
            "target_per": args.target_per,
            "target_pbr": args.target_pbr,
            "required_return_pct": args.required_return * 100 if args.required_return is not None else None,
            "margin_pct": margin * 100,
            "dps": args.dps,
            "payout_ratio_pct": args.payout_ratio * 100 if args.payout_ratio is not None else None,
            "dividend_growth_pct": args.dividend_growth * 100,
            "price_growth_pct": args.price_growth * 100,
            "years": args.years,
            "shares_held": args.shares_held,
            "tax_rate_pct": args.tax_rate * 100,
            "reinvest": args.reinvest,
        },
        "notes": notes,
        "metrics": base_metrics,
        "valuation_methods": methods,
        "composite": composite,
        "dividend_simulations": simulations,
    }


def _print_sim(title: str, sim: dict) -> str:
    lines = [f"■ {title}"]
    headers = [
        "연차", "주가(원)", "주당배당금(원)", "시가배당률", "YOC(원가)",
        "세후 배당금(원)", "보유주식수", "평가자산(원)", "총자산(원)", "총수익률",
    ]
    aligns = ["center"] + ["right"] * 9
    rows = []
    for r in sim["rows"]:
        rows.append([
            f"{r['year']}년차",
            fmt_num(r["price"]),
            fmt_num(r["dps"]),
            f"{r['current_yield_pct']:.2f}%",
            f"{r['yoc_pct']:.2f}%",
            fmt_num(r["dividend_net"]),
            fmt_num(r["shares"], 2) if abs(r["shares"] - round(r["shares"])) > 1e-9 else fmt_num(r["shares"]),
            fmt_num(r["value"]),
            fmt_num(r["total_assets"]),
            f"{r['total_return_pct']:.2f}%",
        ])
    lines.append(render_table(headers, rows, aligns))
    f = sim["final"]
    lines.append(
        f"  → 최종 주가 {fmt_won(f['price'])} / 주당배당금 {fmt_won(f['dps'])}"
        f" (시가배당률 {f['current_yield_pct']:.2f}%, 원가배당률 YOC {f['yoc_pct']:.2f}%)"
    )
    lines.append(
        f"  → 연간 세전 배당금 {fmt_won(f['annual_dividend_gross'])} / 세후 {fmt_won(f['annual_dividend_net'])}"
        f" / 누적 세후 배당금 {fmt_won(f['cum_dividend_net'])}"
    )
    lines.append(
        f"  → 보유주식수 {fmt_num(f['shares'], 2)}주, 평가자산 {fmt_won(f['value'])}"
        + (f", 누적 현금배당 {fmt_won(f['cash'])}" if not sim["reinvest"] else "")
    )
    lines.append(
        f"  → 최종 총자산 {fmt_won(f['total_assets'])} ({fmt_eok(f['total_assets'])}), "
        f"총수익률 {f['total_return_pct']:,.2f}%, 연평균(CAGR) {f['cagr_pct']:,.2f}%"
    )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="일반 주식 밸류에이션 & 배당 복리 계산기 (상한가와 무한루프)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--price", type=parse_won, required=True, help="현재 주가(원). 필수")
    p.add_argument("--eps", type=parse_float, default=None, help="주당순이익 EPS(원)")
    p.add_argument("--bps", type=parse_float, default=None, help="주당순자산 BPS(원)")
    p.add_argument("--roe", type=parse_percent, default=None, help="자기자본이익률 ROE %% (예: 12)")
    p.add_argument("--net-income", type=parse_won, default=None,
                   help="예상(또는 최근) 순이익(원). --shares-outstanding 과 함께 EPS 산출")
    p.add_argument("--shares-outstanding", type=parse_float, default=None,
                   help="발행주식수(주). 시가총액·EPS 산출에 사용")
    p.add_argument("--eps-growth", type=parse_percent, default=None,
                   help="EPS 연간 성장률 %% (예상 EPS·선행 PER 계산)")
    p.add_argument("--target-per", type=parse_float, default=None,
                   help="목표(또는 동일업종) PER 배수 (예: 12)")
    p.add_argument("--target-pbr", type=parse_float, default=None,
                   help="목표 PBR 배수 (예: 1.5)")
    p.add_argument("--required-return", type=parse_percent, default=None,
                   help="투자자가 요구하는 연간 수익률 %% (ROE-적정PBR 계산, 예: 8)")
    p.add_argument("--margin", type=parse_percent, default=0.20,
                   help="적정주가 범위의 상·하단 여유율 %% (기본 20 → ±20%%)")
    p.add_argument("--dps", type=parse_float, default=None, help="주당 연간 배당금 DPS(원)")
    p.add_argument("--payout-ratio", type=parse_percent, default=None,
                   help="배당성향 %%. --dps 가 없을 때 EPS × 배당성향으로 DPS 산출")
    p.add_argument("--dividend-growth", type=parse_percent, default=0.0,
                   help="배당금 연간 성장률 %% (기본 0)")
    p.add_argument("--price-growth", type=parse_percent, default=0.0,
                   help="주가 연간 성장률 %% (기본 0)")
    p.add_argument("--years", type=int, default=10, help="배당 시뮬레이션 기간(년) (기본 10)")
    p.add_argument("--shares-held", type=parse_float, default=1.0,
                   help="보유 주식 수(주) (기본 1주)")
    p.add_argument("--tax-rate", type=parse_percent, default=0.154,
                   help="배당소득세율 %%. 일반계좌 15.4, ISA 초과분 9.9, 연금 과세이연 0 (기본 15.4)")
    p.add_argument("--reinvest", choices=["on", "off", "both"], default="both",
                   help="배당 재투자 on/off/both (기본 both)")
    p.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.price <= 0:
        print("오류: --price 는 0보다 커야 합니다.", file=sys.stderr)
        return 2
    if args.years < 1:
        print("오류: --years 는 1 이상이어야 합니다.", file=sys.stderr)
        return 2
    if not (0.0 <= args.tax_rate <= 1.0):
        print("오류: --tax-rate 는 0~100% 범위여야 합니다.", file=sys.stderr)
        return 2
    if args.margin < 0:
        print("오류: --margin 은 0 이상이어야 합니다.", file=sys.stderr)
        return 2

    res = calc_valuation(args)
    if args.json:
        print_json({"calculator": "stock_val_calc", **res})
        return 0

    m = res["metrics"]
    print("=" * 84)
    print("주식 밸류에이션 & 배당 복리 계산기  |  상한가와 무한루프")
    print("=" * 84)
    print(f"입력: 현재 주가 {fmt_won(m['price'])}")
    print()

    print("■ 기본 지표")
    rows = [["현재 주가", fmt_won(m["price"]), ""]]
    if m["eps"] is not None:
        rows.append(["EPS(주당순이익)", fmt_won(m["eps"]), ""])
    if m["bps"] is not None:
        rows.append(["BPS(주당순자산)", fmt_won(m["bps"]), ""])
    if m["roe"] is not None:
        rows.append(["ROE", f"{m['roe'] * 100:.2f}%", "EPS ÷ BPS"])
    if m["per"] is not None:
        rows.append(["PER", f"{m['per']:.2f}배", "주가 ÷ EPS"])
    if m["pbr"] is not None:
        rows.append(["PBR", f"{m['pbr']:.2f}배", "주가 ÷ BPS"])
    if m["market_cap"] is not None:
        rows.append(["시가총액", fmt_won(m["market_cap"]), fmt_eok(m["market_cap"])])
    if m["eps_forward"] is not None:
        rows.append(["예상 EPS", fmt_won(m["eps_forward"]), f"EPS 성장률 {res['inputs']['eps_growth_pct']:.1f}% 적용"])
    if m["forward_per"] is not None:
        rows.append(["선행 PER", f"{m['forward_per']:.2f}배", "주가 ÷ 예상 EPS"])
    if m["dps"] is not None:
        rows.append(["DPS(주당배당금)", fmt_won(m["dps"]), ""])
    if m["dividend_yield"] is not None:
        rows.append(["배당수익률", f"{m['dividend_yield'] * 100:.2f}%", "DPS ÷ 현재 주가"])
    if m["payout_ratio"] is not None:
        rows.append(["배당성향", f"{m['payout_ratio'] * 100:.1f}%", "DPS ÷ EPS"])
    print(render_table(["항목", "값", "산식·비고"], rows, ["left", "right", "left"]))
    if res["notes"]:
        print("  · " + " / ".join(res["notes"]))
    print()

    if res["valuation_methods"]:
        print(f"■ 적정주가 범위 (각 방식 기준값 ±{res['inputs']['margin_pct']:.0f}%)")
        vrows = []
        for meth in res["valuation_methods"]:
            vrows.append([
                meth["name"],
                meth["basis"],
                fmt_num(meth["fair"]),
                f"{fmt_num(meth['low'])} ~ {fmt_num(meth['high'])}",
                f"{(meth['fair'] / m['price'] - 1) * 100:+.1f}%",
            ])
        print(render_table(
            ["방식", "근거", "적정가 기준(원)", "적정 범위(원)", "현재가 대비"],
            vrows, ["left", "left", "right", "right", "right"],
        ))
        c = res["composite"]
        print()
        print(
            f"  ▶ 종합 적정주가 범위: {fmt_won(c['low'])} ~ {fmt_won(c['high'])} "
            f"(기준 평균 {fmt_won(c['fair_avg'])})"
        )
        print(
            f"  ▶ 현재 주가 {fmt_won(m['price'])}: {c['position']}입니다. "
            f"(기준 평균 대비 {c['upside_to_avg_pct']:+.1f}%, "
            f"범위 하단까지 {c['upside_to_low_pct']:+.1f}%, 범위 상단까지 {c['upside_to_high_pct']:+.1f}%)"
        )
    else:
        print("■ 적정주가 범위: 목표 PER(--target-per), 목표 PBR(--target-pbr), 요구수익률(--required-return)")
        print("  중 하나 이상을 입력하면 적정주가 범위를 계산합니다.")
    print()

    sims = res["dividend_simulations"]
    if sims:
        print(
            f"■ 배당 성장·재투자 시뮬레이션 (DPS {fmt_won(m['dps'])}, 배당성장 "
            f"{res['inputs']['dividend_growth_pct']:.1f}%/년, 주가성장 {res['inputs']['price_growth_pct']:.1f}%/년, "
            f"{args.years}년, 세율 {res['inputs']['tax_rate_pct']:.1f}%)"
        )
        print()
        if "on" in sims:
            print(_print_sim("재투자 ON (세후 배당 재투자)", sims["on"]))
            print()
        if "off" in sims:
            print(_print_sim("재투자 OFF (세후 배당 현금 수령)", sims["off"]))
            print()
        if "on" in sims and "off" in sims:
            on, off = sims["on"]["final"], sims["off"]["final"]
            print("■ 재투자 ON vs OFF 비교 (최종)")
            crows = [
                ["최종 주식 수", fmt_num(on["shares"], 2) + "주", fmt_num(off["shares"], 2) + "주", fmt_num(on["shares"] - off["shares"], 2) + "주"],
                ["평가자산", fmt_num(on["value"]), fmt_num(off["value"]), fmt_num(on["value"] - off["value"])],
                ["누적 현금배당", "0", fmt_num(off["cash"]), fmt_num(-off["cash"])],
                ["최종 총자산", fmt_num(on["total_assets"]), fmt_num(off["total_assets"]), fmt_num(on["total_assets"] - off["total_assets"])],
                ["총수익률", f"{on['total_return_pct']:,.2f}%", f"{off['total_return_pct']:,.2f}%", f"{on['total_return_pct'] - off['total_return_pct']:+.2f}%p"],
                ["연평균(CAGR)", f"{on['cagr_pct']:,.2f}%", f"{off['cagr_pct']:,.2f}%", f"{on['cagr_pct'] - off['cagr_pct']:+.2f}%p"],
            ]
            print(render_table(
                ["항목", "재투자 ON", "재투자 OFF", "차이(ON−OFF)"],
                crows, ["left", "right", "right", "right"],
            ))
            print()
    else:
        print("■ 배당 시뮬레이션: --dps(주당 배당금) 또는 --payout-ratio(배당성향)를 입력하면 계산합니다.")
        print()

    print("가정·주의")
    print("  · 밸류에이션은 입력한 EPS·BPS·목표 배수에 따른 기계적 계산이며 투자 추천이 아닙니다.")
    print("  · 배당·주가 성장률은 과거 실적이 아닌 가정입니다. 실제 배당은 실적·정책에 따라 달라집니다.")
    print("  · 배당소득세 15.4%는 일반계좌 기준(소득세 14% + 지방소득세 1.4%)입니다. 금융소득 2,000만원 초과 시")
    print("    종합과세 대상이 되며, ISA·연금계좌는 --tax-rate 로 조정하세요.")
    print("  · 배당 지급·재투자 시점, 수수료, 세금 정산 시차는 단순화한 가정입니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

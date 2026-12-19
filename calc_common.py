"""상한가와 무한루프 블로그 계산기 공통 유틸리티.

Python 3 표준 라이브러리만 사용합니다.
- 한글 폭(동아시아 전각 문자)을 고려한 표 출력
- 원/퍼센트 인자 파서 (예: "1억", "5000만원", "8%")
- JSON 출력 헬퍼
"""
from __future__ import annotations

import json
import sys
import unicodedata


# --------------------------------------------------------------------------
# 표시 폭 계산 / 표 그리기
# --------------------------------------------------------------------------

def display_width(text: str) -> int:
    """터미널에서 차지하는 표시 폭(한글·전각 문자는 2칸)."""
    width = 0
    for ch in str(text):
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def pad(text, width: int, align: str = "left") -> str:
    text = str(text)
    gap = width - display_width(text)
    if gap <= 0:
        return text
    if align == "right":
        return " " * gap + text
    if align == "center":
        left = gap // 2
        return " " * left + text + " " * (gap - left)
    return text + " " * gap


def render_table(headers, rows, aligns=None) -> str:
    """박스 문자로 감싼 텍스트 표를 문자열로 반환."""
    headers = [str(h) for h in headers]
    rows = [[str(c) for c in row] for row in rows]
    ncol = len(headers)
    if aligns is None:
        aligns = ["left"] * ncol

    widths = []
    for i in range(ncol):
        w = display_width(headers[i])
        for row in rows:
            if i < len(row):
                w = max(w, display_width(row[i]))
        widths.append(w)

    def border(left, mid, right, fill="─"):
        return left + mid.join(fill * (w + 2) for w in widths) + right

    def fmt_row(cells):
        parts = []
        for i in range(ncol):
            cell = cells[i] if i < len(cells) else ""
            parts.append(" " + pad(cell, widths[i], aligns[i]) + " ")
        return "│" + "│".join(parts) + "│"

    lines = [border("┌", "┬", "┐"), fmt_row(headers), border("├", "┼", "┤")]
    for row in rows:
        lines.append(fmt_row(row))
    lines.append(border("└", "┴", "┘"))
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 숫자 포맷
# --------------------------------------------------------------------------

def fmt_num(value, digits: int = 0) -> str:
    """천 단위 콤마 숫자 문자열."""
    if digits == 0:
        return f"{int(round(value)):,}"
    return f"{value:,.{digits}f}"


def fmt_won(value, digits: int = 0) -> str:
    return fmt_num(value, digits) + "원"


def fmt_eok(value, digits: int = 2) -> str:
    """금액을 억/만 단위로 요약 (예: 1억 2,345만원)."""
    value = float(value)
    sign = "-" if value < 0 else ""
    value = abs(value)
    if value >= 1e12:
        jo = int(value // 1e12)
        rest = value - jo * 1e12
        if rest >= 1e8:
            return f"{sign}{jo}조 {rest / 1e8:,.0f}억원"
        if rest >= 1e4:
            return f"{sign}{jo}조 {rest / 1e4:,.0f}만원"
        return f"{sign}{jo}조원"
    if value >= 1e8:
        eok = int(value // 1e8)
        rest = int(round(value - eok * 1e8))
        if rest >= 10000:
            return f"{sign}{eok}억 {rest / 1e4:,.0f}만원"
        if rest > 0:
            return f"{sign}{eok}억 {rest:,}원"
        return f"{sign}{eok}억원"
    if value >= 1e4:
        man = value / 1e4
        return f"{sign}{man:,.{digits}f}만원"
    return f"{sign}{int(round(value)):,}원"


def fmt_pct(rate_fraction, digits: int = 2) -> str:
    """소수 비율(0.08)을 퍼센트 문자열(8.00%)로."""
    return f"{rate_fraction * 100:,.{digits}f}%"


# --------------------------------------------------------------------------
# argparse 타입 파서
# --------------------------------------------------------------------------

def parse_percent(text) -> float:
    """'8', '8%', '0.08%' → 비율 0.08. 퍼센트 단위 숫자를 받는다."""
    s = str(text).strip().replace(",", "").replace("%", "")
    return float(s) / 100.0


def parse_won(text) -> int:
    """'100000000', '100,000,000', '1억', '5000만원', '2.5억' → 원 단위 정수."""
    s = str(text).strip().replace(",", "").replace("_", "").replace(" ", "")
    multipliers = (
        ("억원", 100_000_000),
        ("억", 100_000_000),
        ("만원", 10_000),
        ("만", 10_000),
        ("원", 1),
    )
    for suffix, mult in multipliers:
        if s.endswith(suffix):
            s = s[: -len(suffix)]
            break
    return int(round(float(s) * mult))


def parse_float(text) -> float:
    return float(str(text).strip().replace(",", "").replace("%", ""))


# --------------------------------------------------------------------------
# JSON 출력
# --------------------------------------------------------------------------

def print_json(payload) -> None:
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")

# PRD Ref: §5.1(L1, L2') · traps.md T11, T27, T28
"""P4 공시 감지·잠정실적 파서 테스트. 전부 외부 I/O 없이 돈다."""

from __future__ import annotations

import pytest

from src.collectors.dart_disclosure import (
    DOC_PERIODIC,
    DOC_ORDER_CONTRACT,
    DOC_PL_CHANGE,
    DOC_PROVISIONAL,
    classify,
    is_correction,
    period_of,
)
from src.collectors.provisional_parser import (
    check_period_plausible,
    parse_provisional,
    q4_row_from_annual,
    to_db_row,
    parse_unit,
)


# ═══════════════════════════════════════════════════════════════════
# 분류 — 오탐이 이 단계의 전부다
# ═══════════════════════════════════════════════════════════════════
@pytest.mark.parametrize(
    "name,expected",
    [
        ("연결재무제표기준영업(잠정)실적(공정공시)", DOC_PROVISIONAL),
        ("영업(잠정)실적(공정공시)", DOC_PROVISIONAL),
        ("[기재정정]연결재무제표기준영업(잠정)실적(공정공시)", DOC_PROVISIONAL),
        ("매출액또는손익구조30%(대규모법인은15%)이상변경", DOC_PL_CHANGE),
        ("반기보고서 (2026.06)", DOC_PERIODIC),
        ("분기보고서 (2026.03)", DOC_PERIODIC),
        ("[기재정정]사업보고서 (2025.12)", DOC_PERIODIC),
        ("단일판매ㆍ공급계약체결", DOC_ORDER_CONTRACT),
        ("[기재정정]단일판매ㆍ공급계약체결", DOC_ORDER_CONTRACT),
        ("단일판매ㆍ공급계약해지", DOC_ORDER_CONTRACT),
    ],
)
def test_classify_matches(name, expected):
    assert classify(name)[0] == expected


@pytest.mark.parametrize(
    "name",
    [
        "증권발행실적보고서",  # 실측 436건 — '실적'으로 매칭하면 통째로 딸려 온다
        "소액공모실적보고서",
        "결산실적공시예고(안내공시)",  # 실적 발표 '예고'지 실적이 아니다
        "기업설명회(IR)개최",
        "현금ㆍ현물배당결정",
        "주권매매거래정지              (단일판매공급계약)",
        "주권매매거래정지해제 (단일판매ㆍ공급계약)",
    ],
)
def test_classify_rejects_false_positives(name):
    assert classify(name)[0] is None


def test_subsidiary_results_are_dropped():
    """자회사 실적을 모회사 실적으로 둔갑시키면 안 된다 (실측 24건)."""
    doc_type, reason = classify(
        "연결재무제표기준영업(잠정)실적(공정공시)(자회사의 주요경영사항)"
    )
    assert doc_type is None
    assert reason == "subsidiary"


def test_forecast_is_dropped():
    """'전망'은 확정치가 아니다."""
    doc_type, reason = classify("연결재무제표기준영업실적등에대한전망(공정공시)")
    assert doc_type is None
    assert reason == "forecast"


def test_is_correction():
    assert is_correction("[기재정정]반기보고서 (2026.06)") is True
    assert is_correction("[첨부정정]사업보고서 (2025.12)") is True
    assert is_correction("반기보고서 (2026.06)") is False


# ═══════════════════════════════════════════════════════════════════
# 단위 (T11)
# ═══════════════════════════════════════════════════════════════════
@pytest.mark.parametrize(
    "text,unit,mult",
    [
        ("구분(단위 : 백만원, %)", "백만원", 1_000_000),
        ("구분(단위 : 억원, %)", "억원", 100_000_000),
        ("구분(단위 : 원, %)", "원", 1),
        ("구분(단위 : 천원, %)", "천원", 1_000),
    ],
)
def test_parse_unit(text, unit, mult):
    assert parse_unit(text) == (unit, mult)


def test_unknown_unit_is_not_guessed():
    """모르는 표기는 배수를 추측하지 않는다 (T11)."""
    unit, mult = parse_unit("구분(단위 : 만원, %)")
    assert unit == "만원"
    assert mult is None


def test_no_unit_at_all():
    assert parse_unit("구분") == (None, None)


# ═══════════════════════════════════════════════════════════════════
# 실적기간 (T28)
# ═══════════════════════════════════════════════════════════════════
def _html(period_rows: str, unit: str = "백만원", body: str | None = None) -> str:
    default_body = """
      <tr><td>매출액</td><td>당해실적</td><td>86,805</td><td>78,348</td></tr>
      <tr><td>영업이익</td><td>당해실적</td><td>11,617</td><td>5,795</td></tr>
      <tr><td>당기순이익</td><td>당해실적</td><td>9,000</td><td>4,000</td></tr>
    """
    return f"""<html><body>
      <table><tr><td>실적기간</td></tr>{period_rows}</table>
      <table>
        <tr><td>1. 연결실적내용</td></tr>
        <tr><td>구분(단위 : {unit}, %)</td><td>당기실적</td><td>전기실적</td></tr>
        {body or default_body}
      </table>
    </body></html>"""


QUARTERLY_ROWS = """
  <tr><td>당기실적</td><td>2026-04-01</td><td>~</td><td>2026-06-30</td></tr>
  <tr><td>전기실적</td><td>2026-01-01</td><td>~</td><td>2026-03-31</td></tr>
  <tr><td>전년동기실적</td><td>2025-04-01</td><td>~</td><td>2025-06-30</td></tr>
  <tr><td>당기누계실적</td><td>2026-01-01</td><td>~</td><td>2026-06-30</td></tr>
  <tr><td>전년동기누적실적</td><td>2025-01-01</td><td>~</td><td>2025-06-30</td></tr>
"""

MONTHLY_ROWS = """
  <tr><td>당기실적</td><td>2026-07-01</td><td>~</td><td>2026-07-31</td></tr>
  <tr><td>전기실적</td><td>2026-06-01</td><td>~</td><td>2026-06-30</td></tr>
  <tr><td>전년동기실적</td><td>2025-07-01</td><td>~</td><td>2025-07-31</td></tr>
  <tr><td>당기누계실적</td><td>2026-01-01</td><td>~</td><td>2026-07-31</td></tr>
  <tr><td>전년동기누적실적</td><td>2025-01-01</td><td>~</td><td>2025-07-31</td></tr>
"""


def test_quarter_comes_from_current_period_row_not_last_date():
    """★ 실제로 있었던 버그.

    표 전체에서 날짜를 긁어 마지막을 쓰면 '전년동기누적실적'의 종료일을 집어
    **연도가 1년 어긋난다**. 숫자는 멀쩡해 파싱은 '성공'으로 보고된다.
    """
    r = parse_provisional(_html(QUARTERLY_ROWS), "X", disclosed_at="20260813")
    assert (r.fiscal_year, r.fiscal_quarter) == (2026, 2)  # 2025.2Q가 아니다
    assert r.period_days == 91
    assert r.ok is True
    assert r.period_warning is None


ANNUAL_ROWS = """
  <tr><td>당기실적</td><td>2025-01-01</td><td>~</td><td>2025-12-31</td></tr>
  <tr><td>전기실적</td><td>2024-01-01</td><td>~</td><td>2024-12-31</td></tr>
"""


def test_annual_only_disclosure_yields_q4_by_subtracting_confirmed_quarters():
    """T312 — 4분기에 연간 누적만 공시하는 회사. 그대로 넣으면 4배, 버리면 3월까지 공백이다.

    손계산: 픽스처 연간 매출 1,000억·영업이익 100억(억원 단위) − 확정 1~3분기
    (200+250+300=750억, 20+25+30=75억) = 4분기 매출 250억·영업이익 25억.
    """
    r = parse_provisional(_html(ANNUAL_ROWS, unit="억원", body="""
        <tr><td>매출액</td><td>1,000</td><td>900</td></tr>
        <tr><td>영업이익</td><td>100</td><td>90</td></tr>"""), "X", disclosed_at="20260130")
    assert r.ok is False and r.annual_only is True and to_db_row(r, "000001") is None
    eok = 100_000_000
    confirmed = {q: {"revenue": v * eok, "op": o * eok, "np": None}
                 for q, v, o in ((1, 200, 20), (2, 250, 25), (3, 300, 30))}
    row = q4_row_from_annual(r, "000001", confirmed, disclosed_at="20260130")
    assert (row["fiscal_year"], row["fiscal_quarter"], row["is_estimate"]) == (2025, 4, True)
    assert (row["revenue"], row["op"], row["np"]) == (250 * eok, 25 * eok, None)
    # 확정 분기가 하나라도 없으면 추측하지 않는다
    assert q4_row_from_annual(r, "000001", {1: confirmed[1], 2: confirmed[2]}) is None
    # 빼고 나서 매출이 0 이하면 연간치가 아니었다 — 만들지 않는다
    big = {q: dict(v, revenue=400 * eok) for q, v in confirmed.items()}
    assert q4_row_from_annual(r, "000001", big) is None
    # 공시일이 실적기간과 동떨어지면 만들지 않는다
    assert q4_row_from_annual(r, "000001", confirmed, disclosed_at="20261130") is None


def test_monthly_disclosure_is_not_treated_as_annual():
    r = parse_provisional(_html(MONTHLY_ROWS), "X", disclosed_at="20260813")
    assert r.annual_only is False
    assert q4_row_from_annual(r, "000001", {1: {}, 2: {}, 3: {}}) is None


def test_monthly_disclosure_is_rejected():
    """★ 같은 공시명으로 월별 실적을 내는 회사가 있다 (T28, 실측 이마트).

    분기 칸에 넣으면 매출이 1/3로 들어가 '가짜 급감'이 된다.
    """
    r = parse_provisional(_html(MONTHLY_ROWS), "X", disclosed_at="20260813")
    assert r.period_days == 31
    assert r.ok is False
    assert r.period_warning.startswith("not_quarterly")


def test_values_are_scaled_by_unit():
    r = parse_provisional(_html(QUARTERLY_ROWS, unit="백만원"), "X")
    assert r.revenue == 86_805 * 1_000_000
    assert r.op == 11_617 * 1_000_000
    assert r.np == 9_000 * 1_000_000


def test_unknown_unit_skips_every_item():
    """단위를 못 읽으면 추측해서 곱하지 않고 전부 건너뛴다 (T11)."""
    r = parse_provisional(_html(QUARTERLY_ROWS, unit="만원"), "X")
    assert r.ok is False
    assert r.failure == "unknown_unit"
    assert set(r.skipped) == {"revenue", "op", "np"}
    assert r.revenue is None and r.op is None and r.np is None


def test_consolidated_flag():
    r = parse_provisional(_html(QUARTERLY_ROWS), "X")
    assert r.fs_div == "CFS"


def test_negative_values_parse():
    body = """
      <tr><td>매출액</td><td>당해실적</td><td>6,915,000</td></tr>
      <tr><td>영업이익</td><td>당해실적</td><td>-43,000</td></tr>
    """
    r = parse_provisional(_html(QUARTERLY_ROWS, body=body), "X")
    assert r.op == -43_000 * 1_000_000


def test_no_account_matched():
    body = "<tr><td>기타항목</td><td>당해실적</td><td>100</td></tr>"
    r = parse_provisional(_html(QUARTERLY_ROWS, body=body), "X")
    assert r.ok is False
    assert r.failure == "no_account_matched"


# ═══════════════════════════════════════════════════════════════════
# 공시일 대조
# ═══════════════════════════════════════════════════════════════════
def test_period_plausible_normal():
    assert check_period_plausible(2026, 2, "20260813") is None  # 6월말 → 8월 공시


def test_period_plausible_flags_stale():
    """1년 어긋난 경우를 잡는다."""
    assert check_period_plausible(2025, 2, "20260813").startswith("stale_period")


def test_period_plausible_flags_future():
    assert check_period_plausible(2026, 4, "20260813").startswith("future_period")


def test_period_plausible_skips_when_unknown():
    assert check_period_plausible(None, None, "20260813") is None
    assert check_period_plausible(2026, 2, None) is None


# ── 정기보고서 기간 파싱 (T99) ──────────────────────────────────────────
# 손계산 대조: 이름의 `(YYYY.MM)`은 **보고 기간 종료월**이다.
#   분기보고서 (2026.03) → 1~3월  → 2026 Q1
#   반기보고서 (2026.06) → 1~6월  → 2026 Q2 (급소: Q2 = 반기 − Q1)
#   분기보고서 (2026.09) → 7~9월  → 2026 Q3
#   사업보고서 (2025.12) → 1~12월 → 2025 Q4


@pytest.mark.parametrize(
    "name,expected",
    [
        ("분기보고서 (2026.03)", (2026, 1)),
        ("반기보고서 (2026.06)", (2026, 2)),
        ("분기보고서 (2026.09)", (2026, 3)),
        ("사업보고서 (2025.12)", (2025, 4)),
        # 정정공시도 같은 기간이다 — 접수번호만 다르다.
        ("[기재정정]반기보고서 (2026.06)", (2026, 2)),
        ("[첨부추가]반기보고서 (2026.06)", (2026, 2)),
        ("[첨부정정]사업보고서 (2025.12)", (2025, 4)),
    ],
)
def test_period_of_reads_periodic_reports(name, expected):
    assert period_of(name) == expected


@pytest.mark.parametrize(
    "name",
    [
        # ★ 결산월이 12월이 아닌 회사(현대약품·JTC 실측). 5월을 2분기라고 우기지 않는다.
        "반기보고서 (2026.05)",
        "분기보고서 (2026.05)",
        # 잠정실적 공정공시에는 기간이 이름에 없다.
        "연결재무제표기준영업(잠정)실적(공정공시)",
        "매출액또는손익구조30%(대규모법인은15%)이상변경",
        "",
        None,
    ],
)
def test_period_of_returns_none_when_unreadable(name):
    assert period_of(name) == (None, None)


def test_period_of_never_guesses_a_quarter_it_cannot_prove():
    """★ 분기를 못 읽으면 **연도만 채우지도 않는다.**

    연도만 있고 분기가 비면 읽는 쪽의 `(year, quarter)` 비교가 조용히 어긋난다.
    """
    year, quarter = period_of("반기보고서 (2026.05)")
    assert year is None and quarter is None

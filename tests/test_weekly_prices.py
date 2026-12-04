# PRD Ref: §9.1-3 — 실제 주간 주가 차트
from src.collectors.quarter_prices import weekly_last_closes
from datetime import date, timedelta

from src.finance.backfill import preliminary_delta, recent_periodic_targets


def test_weekly_last_closes_uses_actual_last_trading_day():
    closes = {
        "20260803": 100.0,
        "20260807": 110.0,
        "20260810": 120.0,
        "20260814": 130.0,
    }
    assert weekly_last_closes(closes) == {
        "20260807": 110.0,
        "20260814": 130.0,
    }


def test_final_numbers_preserve_delta_from_preliminary():
    result = preliminary_delta(
        {"is_estimate": True, "revenue": 100, "op": 10, "np": -3},
        {"revenue": 110, "op": 12, "np": 2},
    )
    assert result["revenue"]["delta_pct"] == 10
    assert result["op"]["delta"] == 2
    assert "delta_pct" not in result["np"]  # 적자↔흑자에 성장률을 만들지 않는다


def test_recent_periodic_targets_skip_already_refreshed_final(monkeypatch):
    disclosed = (date.today() - timedelta(days=1)).isoformat()
    rows = {
        "earnings_disclosures": [
            {"code": "000001", "doc_type": "periodic", "fiscal_year": 2026,
             "fiscal_quarter": 2, "disclosed_at": disclosed},
            {"code": "000002", "doc_type": "periodic", "fiscal_year": 2026,
             "fiscal_quarter": 2, "disclosed_at": disclosed},
            {"code": "000003", "doc_type": "periodic", "fiscal_year": 2026,
             "fiscal_quarter": 2, "disclosed_at": disclosed},
            {"code": "000004", "doc_type": "periodic", "fiscal_year": 2026,
             "fiscal_quarter": 2, "disclosed_at": disclosed, "report_nm": "[첨부정정]반기보고서"},
        ],
        "quarterly_fundamentals": [
            {"code": "000001", "fiscal_year": 2026, "fiscal_quarter": 2,
             "is_estimate": False, "revenue": 100, "op": 0, "updated_at": date.today().isoformat()},
            {"code": "000002", "fiscal_year": 2026, "fiscal_quarter": 2,
             "is_estimate": True, "updated_at": date.today().isoformat()},
            {"code": "000003", "fiscal_year": 2026, "fiscal_quarter": 2,
             "is_estimate": False, "revenue": None, "op": 10, "updated_at": date.today().isoformat()},
        ],
    }
    monkeypatch.setattr(
        "src.finance.backfill.select_all", lambda table, columns: rows[table]
    )
    targets = recent_periodic_targets(3)
    assert [row["code"] for row in targets] == ["000002", "000003"]


def test_same_receipt_standalone_fallback_recovers_and_preserves_scope(monkeypatch):
    from src.finance import backfill
    from src.collectors.dart_financials import FetchStats

    calls = []
    def single(corp, year, quarter, scope, **kwargs):
        calls.append(scope)
        return [
            {"account_id": account, "thstrm_amount": amount, "thstrm_add_amount": "700",
             "currency": "KRW", "fs_div": scope, "thstrm_nm": "제 17 기 3분기",
             "sj_div": "IS", "rcept_no": "20261113000054"}
            for account, amount in (("ifrs-full_Revenue", "100"), ("dart_OperatingIncomeLoss", "10"),
                                    ("ifrs-full_ProfitLoss", "0"))
        ]
    monkeypatch.setattr(backfill, "fetch_single_all", single)
    monkeypatch.setattr(backfill, "sleep", lambda seconds: None)
    target = {"code": "206650", "fiscal_year": 2026, "fiscal_quarter": 3, "rcept_no": "20261113000054"}
    stats = FetchStats(fs_div_fixed={"00927558": "CFS"})
    rows = []
    assert backfill._recover_periodic_income(rows, 2026, [target], {"00927558": "206650"}, stats, {}) == 1
    assert (rows[0]["revenue"], rows[0]["op"], rows[0]["np"]) == (100, 10, 0)
    assert rows[0]["is_estimate"] is False
    assert calls == ["CFS"]
    # A newly detected correction must never reuse the XBRL response for the old receipt.
    rows = []
    target["rcept_no"] = "20261113000055"
    assert backfill._recover_periodic_income(rows, 2026, [target], {"00927558": "206650"}, stats, {}) == 0
    assert rows == []

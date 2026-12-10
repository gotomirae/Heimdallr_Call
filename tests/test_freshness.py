# PRD Ref: §7, §9, §10 — 정정 후 갱신·변경 없는 재실행을 함께 검증한다.
from datetime import date

import pytest

from src.analysis.freshness import (
    facts_hash,
    render_excerpt,
    report_refresh_decision,
    select_excerpt,
)
from src.analysis import batch
from src.collectors import excerpt_run
from src.finance.backfill import recent_periodic_targets


def test_narrative_history_uses_prior_four_quarters_and_latest_correction(monkeypatch):
    from src.analysis.run import load_narrative_history

    rows = []
    for year, quarter in ((2025, 2), (2025, 3), (2025, 4), (2026, 1), (2026, 2)):
        rows.append({
            "code": "000001", "fiscal_year": year, "fiscal_quarter": quarter,
            "rcept_no": f"{year}{quarter}001", "sections": {"사업": f"{year}.{quarter}Q 주장"},
        })
    rows.append({
        **rows[-2], "rcept_no": "202610999", "sections": {"사업": "정정된 1Q 주장"},
    })
    monkeypatch.setattr("src.analysis.run.select_all", lambda *args, **kwargs: list(reversed(rows)))

    history = load_narrative_history("000001", 2026, 2)

    assert [(row["fiscal_year"], row["fiscal_quarter"]) for row in history] == [
        (2025, 2), (2025, 3), (2025, 4), (2026, 1),
    ]
    assert "정정된 1Q 주장" in history[-1]["excerpt"]
    assert "2026.2Q 주장" not in str(history)
    assert all("rcpNo=" in row["url"] for row in history)


def test_hash_ignores_collection_time_but_detects_financial_change():
    q = {"fiscal_year": 2026, "fiscal_quarter": 2, "revenue": 100}
    assert facts_hash([q], None) == facts_hash([{**q, "revenue": 100.0, "updated_at": "later"}], None)
    assert facts_hash([q], None) != facts_hash([{**q, "revenue": 110}], None)
    assert facts_hash([q], None) != facts_hash([q], "정정된 계약")


def test_report_refresh_waits_for_five_actual_market_sessions():
    rows = [{
        "fiscal_year": 2026,
        "fiscal_quarter": 0,
        "op_est": 100,
        "source": "naver",
        "snapshot_at": "2026-09-04T08:00:00+09:00",
    }]
    four_sessions = ["2026-09-07", "2026-09-08", "2026-09-09", "2026-09-10"]
    assert not report_refresh_decision(
        rows,
        four_sessions,
        filing_at="2026-09-04",
        year=2026,
        quarter=2,
        trading_days=5,
    ).ready


def test_report_refresh_requires_actual_consensus_change():
    base = {
        "fiscal_year": 2026,
        "fiscal_quarter": 0,
        "op_est": 100,
        "source": "naver",
    }
    sessions = ["2026-09-07", "2026-09-08", "2026-09-09", "2026-09-10", "2026-09-11"]
    unchanged = report_refresh_decision(
        [
            {**base, "snapshot_at": "2026-09-04T08:00:00+09:00"},
            {**base, "snapshot_at": "2026-09-11T08:00:00+09:00"},
        ],
        sessions,
        filing_at="2026-09-04",
        year=2026,
        quarter=2,
        trading_days=5,
    )
    changed = report_refresh_decision(
        [
            {**base, "snapshot_at": "2026-09-04T08:00:00+09:00"},
            {**base, "op_est": 120, "snapshot_at": "2026-09-11T08:00:00+09:00"},
        ],
        sessions,
        filing_at="2026-09-04",
        year=2026,
        quarter=2,
        trading_days=5,
    )
    assert unchanged.ready and not unchanged.changed
    assert changed.ready and changed.changed
    assert changed.context and changed.context["changes"][0]["before"]["op_est"] == "1E+2"
    assert changed.context["changes"][0]["after"]["op_est"] == "1.2E+2"
    search = unchanged.context["report_search"]
    assert search["published_from"] == "2026-09-04"
    assert search["published_through"] == "2026-09-11"
    assert search["priority_channels"] == []


def test_report_final_plan_searches_once_even_without_consensus_change(monkeypatch):
    picked = [{"code": "000001", "fiscal_year": 2026, "fiscal_quarter": 2}]
    tables = {
        "analyses": [{
            **picked[0],
            "created_at": "2026-09-04T09:00:00+09:00",
            "payload": {"_heimdallr": {"analysis_stage": "filing"}},
        }],
        "earnings_disclosures": [{
            **picked[0], "doc_type": "periodic", "disclosed_at": "2026-09-04",
        }],
        "consensus_snapshots": [],
        "index_snapshots": [
            {"index_name": "KOSPI", "snap_date": day}
            for day in ("2026-09-07", "2026-09-08", "2026-09-09", "2026-09-10", "2026-09-11")
        ],
    }
    monkeypatch.setattr(batch, "select_all", lambda table, *args, **kwargs: tables[table])

    pending, closures = batch.report_final_plan(picked)

    assert len(pending) == 1
    assert pending[0]["_analysis_stage"] == "report_final"
    assert pending[0]["_consensus_changed"] is False
    assert closures == []


def test_report_refresh_ignores_price_driven_per_change():
    """PER은 주가만 움직여도 바뀐다 — 리포트 변화나 유료 호출 근거가 아니다."""
    base = {
        "fiscal_year": 2026,
        "fiscal_quarter": 0,
        "np_est": 100,
        "fwd_per": 12,
        "source": "naver",
    }
    decision = report_refresh_decision(
        [
            {**base, "snapshot_at": "2026-09-04T08:00:00+09:00"},
            {**base, "fwd_per": 15, "snapshot_at": "2026-09-11T08:00:00+09:00"},
        ],
        ["2026-09-07", "2026-09-08", "2026-09-09", "2026-09-10", "2026-09-11"],
        filing_at="2026-09-04",
        year=2026,
        quarter=2,
        trading_days=5,
    )
    assert decision.ready and not decision.changed


def test_correction_selected_regardless_of_db_order_and_future_excluded():
    old = {"fiscal_year": 2026, "fiscal_quarter": 2, "rcept_no": "20260814001", "sections": {"사업": "옛 계약"}}
    new = {**old, "rcept_no": "20260904002", "sections": {"사업": "정정 계약"}}
    future = {**new, "fiscal_quarter": 3, "rcept_no": "20261114001"}
    for rows in ([old, new, future], [future, new, old]):
        assert select_excerpt(rows, 2026, 2) == new
    assert "정정 계약" in render_excerpt(new, 2026, 2)


def test_collector_fetches_correction_once_then_stops(monkeypatch):
    old = {"code": "000001", "fiscal_year": 2026, "fiscal_quarter": 2, "rcept_no": "20260814001", "report_nm": "반기보고서"}
    new = {**old, "rcept_no": "20260904002", "report_nm": "[기재정정]반기보고서"}
    tables = {"earnings_disclosures": [old, new], "disclosure_excerpts": [old]}
    monkeypatch.setattr(excerpt_run, "select_all", lambda table, *a, **k: tables[table])
    monkeypatch.setattr(excerpt_run, "attractiveness_rank", lambda: {})
    assert excerpt_run.targets(10, ["000001"]) == [new]
    from src.collectors.dart_excerpt import ORDER_METRIC_MARKER
    tables["disclosure_excerpts"].append({**new, "order_marker": ORDER_METRIC_MARKER})
    assert excerpt_run.targets(10, ["000001"]) == []


def test_attachment_correction_does_not_replace_periodic_business_body(monkeypatch):
    # 140670 실측: 9/29 첨부정정은 document.xml status 014, 8/14 본문은 존재한다.
    original = {"code": "140670", "fiscal_year": 2026, "fiscal_quarter": 2,
                "rcept_no": "20260814002367", "report_nm": "[첨부추가]반기보고서 (2026.06)"}
    attachment = {**original, "rcept_no": "20260929000169",
                  "report_nm": "[첨부정정]반기보고서 (2026.06)"}
    tables = {"earnings_disclosures": [original, attachment], "disclosure_excerpts": []}
    monkeypatch.setattr(excerpt_run, "select_all", lambda table, *a, **k: tables[table])
    monkeypatch.setattr(excerpt_run, "attractiveness_rank", lambda: {})
    assert excerpt_run.targets(10, ["140670"]) == [original]
    tables["disclosure_excerpts"] = [{**original, "order_marker": excerpt_run.ORDER_METRIC_MARKER}]
    assert excerpt_run.targets(10, ["140670"]) == []


def test_order_backfill_shards_are_disjoint_and_complete(monkeypatch):
    filings = [{"code": f"{i:06d}", "fiscal_year": 2026, "fiscal_quarter": 2,
                "rcept_no": f"20260814{i:06d}", "report_nm": "반기보고서"}
               for i in range(24)]
    monkeypatch.setattr(excerpt_run, "select_all", lambda table, *a, **k:
                        filings if table == "earnings_disclosures" else [])
    monkeypatch.setattr(excerpt_run, "attractiveness_rank", lambda: {})
    shards = [{r["rcept_no"] for r in excerpt_run.targets(
        100, None, all_universe=True, shard_index=i, shard_count=4,
    )} for i in range(4)]
    assert set.union(*shards) == {r["rcept_no"] for r in filings}
    assert sum(map(len, shards)) == len(filings)
    assert all(shards)
    with pytest.raises(ValueError):
        excerpt_run.targets(100, None, all_universe=True, shard_index=4, shard_count=4)


def test_non_calendar_reports_keep_distinct_end_dates(monkeypatch):
    rows = [{"code": "004310", "fiscal_year": None, "fiscal_quarter": None,
             "rcept_no": receipt, "report_nm": name} for receipt, name in (
                 ("20260715000001", "반기보고서 (2026.05)"),
                 ("20260415000001", "분기보고서 (2026.02)"),
                 ("20260228000001", "사업보고서 (2025.11)"),
             )]
    monkeypatch.setattr(excerpt_run, "select_all", lambda table, *a, **k:
                        rows if table == "earnings_disclosures" else [])
    monkeypatch.setattr(excerpt_run, "attractiveness_rank", lambda: {})
    found = excerpt_run.targets(10, ["004310"], history_quarters=10)
    assert [r["_order_period"]["end"] for r in found] == ["2026-05-31", "2026-02-28", "2025-11-30"]
    assert [r["_order_period"]["fiscalQuarter"] for r in found] == [2, 1, 4]


def test_legacy_excerpt_without_order_check_is_backfilled_once(monkeypatch):
    filing = {"code": "000001", "fiscal_year": 2026, "fiscal_quarter": 2,
              "rcept_no": "20260814001", "report_nm": "반기보고서"}
    tables = {"earnings_disclosures": [filing],
              "disclosure_excerpts": [{**filing, "sections": {"매출 및 수주상황": "구 발췌"}}]}
    monkeypatch.setattr(excerpt_run, "select_all", lambda table, *a, **k: tables[table])
    monkeypatch.setattr(excerpt_run, "attractiveness_rank", lambda: {})
    assert excerpt_run.targets(10, ["000001"]) == [filing]


def test_all_universe_excerpt_scope_includes_gate_failures(monkeypatch):
    """수주 전용 예약 수집은 게이트 탈락 종목도 최신 정기보고서를 받아야 한다."""
    filing = {"code": "000099", "fiscal_year": 2026, "fiscal_quarter": 2,
              "rcept_no": "20260814099", "report_nm": "반기보고서", "disclosed_at": "2026-08-14"}
    tables = {
        "earnings_disclosures": [filing],
        "disclosure_excerpts": [],
        "screen_results": [{"code": "000001", "gate_passed": True}],
    }
    monkeypatch.setattr(excerpt_run, "select_all", lambda table, *a, **k: tables[table])
    monkeypatch.setattr(excerpt_run, "attractiveness_rank", lambda: {})
    assert excerpt_run.targets(10, None) == []
    assert excerpt_run.targets(10, None, all_universe=True) == [filing]


def test_order_history_backfill_round_robins_period_depth(monkeypatch):
    rows = [
        {"code": code, "fiscal_year": 2026, "fiscal_quarter": quarter,
         "rcept_no": f"2026{quarter}{code}", "report_nm": "분기보고서", "disclosed_at": f"2026-0{quarter + 3}-15"}
        for code in ("000001", "000002") for quarter in (1, 2)
    ]
    latest_done = {"rcept_no": "20262000001", "fiscal_year": 2026, "fiscal_quarter": 2,
                   "order_marker": excerpt_run.ORDER_METRIC_MARKER}
    tables = {"earnings_disclosures": rows, "disclosure_excerpts": [latest_done], "screen_results": []}
    monkeypatch.setattr(excerpt_run, "select_all", lambda table, *a, **k: tables[table])
    monkeypatch.setattr(excerpt_run, "attractiveness_rank", lambda: {"000001": 90, "000002": 80})
    found = excerpt_run.targets(10, None, all_universe=True, history_quarters=2)
    assert [(row["code"], row["fiscal_quarter"]) for row in found] == [
        ("000002", 2), ("000001", 1), ("000002", 1),
    ]


def test_analysis_refreshes_changed_facts_once(monkeypatch):
    q = {"code": "000001", "fiscal_year": 2026, "fiscal_quarter": 2, "revenue": 100, "is_estimate": False}
    a = {**q, "payload": {"_heimdallr": {"analysis_stage": "final", "facts_hash": facts_hash([q], None)}}}
    tables = {"analyses": [a], "quarterly_fundamentals": [q], "disclosure_excerpts": []}
    monkeypatch.setattr(batch, "select_all", lambda table, *a, **k: tables[table])
    assert ("000001", 2026, 2) in batch.already_analyzed(refresh_finalized=True)
    q["revenue"] = 110
    assert not batch.already_analyzed(refresh_finalized=True)
    a["payload"]["_heimdallr"]["facts_hash"] = facts_hash([q], None)
    assert ("000001", 2026, 2) in batch.already_analyzed(refresh_finalized=True)


def test_legacy_analysis_is_not_mass_refreshed_by_collection_timestamp(monkeypatch):
    """메타 보강일은 새 실적 이벤트가 아니다 — 레거시 전량 재결제를 막는다."""
    q = {
        "code": "000001",
        "fiscal_year": 2026,
        "fiscal_quarter": 2,
        "revenue": 100,
        "is_estimate": False,
        "updated_at": "2026-09-05T09:00:00+00:00",
        "delta_from_preliminary": None,
    }
    a = {
        "code": "000001",
        "fiscal_year": 2026,
        "fiscal_quarter": 2,
        "created_at": "2026-08-20T09:00:00+00:00",
        "payload": {"why_now": "기존 분석"},
    }
    tables = {"analyses": [a], "quarterly_fundamentals": [q], "disclosure_excerpts": []}
    monkeypatch.setattr(batch, "select_all", lambda table, *a, **k: tables[table])
    assert ("000001", 2026, 2) in batch.already_analyzed(refresh_finalized=True)


def test_same_failed_evidence_is_not_paid_again(monkeypatch):
    q = {
        "code": "000001",
        "fiscal_year": 2026,
        "fiscal_quarter": 2,
        "revenue": 100,
        "is_estimate": False,
    }
    evidence_hash = facts_hash([q], None)
    a = {
        "code": "000001",
        "fiscal_year": 2026,
        "fiscal_quarter": 2,
        "created_at": "2026-09-05T09:00:00+00:00",
        "payload": {
            "_heimdallr": {
                "last_attempt": {
                    "stage": "filing",
                    "evidence_hash": evidence_hash,
                    "status": "failed",
                }
            }
        },
    }
    tables = {"analyses": [a], "quarterly_fundamentals": [q], "disclosure_excerpts": []}
    monkeypatch.setattr(batch, "select_all", lambda table, *a, **k: tables[table])
    assert ("000001", 2026, 2) in batch.already_analyzed(refresh_finalized=True)


def test_same_day_correction_detected_after_original_collection(monkeypatch):
    today = date.today().isoformat()
    d = {"code": "000001", "doc_type": "periodic", "fiscal_year": 2026, "fiscal_quarter": 2,
         "disclosed_at": today, "detected_at": today + "T08:00:00+00:00"}
    f = {**d, "is_estimate": False, "revenue": 100, "op": 10,
         "updated_at": today + "T07:00:00+00:00"}
    tables = {"earnings_disclosures": [d], "quarterly_fundamentals": [f]}
    monkeypatch.setattr("src.finance.backfill.select_all", lambda table, *a, **k: tables[table])
    assert recent_periodic_targets(7) == [d]
    f["updated_at"] = today + "T09:00:00+00:00"
    assert recent_periodic_targets(7) == []


def test_outcome_refresh_preserves_original_judgment_and_measured_return(monkeypatch):
    from src.analysis import outcome_run
    from src.analysis.outcome import Outcome

    old = {"code": "000001", "fiscal_year": 2026, "fiscal_quarter": 2,
           "grade_at_announce": "○", "score_at_announce": 70, "pri_at_announce": 20,
           "ret_d5": 12, "excess_d5": 10}
    captured = []

    class DB:
        def table(self, name):
            return self
        def upsert(self, rows, **kwargs):
            captured.extend(rows)
            return self
        def execute(self):
            return None

    monkeypatch.setattr(outcome_run, "select_all", lambda *a, **k: [old])
    monkeypatch.setattr(outcome_run, "get_client", lambda: DB())
    outcome_run.save([Outcome(code="000001", fiscal_year=2026, fiscal_quarter=2,
                             announce_date="2026-08-14", grade_at_announce="★",
                             score_at_announce=95, pri_at_announce=5, horizons={})])
    assert captured[0]["grade_at_announce"] == "○"
    assert captured[0]["score_at_announce"] == 70
    assert captured[0]["ret_d5"] == 12
    assert captured[0]["excess_d5"] == 10


def test_daily_refresh_keeps_consensus_but_no_automatic_report_generation():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    daily = (root / ".github/workflows/universe_daily.yml").read_text(encoding="utf-8")
    poll = (root / ".github/workflows/disclosure_poll.yml").read_text(encoding="utf-8")
    assert "src.collectors.consensus_run --save" in daily
    assert "src.analysis.batch" not in daily and "src.analysis.batch" not in poll


def _unreflected(monkeypatch, tables, now):
    from datetime import datetime, timezone
    from src.finance import backfill

    monkeypatch.setattr(backfill, "select_all", lambda table, *a, **k: tables[table])
    return backfill.unreflected_code_targets(7, now=datetime.fromisoformat(now).replace(tzinfo=timezone.utc))


def _final(code, year, quarter, updated, revenue=1, op=1):
    return {"code": code, "fiscal_year": year, "fiscal_quarter": quarter, "is_estimate": False,
            "revenue": revenue, "op": op, "updated_at": updated}


def _report(code, name, year, quarter, disclosed, detected):
    return {"code": code, "doc_type": "periodic", "report_nm": name, "fiscal_year": year,
            "fiscal_quarter": quarter, "disclosed_at": disclosed, "detected_at": detected}


def test_new_universe_entrant_without_fundamentals_is_backfilled(monkeypatch):
    """T310 — 편입 전에 낸 보고서는 조회창 밖이라 재무 이력이 영영 비어 있었다."""
    tables = {
        "krx_universe": [
            {"code": "000001", "corp_code": "1", "is_excluded": False, "market_cap_krw": 3},
            {"code": "000002", "corp_code": "2", "is_excluded": False, "market_cap_krw": 2},
            {"code": "000003", "corp_code": "3", "is_excluded": True, "market_cap_krw": 1},
            {"code": "000004", "corp_code": None, "is_excluded": False, "market_cap_krw": 1},
        ],
        # 잠정치만 있는 종목은 이력이 있는 종목이다 — 정기보고서 경로가 맡는다.
        "quarterly_fundamentals": [dict(_final("000001", 2026, 3, "2026-11-10T00:00:00+00:00"), is_estimate=True)],
        "earnings_disclosures": [],
    }
    assert _unreflected(monkeypatch, tables, "2026-12-09T00:00:00") == (["000002"], [])


def test_non_december_report_is_refetched_until_structured_data_settles(monkeypatch):
    """T310 — 분기 판정 불가 보고서는 분기 키가 없어 확정 재무 갱신에서 항상 빠졌다(JTC 실측)."""
    tables = {
        "krx_universe": [{"code": "950170", "corp_code": "1", "is_excluded": False, "market_cap_krw": 1}],
        "quarterly_fundamentals": [_final("950170", 2026, 1, "2026-10-03T18:44:00+00:00")],
        "earnings_disclosures": [
            _report("950170", "반기보고서 (2026.08)", None, None, "2026-10-30", "2026-10-30T09:00:00+00:00"),
            _report("950170", "[첨부정정]반기보고서 (2026.08)", None, None, "2026-10-31", "2026-10-31T09:00:00+00:00"),
        ],
    }
    assert _unreflected(monkeypatch, tables, "2026-10-30T11:00:00") == ([], ["950170"])
    # 감지 직후의 갱신은 옛 숫자를 다시 쓴 것일 수 있다 — 대기 시간 안에는 계속 받는다.
    tables["quarterly_fundamentals"] = [_final("950170", 2026, 1, "2026-10-30T11:05:00+00:00")]
    assert _unreflected(monkeypatch, tables, "2026-10-30T13:00:00") == ([], ["950170"])
    tables["quarterly_fundamentals"].append(_final("950170", 2026, 2, "2026-10-31T09:05:00+00:00"))
    assert _unreflected(monkeypatch, tables, "2026-10-31T11:00:00") == ([], [])
    # 조회창을 벗어난 보고서는 다시 읽지 않는다.
    tables["quarterly_fundamentals"] = [_final("950170", 2026, 1, "2026-10-03T18:44:00+00:00")]
    assert _unreflected(monkeypatch, tables, "2026-11-09T00:00:00") == ([], [])


def test_calendar_looking_report_is_left_to_keyed_path_then_refetched_once(monkeypatch):
    """T310 — 6월 결산의 `분기보고서 (2026.09)`는 (2026, 3)으로 읽히지만 그 키의 행은 생기지 않는다."""
    tables = {
        "krx_universe": [
            {"code": "000001", "corp_code": "1", "is_excluded": False, "market_cap_krw": 2},
            {"code": "000002", "corp_code": "2", "is_excluded": False, "market_cap_krw": 1},
        ],
        "quarterly_fundamentals": [
            _final("000001", 2026, 3, "2026-11-13T10:00:00+00:00"),  # 12월 결산: 키가 채워졌다
            _final("000002", 2026, 1, "2026-11-13T10:00:00+00:00"),  # 6월 결산: 1분기로 실렸다
        ],
        "earnings_disclosures": [
            _report("000001", "분기보고서 (2026.09)", 2026, 3, "2026-11-13", "2026-11-13T09:00:00+00:00"),
            _report("000002", "분기보고서 (2026.09)", 2026, 3, "2026-11-13", "2026-11-13T09:00:00+00:00"),
        ],
    }
    assert _unreflected(monkeypatch, tables, "2026-11-13T12:00:00") == ([], [])
    assert _unreflected(monkeypatch, tables, "2026-11-14T10:00:00") == ([], ["000002"])
    tables["quarterly_fundamentals"][1] = _final("000002", 2026, 1, "2026-11-14T11:00:00+00:00")
    assert _unreflected(monkeypatch, tables, "2026-11-14T13:00:00") == ([], [])


def test_reincluded_stock_without_disclosure_row_is_refetched_weekly(monkeypatch):
    """T310 ④ — 제외 중에 낸 보고서는 공시 행도 없다(피델릭스 실측). 뒤처진 종목으로 잡는다."""
    universe = [{"code": f"{i:06d}", "corp_code": str(i), "is_excluded": False, "market_cap_krw": 100 - i}
                for i in range(1, 21)]
    funds = [_final(f"{i:06d}", 2026, 3, "2026-11-16T00:00:00+00:00") for i in range(1, 20)]
    funds.append(_final("000020", 2026, 2, "2026-09-30T00:00:00+00:00"))
    tables = {"krx_universe": universe, "quarterly_fundamentals": funds, "earnings_disclosures": []}
    assert _unreflected(monkeypatch, tables, "2026-12-10T00:00:00") == ([], ["000020"])
    # 받고 나면(새 분기가 안 생겨도) 조회창 동안 쉰다 — 결산월이 다른 종목을 매번 읽지 않는다.
    funds[-1] = _final("000020", 2026, 2, "2026-12-10T01:00:00+00:00")
    assert _unreflected(monkeypatch, tables, "2026-12-10T03:00:00") == ([], [])
    assert _unreflected(monkeypatch, tables, "2026-12-18T00:00:00") == ([], ["000020"])


def test_laggard_rule_stays_quiet_while_a_season_is_still_filling(monkeypatch):
    """절반만 새 분기를 냈을 때 나머지를 한꺼번에 다시 읽지 않는다(기준 비율 미달)."""
    universe = [{"code": f"{i:06d}", "corp_code": str(i), "is_excluded": False, "market_cap_krw": 100 - i}
                for i in range(1, 21)]
    funds = [_final(f"{i:06d}", 2026, 3, "2026-11-16T00:00:00+00:00") for i in range(1, 21)]
    funds += [_final(f"{i:06d}", 2026, 4, "2027-03-10T00:00:00+00:00") for i in range(1, 11)]
    tables = {"krx_universe": universe, "quarterly_fundamentals": funds, "earnings_disclosures": []}
    assert _unreflected(monkeypatch, tables, "2027-03-12T00:00:00") == ([], [])


def _basis_row(fs_div, year, quarter, revenue=10, op=1, estimate=False):
    return {"code": "000001", "fiscal_year": year, "fiscal_quarter": quarter, "fs_div": fs_div,
            "is_estimate": estimate, "revenue": revenue, "op": op}


def test_basis_switch_replaces_whole_history_only_when_yoy_survives():
    """T311 — 연결을 그만 낸 회사는 이력 전체를 별도로 바꾼다. 한 분기만 섞지 않는다(T2)."""
    from src.finance.backfill import basis_switch_rows

    old = [_basis_row("CFS", 2025, q) for q in (1, 2, 3, 4)] + [_basis_row("CFS", 2026, q) for q in (1, 2)]
    new = [_basis_row("OFS", 2025, q) for q in (1, 2, 3, 4)] + [_basis_row("OFS", 2026, q) for q in (1, 2, 3)]
    assert basis_switch_rows(old, new, (2026, 3)) == new
    # 지금 기준에 그 분기가 이미 있으면 바꿀 이유가 없다
    assert basis_switch_rows(old + [_basis_row("CFS", 2026, 3)], new, (2026, 3)) is None
    # 잠정치만 있는 것은 '있다'가 아니다 — 확정치가 다른 기준으로만 나왔으면 바꾼다
    assert basis_switch_rows(old + [_basis_row("CFS", 2026, 3, estimate=True)], new, (2026, 3)) == new
    # 전년 동분기가 없으면 YoY가 안 선다 — 그대로 둔다
    assert basis_switch_rows(old, [r for r in new if (r["fiscal_year"], r["fiscal_quarter"]) != (2025, 3)], (2026, 3)) is None
    # 새 기준에도 그 분기가 없거나 영업이익이 결측이면 그대로 둔다
    assert basis_switch_rows(old, new[:-1], (2026, 3)) is None
    assert basis_switch_rows(old, new[:-1] + [_basis_row("OFS", 2026, 3, op=None)], (2026, 3)) is None
    # 새 행에 두 기준이 섞였거나 같은 기준이면 거부한다
    assert basis_switch_rows(old, new + [_basis_row("CFS", 2024, 4)], (2026, 3)) is None
    assert basis_switch_rows(old, [dict(r, fs_div="CFS") for r in new], (2026, 3)) is None


def test_late_detected_periodic_report_is_a_flash_candidate(monkeypatch):
    """T310 — 공시일이 창 밖이어도 이제야 감지된 보고서는 즉시 알림 대상이다."""
    from src.notify import batch

    rows = {
        ("earnings_disclosures", "disclosed_at"): [],
        ("earnings_disclosures", "detected_at"): [
            {"code": "032580", "fiscal_year": 2026, "fiscal_quarter": 3, "report_nm": "[기재정정]분기보고서 (2026.09)"},
            {"code": "000002", "fiscal_year": 2026, "fiscal_quarter": 3, "report_nm": "[첨부추가]분기보고서 (2026.09)"},
            {"code": "000003", "fiscal_year": None, "fiscal_quarter": None, "report_nm": "분기보고서 (2026.10)"},
        ],
        ("quarterly_fundamentals", "disclosed_at"): [],
    }

    class Query:
        def __init__(self, table): self.table, self.since = table, None
        def select(self, *_): return self
        def gte(self, column, _): self.since = column; return self
        def eq(self, *_): return self
        def order(self, *_): return self
        def range(self, *_): return self
        def execute(self): return type("R", (), {"data": rows[(self.table, self.since)]})()

    monkeypatch.setattr(batch, "get_client", lambda: type("C", (), {"table": lambda self, t: Query(t)})())
    assert batch.recent_flash_periods(7) == {("032580", 2026, 3)}


def test_disclosure_poll_fills_unreflected_financials_before_screening():
    from pathlib import Path

    import yaml
    steps = yaml.safe_load((Path(__file__).parents[1] / ".github/workflows/disclosure_poll.yml").read_text(encoding="utf-8"))["jobs"]["poll"]["steps"]
    runs = [s.get("run", "") for s in steps]
    fill = next(i for i, r in enumerate(runs) if "--unreflected-days" in r)
    assert steps[fill]["continue-on-error"] and runs[fill].startswith("timeout ")
    assert fill < next(i for i, r in enumerate(runs) if "src.finance.enrich" in r)

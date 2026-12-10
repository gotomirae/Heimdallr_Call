# PRD Ref: §5.1(L2), §13 (P2 검증 게이트) · traps.md T1, T2, T3
"""P2 분기 재무 백필.

    python -m src.finance.backfill --spot            # 3사 × 8분기 검증표 (게이트)
    python -m src.finance.backfill --save            # 전 종목 배치 → DB
    python -m src.finance.backfill --save --limit 50 # 상위 50종목만 (예행)
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from time import sleep

from src.collectors.dart_financials import (
    REQUEST_INTERVAL_SEC,
    FetchStats,
    collect_year,
    detect_restatement,
    fetch_single_all,
    verified_standalone_income,
)
from src.config.constants import (
    DART_MULTI_ACNT_BATCH_SIZE,
    DART_MULTI_ACNT_MAX_CORP_CODES,
    DATA_START_QUARTER,
    DATA_START_YEAR,
    UNPERIODED_REPORT_RETRY_HOURS,
    UNREFLECTED_DISCLOSURE_LOOKBACK_DAYS,
    UNREFLECTED_LAGGARD_MIN_SHARE,
    UNREFLECTED_NEW_ENTRANT_LIMIT,
)
from src.db.supabase_client import get_client, select_all
from src.finance.quarterize import QuarterValue
from src.utils.console import enable_utf8_stdout

# 검증 게이트 대상 (PRD §13) — 대형·연결 / 중형·코스닥 / 중소형·변동성
SPOT_COMPANIES = {
    "00126380": ("005930", "삼성전자"),
    "00369657": ("058470", "리노공업"),
    "00298340": ("039440", "에스티아이"),
}

# 수집 대상 연도는 constants.DATA_START_YEAR 하한을 따른다.


def _fmt(value: int | None, unit: float = 1e8) -> str:
    """억원 단위. None은 '—'로 (0과 구분)."""
    return "—" if value is None else f"{value / unit:,.0f}"


def _quarter_rows(
    results, corp_code: str, field: str, years: list[int]
) -> list[tuple[int, int, QuarterValue]]:
    out = []
    for year in years:
        company = results.get(year, {}).get(corp_code)
        if company is None:
            continue
        per_quarter = company.quarters.get(field, {})
        for quarter in (1, 2, 3, 4):
            qv = per_quarter.get(quarter)
            if qv is not None:
                out.append((year, quarter, qv))
    return out


def spot_check(years: list[int]) -> int:
    stats = FetchStats()
    results = {y: collect_year(list(SPOT_COMPANIES), y, stats=stats) for y in years}

    line = "═" * 78
    print(line)
    print(f"P2 검증 게이트 — 3사 × 8분기 (단위: 억원) · {date.today()}")
    print(line)
    print(f"DART 호출 {stats.calls}콜 · 레코드 {stats.records:,}건 · "
          f"status {dict(stats.status_counts)}")

    problems = 0
    for corp_code, (code, name) in SPOT_COMPANIES.items():
        fs_div = stats.fs_div_fixed.get(corp_code)
        print(f"\n■ {name} ({code}) · fs_div={fs_div}")
        print(f"  {'분기':<9}{'매출액':>14}{'영업이익':>14}{'산출근거':>18}{'단독값차이':>14}")

        revenue = dict(((y, q), v) for y, q, v in _quarter_rows(results, corp_code, "revenue", years))
        op = dict(((y, q), v) for y, q, v in _quarter_rows(results, corp_code, "op", years))

        keys = sorted(set(revenue) | set(op))[-10:]
        for year, quarter in keys:
            rv = revenue.get((year, quarter))
            ov = op.get((year, quarter))
            src = (rv.source if rv else None) or (ov.source if ov else None) or "-"
            reason = (rv.reason if rv else None) or (ov.reason if ov else None)
            mism = rv.standalone_mismatch if rv else None
            mism_txt = "0" if mism == 0 else (_fmt(mism) if mism is not None else "—")
            if mism not in (None, 0):
                problems += 1
            flag = "" if not reason else f"  ⚠{reason}"
            print(f"  {year}.{quarter}Q   {_fmt(rv.value if rv else None):>14}"
                  f"{_fmt(ov.value if ov else None):>14}{src:>18}{mism_txt:>14}{flag}")

        # ★ 교차 공시 대조 — 이것이 진짜 검증이다.
        #   "4분기 합 == 연간"은 Q4를 연간−3Q누적으로 만들었으니 항등식이라 검증이 안 된다.
        #   대신 **다음 해 보고서에 실린 전년동기 값**(frmtrm)과 대조한다.
        #   다른 공시에서 온 숫자이므로 독립 검증이고, 어긋나면 그 자체가 재작성 신호다(T3).
        for field, label in (("revenue", "매출"), ("op", "영업이익")):
            table = revenue if field == "revenue" else op
            for year in years[1:]:
                company = results.get(year, {}).get(corp_code)
                if company is None:
                    continue
                reported = company.prior_year_reported.get(field, {})
                for quarter in (1, 2, 3, 4):
                    said = reported.get(quarter)
                    if said is None:
                        continue
                    quads = [table.get((year - 1, q)) for q in range(1, quarter + 1)]
                    if not all(q is not None and q.is_measured for q in quads):
                        continue
                    mine = sum(q.value for q in quads)
                    delta = said - mine
                    mark = "✓" if delta == 0 else ("≈" if abs(delta) <= abs(mine) * 0.001 else "✗")
                    if mark == "✗":
                        problems += 1
                    if mark != "✓":
                        print(f"    {mark} {label} {year - 1}년 {quarter}Q누적 대조: "
                              f"내 계산 {_fmt(mine)}억 vs {year}년 공시 {_fmt(said)}억 "
                              f"(차이 {_fmt(delta)}억) — 재작성 가능성(T3)")
                print(f"    ✓ {label} {year - 1}년 누적 대조 완료 "
                      f"({sum(1 for q in (1,2,3,4) if reported.get(q) is not None)}개 시점)")

    print(f"\n계정 매칭 실패: {dict(stats.account_misses) or '없음'}")
    print(f"단독값 불일치 분기: {problems}건")
    print(line)
    return 0 if problems == 0 else 1


def _before_floor(year: int, quarter: int) -> bool:
    """데이터 시작 하한(constants.DATA_START_*)보다 앞선 분기인가."""
    return (year, quarter) < (DATA_START_YEAR, DATA_START_QUARTER)


def preliminary_delta(preliminary: dict | None, final: dict) -> dict | None:
    if not preliminary or preliminary.get("is_estimate") is not True:
        return None
    out: dict[str, dict] = {}
    for field in ("revenue", "op", "np"):
        before, after = preliminary.get(field), final.get(field)
        if before is None or after is None:
            continue
        item = {"preliminary": before, "final": after, "delta": after - before}
        if before > 0 and after > 0:
            item["delta_pct"] = (after - before) / before * 100
        out[field] = item
    return out or None


def _rows_for_db(
    company,
    code: str,
    year: int,
    preliminary: dict[tuple[str, int, int, str], dict] | None = None,
) -> list[dict]:
    out = []
    for quarter in (1, 2, 3, 4):
        if _before_floor(year, quarter):
            continue
        row = {
            "code": code,
            "fiscal_year": year,
            "fiscal_quarter": quarter,
            "fs_div": company.fs_div,
            "source": "dart_periodic",
            "is_estimate": False,
        }
        measured = False
        for field in ("revenue", "op", "np"):
            qv = company.quarters.get(field, {}).get(quarter)
            row[field] = qv.value if qv else None
            measured = measured or (qv is not None and qv.is_measured)
        if measured:  # 전부 결측인 분기는 저장하지 않는다
            old = (preliminary or {}).get((code, year, quarter, company.fs_div))
            delta = preliminary_delta(old, row)
            if delta:
                row["delta_from_preliminary"] = delta
            row["updated_at"] = datetime.now(timezone.utc).isoformat()
            out.append(row)
    return out


def codes_missing_revenue() -> list[str]:
    """매출이 하나라도 결측인 종목 (T39 폴백 대상).

    영업이익은 있는데 매출만 없는 회사가 있다 — 주요계정 API가 매출 계정을
    아예 반환하지 않기 때문이다. 전량 재수집은 비싸므로 이 종목들만 다시 돈다.
    """
    missing: set[str] = set()
    for row in select_all("quarterly_fundamentals", "code,revenue"):
        if row["revenue"] is None:
            missing.add(row["code"])
    return sorted(missing)


def recent_periodic_targets(days: int) -> list[dict]:
    """아직 확정 재무에 반영되지 않은 최근 정기보고서만 반환한다.

    공시 폴링은 시즌 중 하루 수십 번 돈다. 날짜만 보고 최근 3일치를 매번
    다시 모으면 같은 DART 보고서를 100회 넘게 읽게 되므로, 해당 분기의
    확정 행이 공시일 이후 갱신됐으면 완료로 본다.
    """
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    disclosures = [
        row for row in select_all(
            "earnings_disclosures",
            "code,doc_type,report_nm,fiscal_year,fiscal_quarter,disclosed_at,detected_at,rcept_no",
        )
        if row.get("doc_type") == "periodic"
        and not any(tag in "".join((row.get("report_nm") or "").split())
                    for tag in ("[첨부정정]", "[첨부추가]"))
        and row.get("fiscal_year") is not None
        and row.get("fiscal_quarter") is not None
        and str(row.get("disclosed_at") or "")[:10] >= cutoff
    ]
    if not disclosures:
        return []

    wanted = {
        (r["code"], r["fiscal_year"], r["fiscal_quarter"])
        for r in disclosures
    }
    refreshed: dict[tuple[str, int, int], str] = {}
    for row in select_all(
        "quarterly_fundamentals",
        "code,fiscal_year,fiscal_quarter,is_estimate,revenue,op,updated_at",
    ):
        key = (row["code"], row["fiscal_year"], row["fiscal_quarter"])
        if (key not in wanted or row.get("is_estimate") is not False
                or row.get("revenue") is None or row.get("op") is None):
            continue
        updated = str(row.get("updated_at") or "")
        if updated > refreshed.get(key, ""):
            refreshed[key] = updated

    # 같은 종목·분기의 정정공시가 여러 건이면 가장 최근 공시만 비교한다.
    newest: dict[tuple[str, int, int], dict] = {}
    for row in disclosures:
        key = (row["code"], row["fiscal_year"], row["fiscal_quarter"])
        ordering = lambda r: (str(r.get("disclosed_at") or ""), str(r.get("detected_at") or ""), str(r.get("rcept_no") or ""))
        if key not in newest or ordering(row) > ordering(newest[key]):
            newest[key] = row

    return sorted(
        (
            row for key, row in newest.items()
            if refreshed.get(key, "") < max(str(row.get("disclosed_at") or ""), str(row.get("detected_at") or ""))
        ),
        key=lambda row: (row["code"], row["fiscal_year"], row["fiscal_quarter"]),
    )


def _attachment_only(report_nm: str | None) -> bool:
    name = "".join((report_nm or "").split())
    return any(tag in name for tag in ("[첨부정정]", "[첨부추가]"))


def unreflected_code_targets(days: int, *, now: datetime | None = None) -> tuple[list[str], list[str]]:
    """분기 키로는 잡히지 않는 미반영 종목 — (신규 편입, 종목 단위로 다시 받을 보고서 제출사).

    `recent_periodic_targets`는 (종목, 연도, 분기)로 대조하므로 아래가 **에러 없이 빠진다**(T310).
    ① 시총 하한을 새로 넘어 편입된 종목: 편입 전에 낸 보고서는 조회창 밖이라 재무 이력이
       영영 비어 있다. 실측 2026-12-09: 아이티센엔텍·KTcs·이글루·파이오링크.
    ② 12월 결산이 아닌 회사: `period_of`가 달력분기를 추측하지 않아 (None, None)이다.
       실측: JTC 반기보고서(2026.08)가 10/30 접수 후 40일간 미반영.
    ③ 이름은 달력분기처럼 읽히지만 회계분기가 다른 보고서: 6월 결산의 `분기보고서 (2026.09)`는
       (2026, 3)으로 읽히나 OpenDART에는 1분기로 실린다 — 그 키의 확정 행은 끝내 생기지 않는다.

    SC: 어느 분기 행이 생길지 모르므로 종목 단위로 본다. OpenDART 구조화 재무는 접수보다 늦게
    열릴 수 있어, 감지 후 `UNPERIODED_REPORT_RETRY_HOURS`가 지난 뒤의 갱신이 있어야 완료다
    (그 전의 갱신은 옛 숫자를 다시 쓴 것일 수 있다). ③은 분기 키 경로가 그 시간 동안 못 채운
    경우에만 한 번 받는다 — 시즌 피크에 두 경로가 같은 종목을 겹쳐 읽지 않게 한다.
    ④ 공시 행 자체가 없는 종목: 제외 상태에서 보고서를 내고 다시 편입되면(피델릭스 실측,
       2026-11-12 접수) 공시 목록 단계에서 버려져 ①~③ 어디에도 걸리지 않는다. 활성 종목의
       `UNREFLECTED_LAGGARD_MIN_SHARE` 이상이 도달한 최신 확정 분기보다 뒤처졌고 조회창 동안
       확정 재무 갱신이 없던 종목을 받는다. 받으면 갱신 시각이 찍혀 조회창만큼 쉰다 —
       결산월이 달라 늘 뒤처져 보이는 종목도 주 1회로 묶인다.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = (now.date() - timedelta(days=days)).isoformat()
    active = [
        row for row in select_all(
            "krx_universe", "code,corp_code,is_excluded,market_cap_krw",
            order="market_cap_krw", desc=True,
        )
        if row.get("corp_code") and not row.get("is_excluded")
    ]
    active_codes = {row["code"] for row in active}

    last_final: dict[str, str] = {}
    final_keys: set[tuple[str, int, int]] = set()
    known: set[str] = set()
    for row in select_all(
        "quarterly_fundamentals",
        "code,fiscal_year,fiscal_quarter,is_estimate,revenue,op,updated_at",
    ):
        known.add(row["code"])
        if row.get("is_estimate") is not False:
            continue
        updated = str(row.get("updated_at") or "")
        if updated > last_final.get(row["code"], ""):
            last_final[row["code"]] = updated
        if row.get("revenue") is not None and row.get("op") is not None:
            final_keys.add((row["code"], row["fiscal_year"], row["fiscal_quarter"]))

    entrants = [row["code"] for row in active if row["code"] not in known]
    entrants = entrants[:UNREFLECTED_NEW_ENTRANT_LIMIT]
    laggards = _laggards(active, final_keys, last_final, now - timedelta(days=days))

    grace = timedelta(hours=UNPERIODED_REPORT_RETRY_HOURS)
    by_code: set[str] = set()
    for row in select_all(
        "earnings_disclosures",
        "code,doc_type,report_nm,fiscal_year,fiscal_quarter,disclosed_at,detected_at",
    ):
        code = row.get("code")
        if (row.get("doc_type") != "periodic" or code not in active_codes or code not in known
                or _attachment_only(row.get("report_nm"))
                or str(row.get("disclosed_at") or "")[:10] < cutoff):
            continue
        seen = _as_utc(row.get("detected_at")) or _as_utc(row.get("disclosed_at"))
        if seen is None:
            continue
        perioded = row.get("fiscal_year") is not None and row.get("fiscal_quarter") is not None
        if perioded and ((code, row["fiscal_year"], row["fiscal_quarter"]) in final_keys
                         or now < seen + grace):
            continue  # 분기 키 경로가 처리했거나 아직 처리 중이다
        refreshed = _as_utc(last_final.get(code))
        if refreshed is None or refreshed < seen + grace:
            by_code.add(code)
    return entrants, sorted(by_code | set(laggards))


def _expected_quarter(latest_quarters: list[tuple[int, int]]) -> tuple[int, int] | None:
    """활성 종목의 `UNREFLECTED_LAGGARD_MIN_SHARE` 이상이 확정치로 도달한 가장 최근 분기."""
    reached = [q for q in set(latest_quarters)
               if sum(1 for m in latest_quarters if m >= q)
               >= len(latest_quarters) * UNREFLECTED_LAGGARD_MIN_SHARE]
    return max(reached) if reached else None


def basis_switch_rows(
    old_rows: list[dict], new_rows: list[dict], expected: tuple[int, int],
) -> list[dict] | None:
    """회사가 저장 기준(연결/별도)의 재무제표를 더 내지 않을 때 **이력 전체**를 다른 기준으로 바꾼다.

    T311: 종속회사가 없어져 연결을 그만 내면(디바이스·경동도시가스 2026.3Q 실측) 기준 고정(T2)
    때문에 그 종목의 새 분기가 영영 들어오지 않는다. 한 분기만 다른 기준으로 채우면 T2 위반이므로
    전부 바꾸거나 그대로 둔다. SC: 바꾸는 조건은 셋 다 —
    ① 지금 기준에는 나와 있어야 할 분기(`expected`)의 확정 행이 없다
    ② 새 기준에는 그 분기와 **전년 동분기**의 매출·영업이익이 모두 있다(YoY가 선다)
    ③ 새 기준 행이 한 가지 기준으로만 이뤄져 있다
    조건이 안 되면 None — 추측해서 섞지 않는다.
    """
    def measured(rows: list[dict]) -> set[tuple[int, int]]:
        return {(r["fiscal_year"], r["fiscal_quarter"]) for r in rows
                if r.get("is_estimate") is False and r.get("revenue") is not None and r.get("op") is not None}

    if expected in measured(old_rows):
        return None
    bases = {r["fs_div"] for r in new_rows}
    if len(bases) != 1 or bases & {r["fs_div"] for r in old_rows}:
        return None
    have = measured(new_rows)
    year, quarter = expected
    return new_rows if {expected, (year - 1, quarter)} <= have else None


def _switch_abandoned_basis(codes: list[str], years: list[int]) -> list[str]:
    """보충 후에도 뒤처진 종목 중 `basis_switch_rows` 조건을 채운 종목의 기준을 바꾼다."""
    active = {
        row["code"]: row["corp_code"] for row in select_all("krx_universe", "code,corp_code,is_excluded")
        if row.get("corp_code") and not row.get("is_excluded")
    }
    existing: dict[str, list[dict]] = defaultdict(list)
    latest: dict[str, tuple[int, int]] = {}
    for row in select_all(
        "quarterly_fundamentals",
        "code,fiscal_year,fiscal_quarter,fs_div,is_estimate,revenue,op",
    ):
        if row["code"] not in active:
            continue
        existing[row["code"]].append(row)
        if row.get("is_estimate") is False and row.get("revenue") is not None and row.get("op") is not None:
            key = (row["fiscal_year"], row["fiscal_quarter"])
            if key > latest.get(row["code"], (0, 0)):
                latest[row["code"]] = key
    expected = _expected_quarter(list(latest.values()))
    if expected is None:
        return []

    switched: list[str] = []
    db = get_client()
    for code in codes:
        old_rows = existing.get(code) or []
        bases = {r["fs_div"] for r in old_rows}
        if code not in active or len(bases) != 1 or latest.get(code, (0, 0)) >= expected:
            continue
        old = bases.pop()
        new = "OFS" if old == "CFS" else "CFS"
        corp = active[code]
        stats = FetchStats(fs_div_fixed={corp: new})
        new_rows: list[dict] = []
        for year in sorted(years, reverse=True):
            company = collect_year([corp], year, stats=stats, fs_div_by_corp={corp: new}).get(corp)
            if company is not None:
                new_rows.extend(_rows_for_db(company, code, year))
        accepted = basis_switch_rows(old_rows, new_rows, expected)
        if accepted is None:
            continue
        db.table("quarterly_fundamentals").upsert(
            accepted, on_conflict="code,fiscal_year,fiscal_quarter,fs_div",
        ).execute()
        removed = db.table("quarterly_fundamentals").delete().eq("code", code).eq("fs_div", old).execute()
        print(f"  ★ 기준 전환 {code}: {old} → {new} · {len(accepted)}행 저장 · "
              f"{old} {len(removed.data or [])}행 삭제 (T311)")
        switched.append(code)
    return switched


def _record_missing_disclosures(codes: list[str], today: date) -> int:
    """보충한 종목의 정기보고서 공시 행을 되찾는다 — 발췌·즉시 알림이 이 행을 읽는다.

    SC: 이미 있는 행은 건드리지 않는다. `detected_at`은 새 행에만 찍혀 '이제야 알게 된
    보고서'를 가려낸다(즉시 알림이 이 시각을 본다).
    """
    from src.collectors.dart_disclosure import company_periodic_reports, period_of

    corp = {row["code"]: row["corp_code"] for row in select_all("krx_universe", "code,corp_code")
            if row["code"] in set(codes) and row.get("corp_code")}
    known = {row["rcept_no"] for row in select_all("earnings_disclosures", "rcept_no,code")
             if row["code"] in corp}
    begin = (today - timedelta(days=UNREFLECTED_DISCLOSURE_LOOKBACK_DAYS)).strftime("%Y%m%d")
    payload = []
    for code, corp_code in corp.items():
        sleep(REQUEST_INTERVAL_SEC)
        for found in company_periodic_reports(corp_code, code, begin, today.strftime("%Y%m%d")):
            if found.rcept_no in known:
                continue
            year, quarter = period_of(found.report_nm)
            day = found.disclosed_at
            payload.append({
                "rcept_no": found.rcept_no, "code": code, "corp_code": corp_code,
                "report_nm": found.report_nm, "doc_type": found.doc_type,
                "disclosed_at": f"{day[:4]}-{day[4:6]}-{day[6:]}",
                "fiscal_year": year, "fiscal_quarter": quarter,
            })
    if payload:
        get_client().table("earnings_disclosures").upsert(
            payload, on_conflict="rcept_no", ignore_duplicates=True,
        ).execute()
    return len(payload)


def _laggards(active: list[dict], final_keys: set[tuple[str, int, int]],
              last_final: dict[str, str], stale_before: datetime) -> list[str]:
    """대다수가 도달한 최신 확정 분기보다 뒤처졌고 최근 갱신도 없는 종목(시총 순, 상한 적용)."""
    latest: dict[str, tuple[int, int]] = {}
    for code, year, quarter in final_keys:
        if (year, quarter) > latest.get(code, (0, 0)):
            latest[code] = (year, quarter)
    measured = [latest[row["code"]] for row in active if row["code"] in latest]
    if not measured:
        return []
    # SC: 시즌 초입에는 어느 분기도 기준 비율에 못 미친다 — 그때는 분기 키 경로의 일이다.
    expected = _expected_quarter(measured)
    if expected is None:
        return []
    out = []
    for row in active:
        code = row["code"]
        if code not in latest or latest[code] >= expected:
            continue
        refreshed = _as_utc(last_final.get(code))
        if refreshed is None or refreshed < stale_before:
            out.append(code)
    return out[:UNREFLECTED_NEW_ENTRANT_LIMIT]


def _as_utc(value) -> datetime | None:
    """DB 시각 문자열 → aware datetime. 날짜만 있으면 그날 0시(UTC)로 본다."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def codes_from_recent_periodic(days: int) -> list[str]:
    return sorted({row["code"] for row in recent_periodic_targets(days)})


def save_all(
    limit: int | None, years: list[int], codes: list[str] | None = None,
    *, periodic_targets: list[dict] | None = None,
) -> int:
    universe = select_all(
        "krx_universe",
        "code,name,corp_code,is_excluded",
        order="market_cap_krw",
        desc=True,
    )
    targets = [r for r in universe if r["corp_code"] and not r["is_excluded"]]
    if codes:
        wanted = set(codes)
        targets = [r for r in targets if r["code"] in wanted]
        print(f"★ 종목 지정 모드 — 요청 {len(wanted)}종목 중 유니버스에 있는 {len(targets)}종목")
    if limit:
        targets = targets[:limit]
    by_corp = {r["corp_code"]: r["code"] for r in targets}
    corp_codes = list(by_corp)
    target_codes = set(by_corp.values())
    existing = [
        r for r in select_all(
            "quarterly_fundamentals",
            "code,fiscal_year,fiscal_quarter,fs_div,revenue,op,np,is_estimate",
        )
        if r["code"] in target_codes
    ]
    preliminary = {
        (r["code"], r["fiscal_year"], r["fiscal_quarter"], r["fs_div"]): r
        for r in existing if r["is_estimate"] is True
    }
    pinned = {}
    if periodic_targets is not None:
        for row in sorted(existing, key=lambda r: (r["is_estimate"] is False, r["fiscal_year"], r["fiscal_quarter"])):
            pinned[row["code"]] = row["fs_div"]

    print(f"대상 {len(corp_codes)}종목 × {len(years)}개 연도 "
          f"× 4보고서 = 예상 "
          f"{-(-len(corp_codes) // DART_MULTI_ACNT_MAX_CORP_CODES) * 4 * len(years)}콜")

    stats = FetchStats(fs_div_fixed={corp: pinned[code] for corp, code in by_corp.items() if code in pinned})
    db = get_client()
    written = 0
    # ★ 최신 연도부터 돌아 fs_div를 먼저 확정하고, 과거 연도에 그 기준을 강제한다 (T2).
    #   연도별로 독립 선택하면 같은 종목에 CFS/OFS가 섞여 저장된다(실측 39종목).
    for year in sorted(years, reverse=True):
        results = collect_year(
            corp_codes, year, stats=stats, fs_div_by_corp=dict(stats.fs_div_fixed)
        )
        payload: list[dict] = []
        for corp_code, company in results.items():
            code = by_corp.get(corp_code)
            if code:
                payload.extend(_rows_for_db(company, code, year, preliminary))
        if periodic_targets:
            recovered = _recover_periodic_income(
                payload, year, periodic_targets, by_corp, stats, preliminary,
            )
            if recovered:
                print(f"  공식 단일회사 손익계산서 3개월 금액 {recovered}행 복구")
        by_fields = defaultdict(list)
        for row in payload:
            by_fields[frozenset(row)].append(row)
        for rows in by_fields.values():
            for i in range(0, len(rows), 500):
                db.table("quarterly_fundamentals").upsert(
                    rows[i : i + 500],
                    on_conflict="code,fiscal_year,fiscal_quarter,fs_div",
                    default_to_null=False,
                ).execute()
        written += len(payload)
        print(f"  {year}: {len(results)}사 → {len(payload)}행 저장")

    print(f"\n✓ quarterly_fundamentals upsert {written}행 "
          f"(DART {stats.calls}콜 · status {dict(stats.status_counts)})")
    print(f"  fs_div 고정: CFS {sum(1 for v in stats.fs_div_fixed.values() if v == 'CFS')} / "
          f"OFS {sum(1 for v in stats.fs_div_fixed.values() if v == 'OFS')}")
    print(f"  수집 성공 회사: {len(stats.fs_div_fixed)} / 대상 {len(corp_codes)}")
    if stats.fs_div_unavailable:
        print(f"  fs_div 불일치로 건너뛴 (회사,연도): {sum(stats.fs_div_unavailable.values())}건 "
              f"— 기준을 바꾸느니 결측으로 둔다 (T2)")

    # 이전 실행이 남긴 다른 기준의 행을 정리한다(같은 종목에 두 기준이 남으면 T2 위반).
    stale = 0
    for corp_code, fs_div in (stats.fs_div_fixed.items() if periodic_targets is None else ()):
        code = by_corp.get(corp_code)
        if code:
            removed = (
                db.table("quarterly_fundamentals")
                .delete()
                .eq("code", code)
                .neq("fs_div", fs_div)
                .execute()
            )
            stale += len(removed.data or [])
    print(f"  기준 불일치 행 정리: {stale}행 삭제")

    if stats.failed_batches:
        # ★ 실패한 배치의 종목은 "실적이 없는 종목"이 아니라 "못 받은 종목"이다.
        #   구분하지 않으면 게이트 판정이 조용히 틀린다.
        print(f"\n✗ 응답 파싱 실패 배치 {len(stats.failed_batches)}건 — 해당 종목은 누락됐다:")
        for year, quarter, size in stats.failed_batches:
            print(f"    {year}년 {quarter}Q · {size}종목")
        print("  재실행하면 upsert라 안전하게 메워진다.")
        return 1
    return 0


def _recover_periodic_income(payload, year, targets, by_corp, stats, preliminary) -> int:
    """Fill an interim gap with receipt- and basis-matched OpenDART figures."""
    by_code = {code: corp for corp, code in by_corp.items()}
    indexed = {(row["code"], row["fiscal_quarter"]): row for row in payload}
    recovered = 0
    for target in targets:
        code, quarter = target["code"], target["fiscal_quarter"]
        corp = by_code.get(code)
        if corp is None or target["fiscal_year"] != year or quarter not in (1, 3):
            continue
        current = indexed.get((code, quarter))
        if current and current["revenue"] is not None and current["op"] is not None:
            continue
        pinned = stats.fs_div_fixed.get(corp)
        for scope in (pinned,) if pinned else ("CFS", "OFS"):
            sleep(REQUEST_INTERVAL_SEC)
            rows = fetch_single_all(corp, year, quarter, scope, stats=stats)
            figures = verified_standalone_income(rows, target["rcept_no"], quarter, scope)
            if not figures:
                # Existence of a consolidated statement bars a separate-basis substitute.
                if rows:
                    break
                continue
            row = current if current is not None else {
                "code": code, "fiscal_year": year, "fiscal_quarter": quarter,
                "fs_div": scope, "source": "dart_periodic", "is_estimate": False,
                "revenue": None, "op": None, "np": None,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            row.update({field: value for field, value in figures.items() if row[field] is None})
            delta = preliminary_delta(preliminary.get((code, year, quarter, scope)), row)
            if delta:
                row["delta_from_preliminary"] = delta
            if current is None:
                payload.append(row)
            stats.fs_div_fixed[corp] = scope
            recovered += 1
            break
    return recovered


def refresh_unreflected(days: int, years: list[int], *, save: bool) -> int:
    entrants, unperioded = unreflected_code_targets(days)
    print(f"신규 편입(재무 이력 없음) {len(entrants)}종목 {entrants} · "
          f"최근 {days}일 종목 단위 재수집 대상 정기보고서 {len(unperioded)}종목 {unperioded}")
    if not save:
        print("(--save 미지정 — 대상만 출력했다)")
        return 0
    result = 0
    # SC: `periodic_targets=[]` — 기존 저장 기준(CFS/OFS)을 고정하고 다른 기준 행을 지우지 않는다(T2).
    if entrants:
        result |= save_all(None, years, entrants, periodic_targets=[])
    if unperioded:
        # 결산월이 달라도 한 보고서는 당해·직전 사업연도 안에 있다. 과거 연도는 건드리지 않는다.
        result |= save_all(None, years[-2:], unperioded, periodic_targets=[])
        from src.finance.detail import run as refresh_detail

        switched = _switch_abandoned_basis(unperioded, years) if result == 0 else []
        if result == 0:
            result = refresh_detail(save=True, codes=set(unperioded), refresh=True)
        if switched:
            print(f"기준 전환 {len(switched)}종목 {switched}")
    if result == 0 and (entrants or unperioded):
        recorded = _record_missing_disclosures(entrants + unperioded, date.today())
        print(f"되찾은 정기보고서 공시 행 {recorded}건")
    return result


def main() -> int:
    enable_utf8_stdout()
    parser = argparse.ArgumentParser(description="P2 분기 재무 백필")
    parser.add_argument("--spot", action="store_true", help="3사 검증표만 출력")
    parser.add_argument("--save", action="store_true", help="DB에 저장")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--codes", default=None,
                        help="쉼표로 구분한 종목코드만 재수집 (예: 039340,298830)")
    parser.add_argument("--fix-missing-revenue", action="store_true",
                        help="매출이 결측인 종목만 재수집 (T39 폴백)")
    parser.add_argument("--recent-periodic-days", type=int,
                        help="최근 N일 정기보고서 제출 종목만 확정 재무로 갱신")
    parser.add_argument("--unreflected-days", type=int,
                        help="신규 편입 종목과 최근 N일 분기 키로 못 채운 정기보고서 제출사를 보충 (T310)")
    args = parser.parse_args()

    this_year = date.today().year
    years = list(range(DATA_START_YEAR, this_year + 1))

    codes = None
    periodic_targets = None
    if args.unreflected_days:
        return refresh_unreflected(args.unreflected_days, years, save=args.save)
    if args.recent_periodic_days:
        periodic_targets = recent_periodic_targets(args.recent_periodic_days)
        codes = sorted({row["code"] for row in periodic_targets})
        years = sorted({row["fiscal_year"] for row in periodic_targets}, reverse=True)
        print(
            f"최근 {args.recent_periodic_days}일 미반영 정기보고서 "
            f"{len(periodic_targets)}건 · {len(codes)}종목 · 연도 {years}"
        )
        if not periodic_targets:
            return 0
    elif args.fix_missing_revenue:
        codes = codes_missing_revenue()
        print(f"매출 결측 종목 {len(codes)}개: {', '.join(codes[:12])}"
              f"{' …' if len(codes) > 12 else ''}")
    elif args.codes:
        codes = [c.strip() for c in args.codes.split(",") if c.strip()]

    if args.spot or not args.save:
        return spot_check(years)
    result = save_all(args.limit, years, codes, periodic_targets=periodic_targets)
    if result == 0 and args.recent_periodic_days and codes:
        # 같은 분기 정정은 손익뿐 아니라 CF·BS 근거도 바꿀 수 있다.
        from src.finance.detail import run as refresh_detail

        result = refresh_detail(save=True, codes=set(codes), refresh=True)
    return result


if __name__ == "__main__":
    raise SystemExit(main())

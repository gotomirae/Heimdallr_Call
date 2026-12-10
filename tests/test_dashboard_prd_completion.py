# PRD Ref: §9.1 — 운영 대시보드의 잔여 계약
"""DB에 이미 있는 종목 상세 지표가 화면 배선에서 다시 빠지지 않게 한다."""

from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_partial_daily_indicator_refresh_preserves_verified_values():
    node = shutil.which("node")
    if not node or not (ROOT / "dashboard/node_modules/jiti").exists():
        pytest.skip("Node/jiti runtime unavailable")
    subprocess.run([node, "scripts/indicator-cases.cjs"], cwd=ROOT / "dashboard", check=True)


def test_actual_typescript_quarter_causes_and_flow_nulls():
    node = shutil.which("node")
    if not node or not (ROOT / "dashboard/node_modules/typescript").exists():
        pytest.skip("Node/TypeScript runtime unavailable")
    script = r"""
const fs = require('fs'), ts = require('typescript'), assert = require('assert');
function load(path) {
 const m = {exports: {}};
 const code = ts.transpileModule(fs.readFileSync(path, 'utf8'), {
   compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022}
 }).outputText;
 new Function('exports', 'require', 'module', code)(m.exports, require, m);
 return m.exports;
}
const {quarterInterpretation} = load('lib/metricMeaning.ts');
const cause = '📅 2026.1Q\n📦 매출/GPM: 가격 개선\n🏭 영업이익/OPM: 고정비 흡수\n📈 YoY: 낮은 전년 기저\n🔎 확인: 원문\n📅 2026.2Q\n📦 매출/GPM: 제품 믹스';
assert.deepStrictEqual(quarterInterpretation(cause, 2026, 1), {revenue:'가격 개선', earnings:'고정비 흡수', yoy:'낮은 전년 기저'});
assert.deepStrictEqual(quarterInterpretation(cause, 2025, 4), {revenue:null, earnings:null, yoy:null});
assert.strictEqual(quarterInterpretation(cause, 2026, 2).revenue, '제품 믹스');
const {parseInvestorFlows} = load('lib/naver.ts');
const rows = [{bizdate:'20261002',foreignerPureBuyQuant:'-1,234',organPureBuyQuant:'0'}, {bizdate:'20261001',foreignerPureBuyQuant:'',organPureBuyQuant:null}];
assert.deepStrictEqual(parseInvestorFlows(rows), [{trade_date:'2026-10-02',foreign:-1234,institution:0},{trade_date:'2026-10-01',foreign:null,institution:null}]);
assert.deepStrictEqual(parseInvestorFlows({dealTrendInfos:rows}), parseInvestorFlows(rows));
console.log('quarter matching 3 / flow shape-null-zero 2 verified');
"""
    result = subprocess.run([node, "-e", script], cwd=ROOT / "dashboard",
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
QUERIES = (ROOT / "dashboard/lib/queries.ts").read_text(encoding="utf-8")
SUPABASE = (ROOT / "dashboard/lib/supabase.ts").read_text(encoding="utf-8")
TYPES = (ROOT / "dashboard/lib/types.ts").read_text(encoding="utf-8")
STOCK = (ROOT / "dashboard/app/stock/[code]/page.tsx").read_text(encoding="utf-8")
HOME = (ROOT / "dashboard/app/page.tsx").read_text(encoding="utf-8")
DISCOVERY = (ROOT / "dashboard/components/DiscoveryTable.tsx").read_text(encoding="utf-8")
DISCOVERY_ROW = (ROOT / "dashboard/lib/discoveryRow.ts").read_text(encoding="utf-8")
COST_ROUTE = (ROOT / "dashboard/app/api/cost/route.ts").read_text(encoding="utf-8")
QUARTER_CHART = (ROOT / "dashboard/components/QuarterlyChart.tsx").read_text(encoding="utf-8")
DAILY_CHART = (ROOT / "dashboard/components/DailyPriceChart.tsx").read_text(encoding="utf-8")
NAVER = (ROOT / "dashboard/lib/naver.ts").read_text(encoding="utf-8")
MEANING = (ROOT / "dashboard/lib/metricMeaning.ts").read_text(encoding="utf-8")
PRI_BREAKDOWN = (ROOT / "dashboard/components/ScoreBreakdown.tsx").read_text(encoding="utf-8")
OUTCOME = (ROOT / "dashboard/app/outcome/page.tsx").read_text(encoding="utf-8")
SECTOR_EARNINGS = (ROOT / "dashboard/lib/sectorEarnings.ts").read_text(encoding="utf-8")
ANALYSIS_VIEW = (ROOT / "dashboard/lib/analysis.ts").read_text(encoding="utf-8")
ANALYSIS_SECTION = (ROOT / "dashboard/components/AnalysisSection.tsx").read_text(encoding="utf-8")


def test_query_contract_includes_existing_prd_columns():
    for column in (
        "score_final",
        "score_delta",
        "pctile_in_quarter",
        "ret_3m",
        "ret_6m",
        "ret_12m",
        "rel_ret_6m",
        "rel_ret_12m",
    ):
        assert f'"{column}"' in QUERIES
        assert column in TYPES


def test_stock_detail_renders_prd_evidence_without_inventing_values():
    for label in (
        "분기 내 백분위",
        "FCF",
        "과거 3개년 평균 PER 대비",
        "PEG (자체 계산)",
        "섹터 비교",
        "분기별 특징 · 계절성 · 분기 체력",
        "네이버 증권",
        "일간 종가",
        "올해 → 내년 ROE",
        "최신 분기 매출",
        "F.PER",
    ):
        assert label in STOCK

    assert 'title="공시 발췌"' not in STOCK
    assert "PBR" not in STOCK
    assert "종목별 결과 추적" not in STOCK
    assert "제품 유사도" not in STOCK
    assert "매출 YoY" in STOCK and "영업이익 YoY" in STOCK
    # ChartPoint는 이미 억원이다. eok()로 다시 나누면 223억원이 0억으로 보인다.
    assert "eok(row.revenue)" not in STOCK
    assert "num(row.revenue, 1)" in STOCK


def test_watchlist_replaces_duplicate_all_stocks_route():
    route = ROOT / "dashboard/app/watchlist/page.tsx"
    assert route.exists()
    source = route.read_text(encoding="utf-8")
    assert "watchlistOnly" in source
    assert not (ROOT / "dashboard/app/screener/page.tsx").exists()
    assert "localStorage" in DISCOVERY
    assert "^[0-9A-Z]{6}$" in DISCOVERY, "T6 영숫자 종목코드도 관심 종목에 남아야 한다"


def test_dashboard_transient_reads_retry_without_hiding_permanent_errors():
    for code in ("PGRST000", "PGRST001", "PGRST002", "PGRST003", "53300", "57014"):
        assert code in SUPABASE
    assert "readWithTransientRetry" in SUPABASE
    assert "TRANSIENT_HTTP_STATUSES" in SUPABASE
    assert "if (error.code !== UNDEFINED_COLUMN) throw error" in SUPABASE
    assert "withReadFallback" in HOME
    assert "0이 아니라 미수집" in HOME


def test_stock_detail_isolates_optional_reads_and_does_not_refetch_live_peer_data():
    assert "getUniverseForCode(code)" in STOCK
    assert "withDetailFallback" in STOCK
    assert "일부 보조 자료가 잠시 연결되지 않아 결측으로 표시했습니다" in STOCK
    assert "peerAnnual?.per ?? null" in STOCK
    assert "peerAnnual?.per ?? peerPrice?.per_current_ttm" not in STOCK
    assert STOCK.count("getNaverLiveSnapshot(") == 1
    assert "getFundamentals(peerScreen.code)" not in STOCK


def test_discovery_table_renders_rows_progressively_without_dropping_full_data():
    assert "constants.discovery_initial_rows" in DISCOVERY
    assert "constants.discovery_row_step" in DISCOVERY
    assert "filtered.slice(0, visibleLimit)" in DISCOVERY
    assert "setVisibleLimit((current) => current + ROW_STEP)" in DISCOVERY


def test_discovery_rows_use_compact_wire_contract_and_restore_all_outcomes():
    assert "wireRows={rows.map(packDiscoveryRow)}" in HOME
    assert "wireRows.map(unpackDiscoveryRow)" in DISCOVERY
    assert "export type DiscoveryRowWire = [" in DISCOVERY_ROW
    for day in (-5, 0, 5, 20, 40, 60):
        assert f"row.excess[{day}] ?? null" in DISCOVERY_ROW
    for field in ("code", "sectorProcess", "failReasons", "forwardRoe", "ret5d", "excess"):
        assert f"{field}:" in DISCOVERY_ROW


def test_cost_history_pages_and_exposes_forecast_basis():
    assert ".range(" in COST_ROUTE
    assert "months:" in COST_ROUTE
    assert "nextMonthForecastUsd" in COST_ROUTE
    assert "forecastBasis" in COST_ROUTE


def test_sector_comparison_reads_the_exact_evaluated_quarter_with_paging():
    assert "getScreensForQuarter" in QUERIES
    assert "selectAll<ScreenRow>" in QUERIES
    assert "productSimilarity" not in STOCK
    assert "peerFund?.revenue_yoy" in STOCK
    assert "peerFund?.op_yoy" in STOCK
    assert "trailing4qPer" not in STOCK, "PER은 자체 계산하지 않고 네이버 값을 써야 한다"


def test_quarter_chart_uses_opm_and_daily_price_matches_its_period():
    for label in ("매출", "매출액 YoY", "영업이익", "영업이익 YoY", "OPM", "수주잔고", "신규수주"):
        assert label in QUARTER_CHART
    assert 'dataKey="close"' not in QUARTER_CHART
    assert "fromDate={dailyFromDate}" in STOCK
    assert ">MACD<" in DAILY_CHART and ">RSI<" in DAILY_CHART
    assert DAILY_CHART.count('syncId="daily-technical"') == 4
    assert 'id="investor-flow"' in DAILY_CHART
    assert 'reverseDirection={{ x: true, y: false }}' in DAILY_CHART
    assert "normalizeDailyRows" in DAILY_CHART
    assert "macdPoints" in DAILY_CHART
    assert "실적 발표" in DAILY_CHART and "ReferenceLine" in DAILY_CHART
    assert "api.finance.naver.com/siseJson.naver" in NAVER
    assert "appendNextQuarterConsensus" in STOCK


def test_stock_detail_uses_live_naver_quote_and_exact_valuation_source():
    for endpoint in ("/integration", "/finance/annual"):
        assert endpoint in NAVER
    for field in ("per4q", "fwdPer", "roe"):
        assert field in NAVER and field in STOCK
    assert "completedCloseAtKst16" in NAVER and "completedCloseAtKst16" in STOCK
    assert "네이버 올해 PER(예상)" in STOCK
    assert "네이버 내년 F.PER" in STOCK


def test_growth_dashboard_title_and_quarter_chart_display_contract():
    assert "발굴 목록" in HOME
    assert "실적 가속 종목" not in HOME
    assert "매출액 YoY" in QUARTER_CHART and "영업이익 YoY" in QUARTER_CHART
    assert "수주잔고 / 신규 수주" in QUARTER_CHART
    assert QUARTER_CHART.count("<LabelList") == 16
    assert "공시 신규계약(하한·보고서일까지)" in QUARTER_CHART
    assert "공시 신규계약(하한·보고서 이후)" in QUARTER_CHART
    assert "attachContractDisclosures" in STOCK
    assert "영업이익 / OPM" in QUARTER_CHART
    assert (
        QUARTER_CHART.index("<RevenuePanel")
        < QUARTER_CHART.index("<EarningsPanel")
        < QUARTER_CHART.index('<GrowthLinePanel points={points}')
    )
    assert 'dataKey="revenueYoyActual"' in QUARTER_CHART
    assert 'dataKey="opYoyForecast"' in QUARTER_CHART
    assert '<GrowthLinePanel points={points}' in QUARTER_CHART
    assert 'name="매출액 YoY 확정·잠정"' in QUARTER_CHART
    assert 'name="영업이익 YoY 전망"' in QUARTER_CHART
    assert 'strokeDasharray="5 4"' in QUARTER_CHART
    assert QUARTER_CHART.count("<YAxis") == 8, "매출·GPM, 영업이익·OPM, 수주금액·수주잔고 QoQ는 금액/비율 축을 분리하고 YoY 두 선은 한 축을 공유해야 한다"
    assert "원값" in QUARTER_CHART and "connectNulls={false}" in QUARTER_CHART
    assert 'dataKey="orderBacklog"' in QUARTER_CHART
    assert 'dataKey="newOrders"' in QUARTER_CHART
    assert 'name="신규수주(분기 단독)"' in QUARTER_CHART
    assert "공시 신규계약(하한·보고서 이후)" in QUARTER_CHART
    assert 'dataKey="orderBacklogQoq"' in QUARTER_CHART
    assert 'name="수주잔고 QoQ"' in QUARTER_CHART
    assert "withOrderBacklogQoq" in QUARTER_CHART
    assert "잔고 QoQ" in MEANING
    assert "분기별 값 라벨 · 매출액 YoY와 영업이익 YoY를 같은 좌표에서 비교" in STOCK
    assert "각 항목은 독립 축" not in STOCK
    assert "가장 최근 공시" in STOCK
    assert "{disclosures.map" not in STOCK


def test_ten_quarters_and_every_chart_metric_has_deterministic_meaning():
    chart = (ROOT / "dashboard/lib/chart.ts").read_text(encoding="utf-8")
    assert "CHART_QUARTERS = 10" in chart
    assert "return [...points, row];" in chart, "다음 분기 예상점 때문에 10개 실제 분기의 첫 수주 막대를 버리면 안 된다"
    assert ".slice(0, CHART_QUARTERS)" in STOCK
    for label in (
        "매출액", "영업이익", "OPM", "매출액 YoY", "영업이익 YoY",
        "수주잔고 · 신규수주", "네이버 일간 종가", "MACD", "RSI",
    ):
        assert label in MEANING
    assert "fundamentalMetricMeanings" in QUARTER_CHART
    assert "priceMeaning" in DAILY_CHART and "macdMeaning" in DAILY_CHART and "rsiMeaning" in DAILY_CHART


def test_stock_shows_disclosed_facts_and_only_saved_commentary():
    assert 'title="사업 및 실적 원자료"' in STOCK
    assert '공시 원문 확인' in STOCK
    assert 'title="저장된 기업 해설"' in STOCK
    assert '!analysis.isEmpty && <Card' in STOCK
    assert '3단계 · LLM 추가 분석' not in STOCK


def test_pri_five_inputs_and_requested_history_are_visible():
    for field in (
        "high_52w_drawdown_pct", "announcement_return_pct", "per_vs_9q_avg_pct",
        "foreign_net_ratio_5d", "rsi_14",
    ):
        assert field in QUERIES and field in TYPES
    for label in ("매출 YoY", "매출 QoQ", "영업이익 YoY", "영업이익 QoQ", "OPM", "FCF", "구분"):
        assert label in STOCK
    for removed in ("매출총이익", "지배순익", "TTM 영업익", "매출채권", "주식수"):
        assert removed not in STOCK


def test_pri_v4_exposes_five_price_reflection_factors_and_underlying_evidence():
    for label in (
        "실적 발표~현재 주가 반응", "이익 전망 반영", "PEG(주가 수익 성장 비율)",
        "밸류에이션", "가격 모멘텀·과열",
    ):
        assert label in PRI_BREAKDOWN
    for key in (
        "earnings_reaction", "expectation_gap", "earnings_vs_multiple",
        "valuation_burden", "momentum_overheat",
    ):
        assert f'key: "{key}"' in TYPES


def test_discovery_table_has_chained_sorting_and_grouped_headers():
    filters = (ROOT / "dashboard/lib/discoveryFilters.ts").read_text(encoding="utf-8")
    page = (ROOT / "dashboard/app/page.tsx").read_text(encoding="utf-8")

    assert 'marketCap: "시총"' in DISCOVERY
    assert 'label="주가 반영도"' in DISCOVERY
    assert "분기실적 발표" in DISCOVERY
    assert "종목 정보" in DISCOVERY and "실적 · 가격" in DISCOVERY
    assert "sorts: SortRule[]" in filters
    assert "sorts.map" in DISCOVERY
    assert "priority: index + 1" in DISCOVERY
    assert "기본" in DISCOVERY and "내림" in DISCOVERY and "오름" in DISCOVERY
    for category in ("성장 가속", "매출 YoY 둔화 + 영익 YoY 가속", "턴어라운드", "기타", "전 종목"):
        assert category in DISCOVERY
    assert 'gate: "opportunity"' in filters
    assert 'r.category !== gate' in DISCOVERY
    assert "turnaround: s.turnaround" in page
    for field in ("revenueQoq", "opQoq", "per4q", "forwardPer", "roe", "forwardRoe"):
        assert field in page and field in DISCOVERY
    assert '"revenue_qoq"' in QUERIES and '"op_qoq"' in QUERIES
    assert "ETF 테마 {r.sectorTheme}" not in DISCOVERY
    for label in (
        'label="매출 QoQ"', 'label="영업이익 YoY"', 'label="영업이익 QoQ"',
        'label="올해 PER(예상)"', 'label="내년 F.PER"', 'label="올해 ROE(예상)"', 'label="내년 F.ROE"',
    ):
        assert label in DISCOVERY
    assert "r.turnaround &&" not in DISCOVERY, "등급 칸에는 턴어라운드 문구를 중복 표시하지 않는다"


def test_discovery_defaults_to_current_investment_value_and_freezes_identity_columns():
    page = (ROOT / "dashboard/app/page.tsx").read_text(encoding="utf-8")
    assert 'label="투자 매력도"' in DISCOVERY
    assert "기업 매력도" not in DISCOVERY
    assert "원본" not in DISCOVERY
    assert 'const state = !active ? "기본"' in DISCOVERY
    macro = (ROOT / "dashboard/lib/macroContext.ts").read_text(encoding="utf-8")
    snapshot = (ROOT / "dashboard/lib/macro-daily.json").read_text(encoding="utf-8")
    assert "→ 높은 투자 매력도" in snapshot
    assert "등급 → 최신 분기" in snapshot
    assert "sectorRank.get(a.sector)" in DISCOVERY
    assert "((a.pri ?? Infinity) - (b.pri ?? Infinity))" in DISCOVERY
    for offset in ('left-0', 'left-[120px]', 'left-[164px]'):
        assert offset in DISCOVERY
    assert 'sticky left-[268px]' not in DISCOVERY and 'sticky left-[316px]' not in DISCOVERY
    assert "w-[276px]" in DISCOVERY and "w-[120px]" in DISCOVERY and "종목 정보" in DISCOVERY
    assert "sectorProcess: sectorInfo.process" in page
    assert 'process={r.sectorProcess}' in DISCOVERY
    assert 'text-[9px]' in DISCOVERY and "{process}" in DISCOVERY


def test_discovery_uses_verified_us_global_macro_without_blocking_page_render():
    macro = (ROOT / "dashboard/lib/macroContext.ts").read_text(encoding="utf-8")
    snapshot = (ROOT / "dashboard/lib/macro-daily.json").read_text(encoding="utf-8")
    collector = (ROOT / "src/collectors/us_macro_daily.py").read_text(encoding="utf-8")
    filters = (ROOT / "dashboard/lib/discoveryFilters.ts").read_text(encoding="utf-8")
    page = (ROOT / "dashboard/app/page.tsx").read_text(encoding="utf-8")
    for source in ("federalreserve.gov", "bls.gov", "bea.gov", "imf.org"):
        assert source in snapshot or source in collector
    assert "preferredSectors" in macro
    assert "대시보드 렌더는 네트워크 요청을 하지 않는다" in macro
    assert "fetch(" not in macro
    assert "getMacroContext()" in page
    assert "미국·글로벌 매크로" in DISCOVERY
    assert "실적 갱신 자동 계산 흐름" in DISCOVERY
    # ADR53: 요약은 같은 실행의 숫자로 매번 다시 쓴다 — 별도 '해설 기준 시각'이 없다(T314).
    assert "자동 시장 요약" in DISCOVERY and "앞으로 볼 변수" in DISCOVERY
    assert "commentaryCheckedAt" not in DISCOVERY and "자료 갱신 {macroContext.checkedAt}" in DISCOVERY
    assert "공식 발표 핵심 요약" in DISCOVERY and "매크로 적합 섹터 TOP" in DISCOVERY
    # 매크로 순서는 '기본 정렬', 규칙 점수 정렬은 '⭐ 추천 정렬'이다(ADR53). 둘 다 표 위에 있다.
    table = DISCOVERY.index('<table className="w-full min-w-[1820px]')
    assert DISCOVERY.index(">기본 정렬</h2>") < table
    assert DISCOVERY.index("⭐ 추천 정렬") < table
    assert 'text-[#f7c948]' in DISCOVERY and "text-2xl font-black" in DISCOVERY
    assert "macroContext.summary.current" in DISCOVERY
    assert "macroContext.recentIssues" in DISCOVERY
    assert "macroContext.recentIssueWindow" in DISCOVERY
    assert "cyclePrimarySort(sorts, key)" in DISCOVERY
    assert "return [...sorts, { key, dir: \"asc\" }]" in filters
    assert 'if (sorts[index].dir === "desc") return removeSortRule(sorts, key)' in filters
    assert 'const nextState = !active ? "오름차순"' in DISCOVERY
    assert "removeSortRule(sorts, rule.key)" in DISCOVERY


def test_dashboard_refresh_yields_to_interaction_and_stock_links_do_not_prefetch():
    refresh = (ROOT / "dashboard/components/AutoRefresh.tsx").read_text(encoding="utf-8")
    error_page = (ROOT / "dashboard/app/error.tsx").read_text(encoding="utf-8")
    assert "INTERACTION_GRACE_MS" in refresh
    assert "pendingRef.current" in refresh
    assert "pointerdown" in refresh and "keydown" in refresh and "wheel" in refresh
    assert "클릭/입력 중에는 보류" in refresh
    assert "prefetch={false}" in DISCOVERY
    assert (ROOT / "dashboard/app/error.tsx").exists()
    assert "reset();" in error_page
    assert "window.location.reload();" in error_page


def test_macro_sentiment_compares_nasdaq_and_events_open_official_documents():
    macro_chart = (ROOT / "dashboard/components/MacroMarketOverview.tsx").read_text(encoding="utf-8")
    assert "Fear & Greed × 나스닥" in macro_chart
    assert "dailyChangeCorrelation" in macro_chart
    assert 'yAxisId="nasdaq"' in macro_chart and 'yAxisId="sentiment"' in macro_chart
    assert "일간 변화 상관계수" in macro_chart and "인과관계" in macro_chart
    assert '<a href={item.url} target="_blank"' in DISCOVERY
    assert "item.important" in DISCOVERY and "한국어 핵심 설명" in DISCOVERY


def test_sector_filter_and_browser_overrides_are_visible_and_persistent():
    assert '<MultiSelect label="섹터"' in DISCOVERY
    assert "섹터 선택·추가·종목별 수정" not in DISCOVERY
    assert "SECTOR_OVERRIDES_KEY" in DISCOVERY and "window.localStorage.setItem" in DISCOVERY
    assert "<SectorEditor" in DISCOVERY and "CUSTOM_SECTOR_VALUE" in DISCOVERY
    assert "＋ 직접 입력…" in DISCOVERY and "새 섹터 저장" in DISCOVERY
    assert "섹터 선택" in DISCOVERY and "원래 섹터 복원" in DISCOVERY
    assert "canonicalSectorName" in DISCOVERY and "canonicalizeSectorFilters" in DISCOVERY


def test_outcome_uses_next_quarter_naver_consensus_and_narrative_sources_are_visible():
    assert "getAllConsensusForQuarter" in QUERIES and "getAllConsensusForQuarter" in OUTCOME
    for field in (
        "nextRevenueYoy", "nextOpYoy", "nextRevenueQoq", "nextOpQoq",
        "projectedAccelRate", "projectedAccelDelta",
    ):
        assert field in SECTOR_EARNINGS and field in OUTCOME
    assert "nextRisingSectors" in OUTCOME
    assert "narrative_verification" in ANALYSIS_VIEW
    assert "지난 4개 분기 경영진 내러티브 검증" in ANALYSIS_SECTION


def test_stock_analysis_requests_are_retired_and_links_are_exact():
    assert "<AnalysisRequestButton" not in STOCK
    request_route = (ROOT / "dashboard/app/api/analysis-request/route.ts").read_text(encoding="utf-8")
    assert '{status: 410}' in request_route
    assert 'export const POST = GET' in request_route
    assert "stockeasyStockUrl(code)" in STOCK
    assert "naverDisclosureUrl" not in STOCK
    assert "analysisMeta?.invalid === true" in STOCK
    analysis_reader = (ROOT / "dashboard/lib/analysis.ts").read_text(encoding="utf-8")
    assert "meta?.invalid === true ? null : candidate" in analysis_reader

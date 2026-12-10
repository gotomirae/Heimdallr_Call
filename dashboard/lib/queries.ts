// PRD Ref: §9 · traps.md T7(페이징), T40(빈티지), T26(조용한 감점)
import { readWithTransientRetry, selectAll, selectWithOptionalColumns, supabase } from "./supabase";
import { qIndex } from "./format";
import type {
  ConsensusRow,
  DisclosureRow,
  FundamentalRow,
  PriceRow,
  QuarterPriceRow,
  WeeklyPriceRow,
  ScreenRow,
  UniverseRow,
} from "./types";
import type { DisclosureExcerptRow } from "./orderSignals";
import { readOrderReportPeriod } from "./orderSignals";
import type { OrderCompanyAudit } from "./orderCompany";
import constants from "./constants.json";

export async function getOrderCompanyAudits(codes: string[]): Promise<OrderCompanyAudit[]> {
  // JSON 키만으로 12,000개 공시를 필터링하면 말미 페이지가 statement_timeout에 걸린다.
  // 기존 (code, fiscal_year, fiscal_quarter) 색인을 먼저 사용하고 각 구간도 range로 읽는다.
  const chunks: string[][] = [];
  for (let offset = 0; offset < codes.length; offset += constants.order_company.query_codes) {
    chunks.push(codes.slice(offset, offset + constants.order_company.query_codes));
  }
  const newest = new Map<string, OrderCompanyAudit>();
  for (let offset = 0; offset < chunks.length; offset += constants.order_company.query_parallel) {
    const batches = await Promise.all(chunks.slice(offset, offset + constants.order_company.query_parallel).map(chunk =>
      selectAll<{ audit: OrderCompanyAudit }>("disclosure_excerpts", "audit:sections->order_company_audit",
        q => q.in("code", chunk).not("sections->order_company_audit", "is", null).order("code"))));
    for (const rows of batches) for (const { audit } of rows) {
      if (!audit?.code || !audit.generatedAt) continue;
      if (!newest.has(audit.code) || newest.get(audit.code)!.generatedAt < audit.generatedAt) newest.set(audit.code, audit);
    }
  }
  return [...newest.values()];
}

// ★ 배열 — `sector`는 마이그레이션 전까지 없어서 통째 조회가 42703으로 죽는다(T18).
const UNIVERSE_COLUMNS = [
  "code", "name", "board", "industry", "sector", "products",
  "market_cap_krw", "sector_caveat", "is_excluded", "exclude_reason",
];

const SCREEN_COLUMNS = [
  "code", "fiscal_year", "fiscal_quarter", "gate_passed", "gate_detail",
  "base_effect_warning", "turnaround", "score_flash", "score_final", "score_delta",
  "pctile_in_quarter",
  "score_a", "score_b", "score_c", "score_d", "has_consensus",
  "pri", "pri_detail", "grade",
  "computed_at",
  "raw_a1", "raw_a2", "raw_a3", "raw_a4",
  "raw_b1", "raw_b2", "raw_b3", "raw_b4",
  "raw_c1", "raw_c2",
  "raw_d1", "raw_d2", "raw_d3", "raw_d4",
];

const FUND_COLUMNS = [
  "code", "fiscal_year", "fiscal_quarter", "revenue", "gross_profit", "op", "np", "np_ctrl",
  "revenue_yoy", "revenue_qoq", "op_yoy", "op_qoq", "np_yoy", "eps_yoy", "op_status_label",
  "opm", "opm_yoy_delta", "opm_qoq_delta", "gpm", "npm", "eps", "fcf",
  "ttm_revenue", "ttm_op", "ttm_opm", "ttm_cfo", "ttm_revenue_qoq", "ttm_opm_delta",
  "rev_2y_stack", "cfo", "capex", "receivables", "inventory", "equity", "assets", "liabilities",
  "shares_outstanding", "shares_yoy", "is_estimate", "source",
];

// ★ 배열로 둔다 — `ret_5d`는 마이그레이션 전까지 DB에 없어서 통째 조회가 42703으로
//   죽는다. `selectWithOptionalColumns`가 없는 컬럼을 걷어내려면 배열이어야 한다(T18).
const PRICE_COLUMNS = [
  "code", "snap_date", "close", "chg_pct", "high_52w", "low_52w", "pos_52w",
  "high_52w_drawdown_pct",
  "ret_3m", "ret_6m", "ret_12m", "rel_ret_3m", "rel_ret_6m", "rel_ret_12m", "ret_5d",
  "market_cap_krw", "per", "pbr", "per_pctile_3y", "avg_value_20d",
  "announcement_date", "announcement_close", "announcement_return_pct",
  "announcement_excess_return_pct",
  "per_current_ttm", "per_avg_9q", "per_avg_quarters", "per_vs_9q_avg_pct",
  "earnings_revision_pct", "earnings_revision_price_gap_pct",
  "valuation_reflection_pct", "relative_return_pct",
  "fwd_per", "roe_est", "roe_next_est", "roe_next_year",
  "foreign_net_qty_5d", "foreign_volume_5d", "foreign_net_ratio_5d", "rsi_14",
];

const CONSENSUS_COLUMNS = [
  "code", "fiscal_year", "fiscal_quarter", "n_estimates",
  "revenue_est", "op_est", "np_est", "per", "fwd_per",
  "roe_est", "roe_next_est", "roe_next_year", "source", "snapshot_at",
];

// 발굴 목록은 상세 점수 분해·시세 30여 열을 쓰지 않는다. 목록 전환마다 그 열을
// 1,000여 행씩 받으면 같은 결과를 그리는 데 전송량과 JSON 파싱만 늘어난다.
const DISCOVERY_SCREEN_COLUMNS = [
  "code", "fiscal_year", "fiscal_quarter", "gate_passed", "gate_detail",
  "base_effect_warning", "turnaround", "score_flash", "score_final",
  "has_consensus", "pri", "grade",
  "computed_at",
];
// ret_3m·earnings_revision_pct는 추천 정렬(ADR53)의 초기 구간·실적 지속 신호다.
const DISCOVERY_PRICE_COLUMNS = ["code", "snap_date", "market_cap_krw", "ret_5d", "ret_3m", "earnings_revision_pct"];
const DISCOVERY_CONSENSUS_COLUMNS = [
  "code", "fiscal_year", "fiscal_quarter", "per", "fwd_per",
  "roe_est", "roe_next_est", "source", "snapshot_at",
];

/**
 * ★ `screen_results`는 분기 이력이 쌓이는 테이블이다(T40).
 *   종목당 여러 행이 남으므로 **반드시 종목별 최신 1행으로 접어야 한다.**
 *   그냥 집계하면 같은 종목이 여러 번 세어지고, PRI·C축 배선 이전에 저장된
 *   구 로직 값이 현재 값과 섞인다. 실측: 전체 집계 시 게이트 통과 511 vs 등급 344.
 */
export function foldLatest<T extends { code: string; fiscal_year: number; fiscal_quarter: number }>(
  rows: T[]
): Map<string, T> {
  const latest = new Map<string, T>();
  for (const row of rows) {
    const prev = latest.get(row.code);
    if (
      !prev ||
      qIndex(row.fiscal_year, row.fiscal_quarter) >
        qIndex(prev.fiscal_year, prev.fiscal_quarter)
    ) {
      latest.set(row.code, row);
    }
  }
  return latest;
}

export async function getUniverse(): Promise<Map<string, UniverseRow>> {
  const { rows, dropped } = await selectWithOptionalColumns<UniverseRow>(
    "krx_universe",
    UNIVERSE_COLUMNS,
    (q, cols) => q.select(cols).range(0, 4999)
  );
  const all =
    rows.length >= 1000
      ? await selectAll<UniverseRow>(
          "krx_universe",
          UNIVERSE_COLUMNS.filter((c) => !dropped.includes(c)).join(","),
          undefined,
          { order: ["code"] }
        )
      : rows;
  return new Map(all.map((r) => [r.code, r]));
}

/** 상세 진입의 필수 앵커. 전수 유니버스 조회가 흔들려도 종목 자체는 한 행으로 찾는다. */
export async function getUniverseForCode(code: string): Promise<UniverseRow | null> {
  const { rows } = await selectWithOptionalColumns<UniverseRow>(
    "krx_universe",
    UNIVERSE_COLUMNS,
    (q, cols) => q.select(cols).eq("code", code).limit(1)
  );
  return rows[0] ?? null;
}

/**
 * 전 종목의 **최신** 스크리닝 결과. 누락 컬럼은 루프로 걷어낸다(§9.2).
 *
 * ★ `accelerating: true`(기본)이면 **게이트를 통과한 종목만** 돌려준다.
 *   이 대시보드는 "실적이 가속 중인 종목"을 보는 곳이다 —
 *   탈락·판정불가 767종목이 섞이면 매트릭스가 회색 점으로 덮이고
 *   목록에서도 눈이 갈 곳을 잃는다.
 *   전수가 필요한 화면(발굴 목록의 게이트 필터·결과 추적)에서만 false를 준다.
 */
export async function getLatestScreens(
  { accelerating = true }: { accelerating?: boolean } = {}
): Promise<{
  rows: ScreenRow[];
  dropped: string[];
}> {
  const { rows, dropped } = await selectWithOptionalColumns<ScreenRow>(
    "screen_results",
    SCREEN_COLUMNS,
    (q, cols) => q.select(cols).range(0, 4999)
  );
  // range(0,4999)로도 PostgREST는 1,000행씩만 줄 수 있으므로 페이징으로 보강한다.
  const all =
    rows.length >= 1000
      ? await selectAll<ScreenRow>("screen_results", SCREEN_COLUMNS.filter((c) => !dropped.includes(c)).join(","), undefined, { order: ["code", "fiscal_year", "fiscal_quarter"] })
      : rows;
  const latest = Array.from(foldLatest(all).values());
  return {
    rows: accelerating ? latest.filter((r) => r.gate_passed === true) : latest,
    dropped,
  };
}

/**
 * **접지 않은** 전 분기 스크린 행. 결과 추적에서 "그 발표 분기의 판정"을 찾는 데 쓴다.
 *
 * ★ `getLatestScreens`는 종목별 최신 1행으로 접는다(T40) — 그게 목록 화면에는
 *   맞지만, 과거 분기 결과에 판정을 붙일 때는 **그 분기의 행**이 필요하다.
 *   최신 행을 쓰면 2026.2Q 결과에 2026.3Q 판정이 붙는다.
 */
export async function getAllScreens(): Promise<{ rows: ScreenRow[]; dropped: string[] }> {
  const { rows, dropped } = await selectWithOptionalColumns<ScreenRow>(
    "screen_results",
    SCREEN_COLUMNS,
    (q, cols) => q.select(cols).range(0, 4999)
  );
  const all =
    rows.length >= 1000
      ? await selectAll<ScreenRow>(
          "screen_results",
          SCREEN_COLUMNS.filter((c) => !dropped.includes(c)).join(","),
          undefined,
          { order: ["code", "fiscal_year", "fiscal_quarter"] }
        )
      : rows;
  return { rows: all, dropped };
}

/** 발굴 목록 전용 최소 열. 상세 화면 계약은 `getLatestScreens`에 그대로 둔다. */
export async function getLatestDiscoveryScreens(): Promise<{
  rows: ScreenRow[];
  dropped: string[];
  /** 종목별 최신 평가 분기의 **바로 앞 분기** 게이트 결과. 그 분기 행이 없으면 키가 없다. */
  previousGate: Map<string, boolean | null>;
}> {
  const { rows, dropped } = await selectWithOptionalColumns<ScreenRow>(
    "screen_results",
    DISCOVERY_SCREEN_COLUMNS,
    (q, cols) => q.select(cols).range(0, 4999)
  );
  const columns = DISCOVERY_SCREEN_COLUMNS.filter((column) => !dropped.includes(column)).join(",");
  const all = rows.length >= 1000
    ? await selectAll<ScreenRow>("screen_results", columns, undefined, { order: ["code", "fiscal_year", "fiscal_quarter"] })
    : rows;
  const latest = foldLatest(all);
  const byKey = new Map(all.map((row) => [`${row.code}|${qIndex(row.fiscal_year, row.fiscal_quarter)}`, row]));
  const previousGate = new Map<string, boolean | null>();
  for (const row of latest.values()) {
    const prev = byKey.get(`${row.code}|${qIndex(row.fiscal_year, row.fiscal_quarter) - 1}`);
    if (prev) previousGate.set(row.code, prev.gate_passed);
  }
  return { rows: Array.from(latest.values()), dropped, previousGate };
}

/** 추천 정렬(ADR53)용 LLM 분석 신호 — 종목별 최신 분석의 트리거·가속 판정만 읽는다. */
export interface AnalysisSignal {
  code: string;
  fiscal_year: number;
  fiscal_quarter: number;
  created_at: string;
  genuine: boolean | null;
  triggers: { kind: string | null; impact: string | null; expected_date: string | null }[] | null;
}

export async function getDiscoveryAnalysisSignals(): Promise<Map<string, AnalysisSignal>> {
  // payload 전체(종목당 수십 KB)가 아니라 필요한 두 칸만 JSON 경로로 꺼낸다.
  const rows = await selectAll<AnalysisSignal>(
    "analyses",
    "code,fiscal_year,fiscal_quarter,created_at,genuine:payload->acceleration_quality->is_genuine,triggers:payload->triggers->within_3m",
    undefined,
    { order: ["id"] },
  );
  const latest = new Map<string, AnalysisSignal>();
  for (const row of rows) {
    const prev = latest.get(row.code);
    const newer = !prev ||
      qIndex(row.fiscal_year, row.fiscal_quarter) > qIndex(prev.fiscal_year, prev.fiscal_quarter) ||
      (qIndex(row.fiscal_year, row.fiscal_quarter) === qIndex(prev.fiscal_year, prev.fiscal_quarter) &&
        String(row.created_at) > String(prev.created_at));
    if (newer) latest.set(row.code, {
      ...row,
      genuine: typeof row.genuine === "boolean" ? row.genuine : null,
      triggers: Array.isArray(row.triggers) ? row.triggers : null,
    });
  }
  return latest;
}

/** 추천 정렬(ADR53)용 최근 단일판매·공급계약 — 종목별 매출액 대비 비율이 가장 큰 1건. */
export interface RecentContract {
  code: string;
  salesRatioPct: number;
  name: string | null;
  disclosedAt: string | null;
}

export async function getRecentSupplyContracts(sinceDay: string): Promise<Map<string, RecentContract>> {
  const KEY = "sections->단일판매·공급계약";
  const rows = await selectAll<{ code: string; rcept_no: string; ratio: unknown; name: string | null; disclosed: string | null }>(
    "disclosure_excerpts",
    `code,rcept_no,ratio:${KEY}->sales_ratio_pct,name:${KEY}->>contract_name,disclosed:${KEY}->>disclosed_at`,
    // 접수번호는 YYYYMMDD로 시작한다 — 날짜 범위를 색인 칸으로 먼저 좁힌다.
    // ★ 병렬 페이징(exact count)을 쓰지 않는다 — JSON 경로 조건의 count가 한 번 더 훑어
    //   statement timeout(57014)에 걸렸다. 한 달치는 수백 행이라 한 페이지다.
    (q) => q.gte("rcept_no", `${sinceDay.replaceAll("-", "")}000000`).not(KEY, "is", null).order("rcept_no"),
  );
  const best = new Map<string, RecentContract>();
  for (const row of rows) {
    const ratio = typeof row.ratio === "number" ? row.ratio : Number.NaN;
    // 비율을 못 읽은 공시는 크기를 모른다 — 추측해 점수를 주지 않는다.
    if (!Number.isFinite(ratio)) continue;
    const prev = best.get(row.code);
    if (!prev || ratio > prev.salesRatioPct) {
      best.set(row.code, { code: row.code, salesRatioPct: ratio, name: row.name, disclosedAt: row.disclosed });
    }
  }
  return best;
}

/**
 * 섹터 비교용 스크린 결과. 최신 행으로 접지 않고 평가 분기를 정확히 고정한다(T40).
 * 한 분기에 1,000종목을 넘으므로 첫 조회가 잘리면 range() 페이징으로 다시 읽는다(T7).
 */
export async function getScreensForQuarter(
  year: number,
  quarter: number
): Promise<{ rows: ScreenRow[]; dropped: string[] }> {
  const { rows, dropped } = await selectWithOptionalColumns<ScreenRow>(
    "screen_results",
    SCREEN_COLUMNS,
    (q, cols) =>
      q
        .select(cols)
        .eq("fiscal_year", year)
        .eq("fiscal_quarter", quarter)
        .range(0, 4999)
  );
  const all =
    rows.length >= 1000
      ? await selectAll<ScreenRow>(
          "screen_results",
          SCREEN_COLUMNS.filter((column) => !dropped.includes(column)).join(","),
          (q) => q.eq("fiscal_year", year).eq("fiscal_quarter", quarter),
          { order: ["code"] }
        )
      : rows;
  return { rows: all, dropped };
}

export async function getScreenForCode(
  code: string
): Promise<{ row: ScreenRow | null; history: ScreenRow[]; dropped: string[] }> {
  const { rows, dropped } = await selectWithOptionalColumns<ScreenRow>(
    "screen_results",
    SCREEN_COLUMNS,
    (q, cols) => q.select(cols).eq("code", code)
  );
  const sorted = [...rows].sort(
    (a, b) =>
      qIndex(b.fiscal_year, b.fiscal_quarter) - qIndex(a.fiscal_year, a.fiscal_quarter)
  );
  return { row: sorted[0] ?? null, history: sorted, dropped };
}

export async function getFundamentals(code: string): Promise<FundamentalRow[]> {
  return selectAll<FundamentalRow>("quarterly_fundamentals", FUND_COLUMNS.join(","),
    q => q.eq("code", code).order("fiscal_year").order("fiscal_quarter").order("fs_div"));
}

export async function getLatestPrice(code: string): Promise<PriceRow | null> {
  const { rows } = await selectWithOptionalColumns<PriceRow>(
    "price_snapshots",
    PRICE_COLUMNS,
    (q, cols) =>
      q.select(cols).eq("code", code).order("snap_date", { ascending: false }).limit(1)
  );
  return rows[0] ?? null;
}

export async function getAllLatestPrices(): Promise<{
  prices: Map<string, PriceRow>;
  dropped: string[];
}> {
  const { rows, dropped } = await selectWithOptionalColumns<PriceRow>(
    "price_snapshots",
    PRICE_COLUMNS,
    (q, cols) => q.select(cols).range(0, 4999)
  );
  // range(0,4999)로도 PostgREST는 1,000행씩만 줄 수 있다 — 잘리면 페이징으로 보강한다(T7).
  const all =
    rows.length >= 1000
      ? await selectAll<PriceRow>(
          "price_snapshots",
          PRICE_COLUMNS.filter((c) => !dropped.includes(c)).join(","),
          undefined,
          { order: ["code", "snap_date"] }
        )
      : rows;
  const latest = new Map<string, PriceRow>();
  for (const row of all) {
    const prev = latest.get(row.code);
    if (!prev || row.snap_date > prev.snap_date) latest.set(row.code, row);
  }
  return { prices: latest, dropped };
}

/**
 * 분기말 종가 — 가치·가격 비교와 LLM 주가 깤적의 근거.
 *
 * ★ 테이블 자체가 아직 없을 수 있다(마이그레이션 전). 그때는 **빈 맵**을 준다 —
 *   페이지 전체를 500으로 죽이지 않고 주가 라인만 빠지게 한다.
 *   키는 `qIndex`다. 연도 경계를 넘는 비교를 문자열로 하면 조용히 틀린다.
 */
export async function getQuarterPrices(code: string): Promise<Map<number, number>> {
  const out = new Map<number, number>();
  try {
    const { data, error } = await supabase
      .from("quarter_prices")
      .select("code,fiscal_year,fiscal_quarter,close,trade_date")
      .eq("code", code);
    if (error) return out;
    for (const row of (data as unknown as QuarterPriceRow[]) ?? []) {
      if (row.close != null) {
        out.set(qIndex(row.fiscal_year, row.fiscal_quarter), Number(row.close));
      }
    }
  } catch {
    return out;
  }
  return out;
}

/**
 * 그 종목의 DART 공시 — **최신순**. 첫 행이 '공시 원문' 링크가 된다.
 *
 * ★ 접수번호가 없으면 링크를 만들지 않는다. 회사명으로 DART 검색 URL을 조립하면
 *   200이 뜨지만 검색이 실행되지 않아 **빈 화면**이 나온다(T58).
 */
export async function getDisclosures(
  code: string,
  limit = 5
): Promise<DisclosureRow[]> {
  const { data, error } = await supabase
    .from("earnings_disclosures")
    .select("rcept_no,code,report_nm,doc_type,fiscal_year,fiscal_quarter,disclosed_at")
    .eq("code", code)
    .order("disclosed_at", { ascending: false })
    .limit(limit);
  if (error) return [];
  return (data as unknown as DisclosureRow[]) ?? [];
}

/** 발굴 목록 전용 최신 시세 최소 열. */
export async function getAllLatestDiscoveryPrices(codesInput: string[] | Promise<string[]>): Promise<{
  prices: Map<string, PriceRow>;
  dropped: string[];
}> {
  const latest = new Map<string, PriceRow>();
  // ★ 최신 거래일 행은 종목 목록과 무관하다 — 스크린 조회를 기다리지 않고 바로 시작한다(T313).
  //   `order=snap_date.desc&limit=1`은 10만 행 이력에서 0.4~2.7초가 걸려 목록의 임계 경로였다.
  //   최근 창(`dashboard_price_newest_lookback_days`)으로 먼저 좁히고, 창이 비면 전체에서 찾는다.
  const since = new Date(Date.now() - constants.dashboard_price_newest_lookback_days * 86_400_000)
    .toISOString().slice(0, 10);
  const newest = async (bounded: boolean) => selectWithOptionalColumns<PriceRow>(
    "price_snapshots",
    DISCOVERY_PRICE_COLUMNS,
    (q, cols) => {
      const query = q.select(cols);
      return (bounded ? query.gte("snap_date", since) : query).order("snap_date", { ascending: false }).limit(1);
    }
  );
  let probe = await newest(true);
  if (!probe.rows[0]?.snap_date) probe = await newest(false);
  const { rows, dropped } = probe;
  const newestDay = rows[0]?.snap_date;
  const newestRowsPromise = newestDay
    ? selectAll<PriceRow>(
        "price_snapshots",
        DISCOVERY_PRICE_COLUMNS.filter((column) => !dropped.includes(column)).join(","),
        (q) => q.eq("snap_date", newestDay), { order: ["code"] },
      )
    : Promise.resolve([] as PriceRow[]);
  const [codes, newestRows] = await Promise.all([codesInput, newestRowsPromise]);
  if (!newestDay || codes.length === 0) return { prices: latest, dropped };
  const columns = DISCOVERY_PRICE_COLUMNS.filter((column) => !dropped.includes(column)).join(",");
  const requested = new Set(codes);
  for (const row of newestRows) if (requested.has(row.code)) latest.set(row.code, row);

  // 직전 값만 있는 종목은 실제 관측일을 보존한다. 전체 이력은 다시 읽지 않는다.
  const missing = codes.filter((code) => !latest.has(code));
  const batchSize = constants.dashboard_price_fallback_query_codes;
  for (let start = 0; start < missing.length; start += batchSize) {
    const batch = missing.slice(start, start + batchSize);
    const history = await selectAll<PriceRow>(
      "price_snapshots", columns,
      (q) => q.in("code", batch).lt("snap_date", newestDay)
        .order("code").order("snap_date", { ascending: false }),
    );
    for (const row of history) if (!latest.has(row.code)) latest.set(row.code, row);
  }
  return { prices: latest, dropped };
}

export async function getWeeklyPrices(code: string): Promise<WeeklyPriceRow[]> {
  try {
    const { data, error } = await supabase
      .from("weekly_prices")
      .select("code,trade_date,close")
      .eq("code", code)
      .order("trade_date", { ascending: true });
    if (error) return [];
    return ((data as unknown as WeeklyPriceRow[]) ?? []).map((row) => ({
      ...row,
      close: Number(row.close),
    }));
  } catch {
    return [];
  }
}

/** 종목 상세용 정기보고서 발췌 — 평가 분기와 정확히 같은 행만 읽는다(T99). */
const EXCERPT_COLUMNS = "rcept_no,code,fiscal_year,fiscal_quarter,sections,excerpt_chars,full_chars";

export async function getDisclosureExcerpt(code: string, year: number, quarter: number): Promise<DisclosureExcerptRow | null> {
  const { rows } = await selectWithOptionalColumns<DisclosureExcerptRow>(
    "disclosure_excerpts", EXCERPT_COLUMNS.split(","),
    (q, cols) => q.select(cols).eq("code", code).eq("fiscal_year", year).eq("fiscal_quarter", quarter)
      .order("rcept_no", { ascending: false }).limit(1),
  );
  return rows[0] ?? null;
}

/** 최근 정기보고서 수주 표 + 단일판매·공급계약 수시공시. */
export async function getOrderDisclosureExcerpts(code: string): Promise<DisclosureExcerptRow[]> {
    // 조회 실패를 []로 삼키면 실제 저장된 수주를 '수치 없음'으로 표시한다.
    // 공통 재시도를 적용하고 최종 실패는 상세 페이지의 경고 경계로 전달한다.
    const allRows = await selectAll<DisclosureExcerptRow>("disclosure_excerpts", EXCERPT_COLUMNS,
      q => q.eq("code", code).order("rcept_no", { ascending: false }));
    const seen = new Set<string>();
    return allRows.filter((row) => {
      if (row.sections && typeof row.sections === "object" &&
          !Array.isArray(row.sections) && "단일판매·공급계약" in row.sections) return true;
      const end = readOrderReportPeriod(row)?.end ?? null;
      const key = end ?? `${row.fiscal_year}-${row.fiscal_quarter}`;
      if ((end == null && (row.fiscal_year == null || row.fiscal_quarter == null)) || seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

/**
 * 연간 컨센서스(`fiscal_quarter = 0`) — 선행 PER의 재료다.
 * 분기 컨센은 한 분기뿐이라 '향후 4분기'를 만들 수 없다.
 */
export async function getAnnualConsensus(
  code: string,
  fromYear: number
): Promise<ConsensusRow | null> {
  const { rows } = await selectWithOptionalColumns<ConsensusRow>(
    "consensus_snapshots",
    CONSENSUS_COLUMNS,
    (q, cols) => q
      .select(cols)
      .eq("code", code)
      .eq("fiscal_quarter", 0)
      .eq("source", "naver")
      .eq("fiscal_year", Number(new Intl.DateTimeFormat("en", { timeZone: "Asia/Seoul", year: "numeric" }).format(new Date())))
      .order("fiscal_year", { ascending: true })
      .order("snapshot_at", { ascending: false })
      .limit(1)
  );
  return rows[0] ?? null;
}

/** 발굴 목록용 최신 연간 컨센서스. 이력 테이블이므로 전수 페이징 후 종목별 최신을 고른다. */
export async function getAllLatestAnnualConsensus(): Promise<Map<string, ConsensusRow>> {
  const rows = await selectAll<ConsensusRow>(
    "consensus_snapshots",
    CONSENSUS_COLUMNS.join(","),
    (q) => q.eq("fiscal_quarter", 0).eq("source", "naver")
      .eq("fiscal_year", Number(new Intl.DateTimeFormat("en", { timeZone: "Asia/Seoul", year: "numeric" }).format(new Date())))
  );
  const latest = new Map<string, ConsensusRow>();
  for (const row of rows) {
    const previous = latest.get(row.code);
    const newer = !previous ||
      row.fiscal_year > previous.fiscal_year ||
      (row.fiscal_year === previous.fiscal_year && String(row.snapshot_at ?? "") > String(previous.snapshot_at ?? ""));
    if (newer) latest.set(row.code, row);
  }
  return latest;
}

/**
 * 컨센서스 이력에서 **종목별 최신 스냅샷 1행**을 고른다 (T313).
 *
 * ★ `consensus_snapshots`는 **매일 종목 수만큼 쌓이는 이력**이다(2026 연간분 3만 행,
 *   2026.3Q분 1.9만 행, 하루 약 1,000행씩 증가). 종목별 최신 1행을 고르려고 이력 전체를
 *   읽으면 화면이 날마다 한 페이지씩 느려진다. 최신 수집 회차 창
 *   (`dashboard_consensus_window_hours`)만 전수로 읽고, 그 창에 없는 종목만 종목 지정으로
 *   과거 이력을 읽는다. 창 안의 행은 창 밖의 어떤 행보다 최신이므로 **결과는 전수 조회와 같다.**
 * ★ `codes`는 화면이 실제로 보여 줄 종목 전부여야 한다. 빠진 종목은 창 밖의 옛 컨센서스를
 *   찾지 않는다 — 그 종목은 화면에서 '컨센 없음'으로 조용히 보인다.
 */
async function latestConsensusByCode<T extends { code: string; snapshot_at?: string | null }>(
  columns: string,
  filter: (q: any) => any,
  codes: string[],
): Promise<Map<string, T>> {
  const latest = new Map<string, T>();
  const keepNewest = (rows: T[]) => {
    for (const row of rows) {
      const previous = latest.get(row.code);
      if (!previous || String(row.snapshot_at ?? "") > String(previous.snapshot_at ?? "")) latest.set(row.code, row);
    }
  };
  const { data, error } = await readWithTransientRetry(
    () => filter(supabase.from("consensus_snapshots").select("snapshot_at"))
      .order("snapshot_at", { ascending: false }).limit(1),
    "consensus_snapshots newest",
  );
  if (error) throw error;
  const newest = (data as { snapshot_at: string }[] | null)?.[0]?.snapshot_at;
  if (!newest) return latest;
  const windowStart = new Date(
    new Date(newest).getTime() - constants.dashboard_consensus_window_hours * 3_600_000
  ).toISOString();
  const order = { order: ["code", "snapshot_at"] };
  keepNewest(await selectAll<T>(
    "consensus_snapshots", columns, (q) => filter(q).gte("snapshot_at", windowStart), order,
  ));
  const missing = [...new Set(codes)].filter((code) => !latest.has(code));
  const batchSize = constants.dashboard_price_fallback_query_codes;
  const batches: string[][] = [];
  for (let start = 0; start < missing.length; start += batchSize) batches.push(missing.slice(start, start + batchSize));
  const history = await Promise.all(batches.map((batch) => selectAll<T>(
    "consensus_snapshots", columns, (q) => filter(q).in("code", batch).lt("snapshot_at", windowStart), order,
  )));
  keepNewest(history.flat());
  return latest;
}

/** 발굴 목록 전용 연간 컨센서스 최소 열 — 종목별 최신 스냅샷. */
export async function getAllLatestDiscoveryConsensus(codes: string[]): Promise<Map<string, ConsensusRow>> {
  const year = Number(new Intl.DateTimeFormat("en", { timeZone: "Asia/Seoul", year: "numeric" }).format(new Date()));
  return latestConsensusByCode<ConsensusRow>(
    DISCOVERY_CONSENSUS_COLUMNS.join(","),
    (q) => q.eq("fiscal_quarter", 0).eq("source", "naver").eq("fiscal_year", year),
    codes,
  );
}

/** 발굴 목록의 평가 분기별 영업이익 컨센서스. 같은 분기는 가장 최근 스냅샷만 남긴다. */
type DiscoveryQuarterlyConsensus = Pick<ConsensusRow, "code" | "fiscal_year" | "fiscal_quarter" | "op_est" | "snapshot_at">;

export async function getAllQuarterlyDiscoveryConsensus(
  quarters: { year: number; quarter: number; codes: string[] }[],
): Promise<Map<string, DiscoveryQuarterlyConsensus>> {
  const batches = await Promise.all(quarters.map(({ year, quarter, codes }) =>
    latestConsensusByCode<DiscoveryQuarterlyConsensus>(
      "code,fiscal_year,fiscal_quarter,op_est,snapshot_at",
      (q) => q.eq("fiscal_year", year).eq("fiscal_quarter", quarter).eq("source", "naver"),
      codes,
    )));
  const latest = new Map<string, DiscoveryQuarterlyConsensus>();
  for (const byCode of batches) for (const row of byCode.values()) {
    latest.set(`${row.code}|${row.fiscal_year}|${row.fiscal_quarter}`, row);
  }
  return latest;
}

/** 결과 탭용 특정 분기 네이버 컨센서스. 이력은 종목별 최신 스냅샷 한 건만 남긴다. */
export async function getAllConsensusForQuarter(
  year: number,
  quarter: number,
  codes: string[],
): Promise<Map<string, ConsensusRow>> {
  return latestConsensusByCode<ConsensusRow>(
    CONSENSUS_COLUMNS.join(","),
    (q) => q.eq("fiscal_year", year).eq("fiscal_quarter", quarter).eq("source", "naver"),
    codes,
  );
}

export async function getConsensus(
  code: string,
  year: number,
  quarter: number
): Promise<ConsensusRow | null> {
  const { rows } = await selectWithOptionalColumns<ConsensusRow>(
    "consensus_snapshots",
    CONSENSUS_COLUMNS,
    (q, cols) => q
      .select(cols)
      .eq("code", code)
      .eq("fiscal_year", year)
      .eq("fiscal_quarter", quarter)
      .eq("source", "naver")
      .order("snapshot_at", { ascending: false })
      .limit(1)
  );
  return rows[0] ?? null;
}

/**
 * LLM 분석. `payload`는 **부분적으로만 채워질 수 있다**(§9.2 방어 1).
 * 상위 객체만 확인하고 하위를 읽으면 페이지 전체가 500이 난다 —
 * 읽는 쪽에서 필드 단위로 확인한다(`lib/analysis.ts`).
 */
export async function getRecentAnalysisRows(code: string): Promise<Array<{fiscal_year: number; fiscal_quarter: number; payload: Record<string, unknown>; created_at: string}>> {
  const {data, error} = await supabase.from("analyses").select("fiscal_year,fiscal_quarter,payload,created_at")
    .eq("code", code).order("fiscal_year", {ascending: false}).order("fiscal_quarter", {ascending: false}).range(0, 19);
  if (error) throw error;
  return data ?? [];
}

export async function getAnalysis(
  code: string,
  year: number,
  quarter: number
): Promise<Record<string, unknown> | null> {
  const { data, error } = await supabase
    .from("analyses")
    .select("code,fiscal_year,fiscal_quarter,payload")
    .eq("code", code)
    .eq("fiscal_year", year)
    .eq("fiscal_quarter", quarter)
    .limit(1);
  if (error) throw error;
  const row = ((data as unknown as { payload: unknown }[]) ?? [])[0];
  return (row?.payload as Record<string, unknown>) ?? null;
}

/**
 * 그 종목의 **가장 최근** LLM 분석 — 분기를 가리지 않는다.
 *
 * ★★ `getAnalysis`는 스크리너가 평가한 **그 분기**의 분석만 가져온다. 그런데 분석은
 *   게이트 통과 상위 종목만 돌리므로(비용 설계), 다음 분기 실적이 들어와 평가 분기가
 *   옮겨가면 **직전 분기 분석이 화면에서 통째로 사라진다.**
 *   실측(2026-08-22): 분석 보유 358종목 중 **63종목**이 그 상태였다 —
 *   분석이 멀쩡히 있는데 "아직 분석하지 않았다"가 떴다.
 * ★ 게다가 이 63종목이야말로 **내러티브를 검증할 수 있는** 유일한 대상이다.
 *   분석 이후 실제 실적이 나온 종목이기 때문이다. 버리면 검증 기능이 영영 안 돈다.
 * ★ 어느 분기 것인지를 **반드시 함께 돌려준다** — 분기를 모르면 화면이
 *   옛 분석을 이번 분기 분석인 것처럼 보여주게 된다.
 */
export async function getLatestAnalysis(code: string): Promise<{
  payload: Record<string, unknown>;
  fiscal_year: number;
  fiscal_quarter: number;
} | null> {
  const { data, error } = await supabase
    .from("analyses")
    .select("code,fiscal_year,fiscal_quarter,payload")
    .eq("code", code)
    .order("fiscal_year", { ascending: false })
    .order("fiscal_quarter", { ascending: false })
    .limit(1);
  if (error) return null;
  const row = ((data as unknown as {
    payload: unknown;
    fiscal_year: number;
    fiscal_quarter: number;
  }[]) ?? [])[0];
  if (!row?.payload) return null;
  return {
    payload: row.payload as Record<string, unknown>,
    fiscal_year: row.fiscal_year,
    fiscal_quarter: row.fiscal_quarter,
  };
}

/**
 * 섹터 실적 집계를 위한 **전 종목 분기 재무**. 특정 두 분기만 읽는다.
 *
 * ★ 종목당 전 분기를 다 읽으면 1만 행을 넘긴다 — 필요한 분기만 서버에서 걸러
 *   페이징 왕복을 줄인다. 그래도 1,000행 절단(T7)이 있으므로 페이징한다.
 */
export async function getFundamentalsForQuarters(
  quarters: { year: number; quarter: number }[]
): Promise<FundamentalRow[]> {
  if (quarters.length === 0) return [];
  const out: FundamentalRow[] = [];
  const cols = [
    "code", "fiscal_year", "fiscal_quarter", "revenue", "op", "np",
    "revenue_yoy", "revenue_qoq", "op_yoy", "op_qoq", "op_status_label", "opm", "opm_yoy_delta",
    "ttm_revenue", "is_estimate",
  ];
  // 평가 분기가 여러 개일 때 순차 조회하면 분기 수만큼 RTT가 누적된다.
  // 분기별 조건은 서로 독립적이므로 동시에 읽어 목록 첫 화면의 대기시간을 줄인다.
  const chunks = await Promise.all(quarters.map(async ({ year, quarter }) => {
    const { rows, dropped } = await selectWithOptionalColumns<FundamentalRow>(
      "quarterly_fundamentals",
      cols,
      (q, c) =>
        q.select(c).eq("fiscal_year", year).eq("fiscal_quarter", quarter).range(0, 4999)
    );
    if (rows.length >= 1000) {
      // 잘렸다 — 페이징으로 전부 읽는다.
      return selectAll<FundamentalRow>(
        "quarterly_fundamentals",
        cols.filter((c) => !dropped.includes(c)).join(","),
        (q) => q.eq("fiscal_year", year).eq("fiscal_quarter", quarter),
        { order: ["code", "fs_div"] }
      );
    }
    return rows;
  }));
  return chunks.flat();
}

// PRD Ref: §9 — 발굴 목록 (스크리너 통합)
//
// ★ 스크리너를 별도 탭으로 두지 않는다. 보던 것이 같고 다른 건 "게이트 통과분만
//   보나, 탈락까지 보나"뿐인데 그건 필터 하나다. 탭이 둘이면 열 구성이 갈라져
//   어느 쪽이 최신인지 모르게 된다.
import Link from "next/link";
import DiscoveryTable from "@/components/DiscoveryTable";
import { HORIZONS, scoreField, type OutcomeRow, getDiscoveryOutcomes } from "@/lib/outcome";
import {
  getAllLatestDiscoveryConsensus,
  getAllQuarterlyDiscoveryConsensus,
  getAllLatestDiscoveryPrices,
  getDiscoveryAnalysisSignals,
  getFundamentalsForQuarters,
  getRecentSupplyContracts,
  getLatestDiscoveryScreens,
  getUniverse,
} from "@/lib/queries";
import { quarterLabel, qIndex } from "@/lib/format";
import { sectorInfoOf } from "@/lib/sector";
import { growthCategory } from "@/lib/growthCategory";
import { getMacroContext } from "@/lib/macroContext";
import { packDiscoveryRow, type DiscoveryRow } from "@/lib/discoveryRow";
import { recommend } from "@/lib/recommendation";
import constants from "@/lib/constants.json";
import type { FundamentalRow, Grade, ScreenRow } from "@/lib/types";

export const dynamic = "force-dynamic";

const GRADE_ORDER: Grade[] = ["★", "○", "△", "·", "✕"];

/**
 * 부가 조회 하나가 잠깐 실패해도 핵심 스크리닝 목록은 보여 준다. 결측을 0으로 만들지 않고
 * 화면과 서버 로그 양쪽에 원인을 남긴다. 스크린·유니버스는 핵심이라 이 폴백을 쓰지 않는다.
 */
async function withReadFallback<T>(
  label: string,
  promise: Promise<T>,
  fallback: T
): Promise<{ value: T; warning: string | null }> {
  try {
    return { value: await promise, warning: null };
  } catch (error) {
    console.error(`[dashboard] ${label} 조회 실패`, error);
    return {
      value: fallback,
      warning: `${label} 연결이 일시적으로 끊겨 해당 값은 미수집으로 표시했다.`,
    };
  }
}

/**
 * 게이트 탈락 사유를 사람 말로.
 *
 * ★ `gate_detail`은 부분적으로 채워질 수 있다. 상위 객체만 확인하고 하위를 읽으면
 *   페이지가 500이 난다 — 필드 단위로 본다(§9.2).
 * ★ `g4`는 2026-08-22에 생겼다. **그 전에 저장된 행에는 없다** — `=== false`로만
 *   보므로 없는 행은 사유가 안 붙을 뿐 화면이 깨지지 않는다.
 */
function failReasons(detail: Record<string, unknown> | null): string[] {
  if (!detail) return [];
  const out: string[] = [];
  if (detail.g1 === false) out.push("매출 가속 없음");
  if (detail.g2 === false) out.push("이익 가속 없음");
  if (detail.g4 === false) out.push("OPM 하락");
  if (detail.g3 === false) out.push("업종·상장기간");
  if (detail.g0 === false) out.push("데이터 부족");
  return out;
}

export async function DiscoveryPage({ watchlistOnly = false }: { watchlistOnly?: boolean }) {
  // ★ 전수를 읽는다(accelerating:false). 통과분만 읽으면 필터로 탈락을 볼 수 없다.
  const screensPromise = getLatestDiscoveryScreens();
  // 늦게 발표한 종목도 포함하므로 실제 평가 분기 집합을 조회에 사용한다.
  const quartersPromise = screensPromise.then(({ rows }) =>
    [...new Set(rows.map((s) => qIndex(s.fiscal_year, s.fiscal_quarter)))]
      .map((key) => ({ year: Math.floor(key / 4), quarter: (key % 4) + 1 }))
  );
  // 추천 정렬(ADR53): 평가 분기의 **다음 분기** 영업이익 컨센서스와 그 전년 동기 실적.
  const nextQuartersPromise = screensPromise.then(({ rows }) => {
    const byQuarter = new Map<string, { year: number; quarter: number; codes: string[] }>();
    for (const row of rows) {
      const next = qIndex(row.fiscal_year, row.fiscal_quarter) + 1;
      const year = Math.floor(next / 4);
      const quarter = (next % 4) + 1;
      const entry = byQuarter.get(`${year}|${quarter}`) ?? { year, quarter, codes: [] };
      entry.codes.push(row.code);
      byQuarter.set(`${year}|${quarter}`, entry);
    }
    return [...byQuarter.values()];
  });
  const todayKst = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul" }).format(new Date());
  const contractSince = new Date(Date.now() - constants.recommendation.contract_lookback_days * 86_400_000);
  const recInputsPromise = Promise.all([
    withReadFallback("다음 분기 컨센서스", nextQuartersPromise.then(getAllQuarterlyDiscoveryConsensus), new Map()),
    withReadFallback("다음 분기 전년 실적", nextQuartersPromise.then((list) =>
      getFundamentalsForQuarters(list.map(({ year, quarter }) => ({ year: year - 1, quarter })))), []),
    withReadFallback("LLM 분석 트리거", getDiscoveryAnalysisSignals(), new Map()),
    withReadFallback("공급계약 공시", getRecentSupplyContracts(
      new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul" }).format(contractSince)), new Map()),
  ]);
  const [screenResult, universe, priceLoad, outcomeLoad, macroContext, consensusLoad, quarterlyConsensusLoad, fundLoad] =
    await Promise.all([
      screensPromise,
      getUniverse(),
      withReadFallback("시세", getAllLatestDiscoveryPrices(
        screensPromise.then(({ rows }) => rows.map((row) => row.code))
      ), { prices: new Map(), dropped: [] }),
      withReadFallback("발표 후 수익률", getDiscoveryOutcomes(), { rows: [], dropped: [] }),
      getMacroContext(),
      withReadFallback("컨센서스", screensPromise.then(({ rows }) =>
        getAllLatestDiscoveryConsensus(rows.map((row) => row.code))), new Map()),
      withReadFallback("분기 컨센서스", screensPromise.then(({ rows }) => {
        // 분기마다 그 분기를 평가 분기로 쓰는 종목만 넘긴다 — 창 밖 이력은 그 종목만 찾는다(T313).
        const byQuarter = new Map<string, { year: number; quarter: number; codes: string[] }>();
        for (const row of rows) {
          const key = `${row.fiscal_year}|${row.fiscal_quarter}`;
          const entry = byQuarter.get(key) ?? { year: row.fiscal_year, quarter: row.fiscal_quarter, codes: [] };
          entry.codes.push(row.code);
          byQuarter.set(key, entry);
        }
        return getAllQuarterlyDiscoveryConsensus([...byQuarter.values()]);
      }), new Map()),
      withReadFallback("분기 실적", quartersPromise.then(getFundamentalsForQuarters), []),
    ]);
  const [nextConsensusLoad, nextYearAgoLoad, analysisLoad, contractLoad] = await recInputsPromise;
  const { rows: screens, dropped, previousGate } = screenResult;
  const priceResult = priceLoad.value;
  const priceDates = [...priceResult.prices.values()].map(row => row.snap_date).filter(Boolean).sort();
  const latestPriceDate = priceDates.at(-1) ?? null;
  const olderPriceCount = latestPriceDate ? priceDates.filter(day => day < latestPriceDate).length : 0;
  const outcomeResult = outcomeLoad.value;
  const annualConsensus = consensusLoad.value;
  const quarterlyConsensus = quarterlyConsensusLoad.value;
  const connectionWarnings = [priceLoad.warning, outcomeLoad.warning, consensusLoad.warning, quarterlyConsensusLoad.warning, fundLoad.warning,
    nextConsensusLoad.warning, nextYearAgoLoad.warning, analysisLoad.warning, contractLoad.warning]
    .filter((warning): warning is string => warning != null);

  // ── 성장률 열의 재료 ────────────────────────────────────────────
  // ★ `screen_results`에는 YoY 원자료가 없다(점수만 있다). 표에 매출·영업이익 YoY를
  //   실으려면 그 **평가 분기의** 재무를 따로 읽어야 한다.
  // ★ 종목마다 평가 분기가 다르다(T36) — 최신 한 분기만 읽으면 먼저 발표한 종목과
  //   늦은 종목이 섞여 **일부 행만 조용히 빈다.** 실제로 존재하는 분기를 전부 읽는다.
  const funds = fundLoad.value;
  const fundByKey = new Map<string, FundamentalRow>(
    funds.map((f) => [`${f.code}|${f.fiscal_year}|${f.fiscal_quarter}`, f])
  );

  // 다음 분기의 전년 동기 실적. 키를 만드는 방식은 fundByKey와 같다.
  const nextYearAgoByKey = new Map<string, FundamentalRow>(
    nextYearAgoLoad.value.map((f) => [`${f.code}|${f.fiscal_year}|${f.fiscal_quarter}`, f])
  );

  // 발표일 기준 추적은 종목별 **최신 분기 1건**만 — 빈티지가 섞이면 안 된다(T40).
  const outcomes = new Map<string, OutcomeRow>();
  for (const o of outcomeResult.rows) {
    const prev = outcomes.get(o.code);
    const idx = o.fiscal_year * 4 + o.fiscal_quarter;
    if (!prev || idx > prev.fiscal_year * 4 + prev.fiscal_quarter) outcomes.set(o.code, o);
  }

  const rows: DiscoveryRow[] = screens.map((s: ScreenRow) => {
    const u = universe.get(s.code);
    const sectorInfo = sectorInfoOf(u);
    const o = outcomes.get(s.code);
    const f = fundByKey.get(`${s.code}|${s.fiscal_year}|${s.fiscal_quarter}`);
    const quarterConsensus = quarterlyConsensus.get(`${s.code}|${s.fiscal_year}|${s.fiscal_quarter}`);
    const opConsensusGap = f?.op != null && quarterConsensus?.op_est != null
      ? f.op - quarterConsensus.op_est
      : null;
    const next = qIndex(s.fiscal_year, s.fiscal_quarter) + 1;
    const nextYear = Math.floor(next / 4);
    const nextQuarter = (next % 4) + 1;
    const price = priceResult.prices.get(s.code);
    const analysis = analysisLoad.value.get(s.code);
    const rec = recommend({
      quarterIndex: qIndex(s.fiscal_year, s.fiscal_quarter),
      prevGatePassed: previousGate.get(s.code) ?? null,
      opYoy: f?.op_yoy ?? null,
      nextOpEstimate: nextConsensusLoad.value.get(`${s.code}|${nextYear}|${nextQuarter}`)?.op_est ?? null,
      nextOpYearAgo: nextYearAgoByKey.get(`${s.code}|${nextYear - 1}|${nextQuarter}`)?.op ?? null,
      revisionPct: price?.earnings_revision_pct ?? null,
      analysis: analysis ? {
        quarterIndex: qIndex(analysis.fiscal_year, analysis.fiscal_quarter),
        genuine: analysis.genuine,
        triggers: analysis.triggers,
      } : null,
      contract: contractLoad.value.get(s.code) ?? null,
      pri: s.pri,
      ret3m: price?.ret_3m ?? null,
      ret5d: price?.ret_5d ?? null,
      today: todayKst,
    });
    const excess: DiscoveryRow["excess"] = {};
    for (const d of HORIZONS) {
      excess[d] = o ? ((o[scoreField(d)] as number | null) ?? null) : null;
    }
    return {
      code: s.code,
      name: u?.name ?? s.code,
      board: u?.board ?? null,
      // ★ DB 컬럼이 없어도 industry·products로 즉시 분류한다(DDL 불필요).
      sector: sectorInfo.sector,
      sectorProcess: sectorInfo.process,
      sectorTheme: sectorInfo.etfTheme,
      sectorBasis: sectorInfo.basis,
      industry: u?.industry ?? null,
      marketCap: priceResult.prices.get(s.code)?.market_cap_krw ?? u?.market_cap_krw ?? null,
      quarter: quarterLabel(s.fiscal_year, s.fiscal_quarter),
      quarterIndex: qIndex(s.fiscal_year, s.fiscal_quarter),
      gatePassed: s.gate_passed,
      turnaround: s.turnaround,
      category: growthCategory(s),
      grade: s.grade as Grade | null,
      score: s.score_final ?? s.score_flash,
      pri: s.pri,
      hasConsensus: s.has_consensus,
      opConsensusGap,
      baseEffect: s.base_effect_warning,
      failReasons: failReasons((s.gate_detail as Record<string, unknown> | null) ?? null),
      // ★ 재무 행을 못 찾으면 null이다. 0으로 채우지 않는다 — 미수집과 '0% 성장'은 다르다.
      revenueYoy: f?.revenue_yoy ?? null,
      revenueQoq: f?.revenue_qoq ?? null,
      opYoy: f?.op_yoy ?? null,
      opQoq: f?.op_qoq ?? null,
      opStatusLabel: f?.op_status_label ?? null,
      opmYoyDelta: f?.opm_yoy_delta ?? null,
      per4q: annualConsensus.get(s.code)?.per ?? null,
      forwardPer: annualConsensus.get(s.code)?.fwd_per ?? null,
      roe: annualConsensus.get(s.code)?.roe_est ?? null,
      forwardRoe: annualConsensus.get(s.code)?.roe_next_est ?? null,
      ret5d: priceResult.prices.get(s.code)?.ret_5d ?? null,
      excess,
      recScore: rec.score,
      recAxes: rec.axes,
      recReasons: rec.reasons,
    };
  });

  const growth = rows.filter((r) => r.category === "growth");
  const turnarounds = rows.filter((r) => r.category === "turnaround");
  const counts = new Map<Grade, number>();
  // 발송 파이프라인은 기존 등급 계약을 유지한다. 이번 변경은 LLM 대상만 성장 가속으로 제한한다.
  for (const r of rows) {
    if (r.grade) counts.set(r.grade, (counts.get(r.grade) ?? 0) + 1);
  }
  const notifyCount = (counts.get("★") ?? 0) + (counts.get("○") ?? 0);
  const dataAsOf = [...priceResult.prices.values()]
    .map((price) => price.snap_date)
    .filter(Boolean)
    .sort()
    .at(-1) ?? null;

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-bold text-white">
          {watchlistOnly ? "관심 종목" : "발굴 목록"}
        </h1>
        <p className="mt-1 text-xs text-emerald-300">
          주가·시총 최신 기준일 {latestPriceDate ?? "미확인"} · 거래일 16시 하루 1회 갱신
          {olderPriceCount > 0 && ` · 이전 기준일 ${olderPriceCount}종목`}
          {" · 실적은 표시된 분기, 전망은 컨센서스 수집일 기준"}
        </p>
        <p className="mt-1 text-sm text-white">
          {watchlistOnly ? (
            "이 브라우저에 저장한 종목이다. ★를 다시 누르면 목록에서 제거된다."
          ) : (
            <>
              성장 가속{" "}
              <strong className="text-white">{growth.length.toLocaleString("ko-KR")}종목</strong>
              {" · 턴어라운드 "}
              <strong className="text-emerald-300">{turnarounds.length.toLocaleString("ko-KR")}종목</strong>
              {" / 전체 "}{rows.length.toLocaleString("ko-KR")}
              {" · 발송 대상(★/○) "}
              <strong className="text-amber-300">{notifyCount}</strong>
            </>
          )}
        </p>

        {/* ★ 서술형을 쓰지 않는다(사용자 요청). 조건은 조건처럼, 정의는 한 줄로.
            ★★ 이 문구는 **게이트 코드와 같아야 한다.** G4(OPM)를 게이트에 넣지 않은 채
               여기에만 적으면 화면이 거짓말을 한다 — 틀린 안내는 사람을 틀린 행동으로
               이끈다(T83). `src/screener/gate.py`가 실제로 넷을 본다. */}
        {!watchlistOnly && <div className="mt-2 rounded border border-slate-700 bg-slate-900/60 px-3 py-2 text-sm">
          <div className="text-white">
            <strong className="text-white">성장 가속</strong> ={" "}
            <strong className="text-amber-300">매출 YoY 가속</strong>
            {" + "}
            <strong className="text-amber-300">영업이익 YoY 가속</strong>
            {" + "}
            <strong className="text-amber-300">OPM YoY 상승</strong>
          </div>
          <table className="mt-1.5 text-xs">
            <tbody className="text-white">
              <tr>
                <td className="pr-3 font-mono text-white">G1</td>
                <td className="pr-2">매출 YoY</td>
                <td className="text-amber-300">가속 · 양(+)</td>
              </tr>
              <tr>
                <td className="pr-3 font-mono text-white">G2</td>
                <td className="pr-2">영업이익 YoY</td>
                <td className="text-amber-300">가속 · 양(+)</td>
                <td className="pl-2 text-white">흑자전환 통과</td>
              </tr>
              <tr>
                <td className="pr-3 font-mono text-white">G4</td>
                <td className="pr-2">영업이익률(OPM)</td>
                <td className="text-amber-300">전년 동기보다 상승</td>
                <td className="pl-2 text-white">방향만 본다(크기는 스코어 B1)</td>
              </tr>
              <tr>
                <td className="pr-3 font-mono text-white">G3</td>
                <td className="pr-2">업종·이력</td>
                <td className="text-white">제외업종 아님 · 5분기+</td>
              </tr>
            </tbody>
          </table>
          <div className="mt-1 text-xs text-white">
            세 성장 조건과 업종·이력 조건을 모두 만족한 종목이다 · 흑자전환은 별도 턴어라운드로 분류한다
          </div>
        </div>}
      </div>

      {dropped.length > 0 && (
        <p className="rounded border border-amber-700 bg-amber-900/30 px-3 py-2 text-sm text-amber-200">
          ⚠ 아직 DB에 없는 컬럼을 제외하고 조회했다: {dropped.join(", ")}
        </p>
      )}
      {outcomeResult.dropped.length > 0 && (
        <p className="rounded border border-amber-700 bg-amber-900/30 px-3 py-2 text-sm text-amber-200">
          ⚠ 발표일 기준 추적 컬럼이 없다: {outcomeResult.dropped.join(", ")}.
          <strong className="ml-1">0%가 아니라 미수집이다.</strong>
        </p>
      )}
      {connectionWarnings.length > 0 && (
        <div className="rounded border border-amber-700 bg-amber-900/30 px-3 py-2 text-sm text-amber-100">
          <strong>일부 데이터 연결 지연</strong>
          <ul className="mt-1 list-disc pl-5">
            {connectionWarnings.map((warning) => <li key={warning}>{warning}</li>)}
          </ul>
          <span className="text-amber-200">0이 아니라 미수집이며, 다음 자동 갱신에서 다시 확인한다.</span>
        </div>
      )}

      {!watchlistOnly && <div className="flex flex-wrap gap-2">
        {GRADE_ORDER.map((g) => (
          <div key={g}
               className="rounded border border-slate-700 bg-slate-900/60 px-3 py-1.5 text-sm text-white"
               title={{
                 "★": "투자 매력 높음 · 주가 미반영",
                 "○": "투자 매력 높음 · 부분반영 또는 중간 점수 · 미반영",
                 "△": "투자 매력 높음 · 선반영",
                 "·": "중간",
                 "✕": "투자 매력 낮음 · 선반영",
               }[g]}>
            <span className="mr-2 text-base font-bold text-white">{g}</span>
            <span className="text-white">{counts.get(g) ?? 0}</span>
          </div>
        ))}
      </div>}

      <DiscoveryTable
        wireRows={rows.map(packDiscoveryRow)}
        favoriteOnly={watchlistOnly}
        dataAsOf={dataAsOf}
        macroContext={macroContext}
      />

      <div className="rounded border border-slate-700 bg-slate-900/40 px-3 py-2 text-sm">
        <table className="text-xs">
          <tbody>
            <tr>
              <td className="whitespace-nowrap pr-3 font-semibold text-white">투자 매력도</td>
              <td className="text-white">산업 성장·산업 내 위치·실적·성장 스토리·PER/F.PER·ROE·FCF (100점). 현재 주가는 주가반영도와 등급에서 별도 반영</td>
            </tr>
            <tr>
              <td className="whitespace-nowrap pr-3 font-semibold text-white">매출·영업이익 YoY</td>
              <td className="text-white">
                평가 분기의 전년 동기 대비 성장률 ·{" "}
                <strong className="text-white">흑전·적전</strong>은 %를 만들지 않고 라벨로 쓴다
              </td>
            </tr>
            <tr>
              <td className="whitespace-nowrap pr-3 font-semibold text-white">매출·영업이익 QoQ</td>
              <td className="text-white">평가 분기의 직전 분기 대비 성장률 · 계절성 판단을 위한 참고 지표</td>
            </tr>
            <tr>
              <td className="whitespace-nowrap pr-3 font-semibold text-white">OPM YoY</td>
              <td className="text-white">
                영업이익률의 전년 동기 대비 변화(%p) ·{" "}
                <strong className="text-amber-300">양(+)이어야 성장 가속이다(G4)</strong>
              </td>
            </tr>
            <tr>
              <td className="whitespace-nowrap pr-3 font-semibold text-white">주가 반영도</td>
              <td className="text-white">
                주가가 아는 정도 ·{" "}
                <strong className="text-amber-300">낮을수록 아직 안 올랐다</strong>
              </td>
            </tr>
            <tr>
              <td className="whitespace-nowrap pr-3 font-semibold text-amber-300">★</td>
              <td className="text-white">기업 점수 높음 + 주가 반영도 낮음 = 가장 찾던 구간</td>
            </tr>
            <tr>
              <td className="whitespace-nowrap pr-3 font-semibold text-indigo-200">분기실적 발표 전후 주가 변화</td>
              <td className="text-white">
                발표 당일 종가를 기준점으로 계산한 수익률 (영업일, 절대 수익률) ·{" "}
                <Link href="/outcome" className="text-sky-300 underline">시기별 전략</Link>
              </td>
            </tr>
            <tr>
              <td className="whitespace-nowrap pr-3 font-semibold text-white">—</td>
              <td className="text-white">측정하지 못함 (0이 아니다)</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default async function HomePage() {
  return <DiscoveryPage />;
}

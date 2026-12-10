"use client";
// PRD Ref: §9 — 발굴 목록 + 관심 종목
//
// ★ 두 화면을 합친 이유: 보던 것이 같았다. 다른 건 "게이트 통과분만 보나,
//   탈락까지 보나"뿐인데 그건 **필터 하나**다. 탭이 둘이면 같은 종목을
//   두 곳에서 찾게 되고, 열 구성이 갈라져 어느 쪽이 최신인지 모르게 된다.
//
// ★ 기본은 '가속 중(통과)'이다. 이 시스템은 발굴 도구이고 탈락 종목이
//   먼저 보이면 눈이 갈 곳을 잃는다. 탈락은 "왜 안 걸렸나"를 볼 때만 켠다.
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import MultiSelect from "@/components/MultiSelect";
import MacroMarketOverview from "@/components/MacroMarketOverview";
import constants from "@/lib/constants.json";
import { GRADE_COLOR, GRADE_MEANING, type Grade } from "@/lib/types";
import type { MacroContext } from "@/lib/macroContext";
import { HORIZONS, horizonLabel } from "@/lib/outcome";
import { ALL_SECTORS, canonicalSectorName } from "@/lib/sector";
import {
  unpackDiscoveryRow,
  type DiscoveryRow,
  type DiscoveryRowWire,
} from "@/lib/discoveryRow";
import {
  DEFAULT_FILTERS,
  cyclePrimarySort,
  fromQuery,
  loadStored,
  removeSortRule,
  saveStored,
  toQuery,
  type CapFilter,
  type ConsensusFilter,
  type DiscoveryFilters,
  type GateFilter,
  type SortDir,
  type SortKey,
} from "@/lib/discoveryFilters";

/** 정렬 상태를 글로 알릴 때 쓰는 이름. 머리글 라벨과 **같은 말**이어야 한다. */
const SORT_LABEL: Partial<Record<SortKey, string>> = {
  rec: "추천 점수",
  score: "투자 매력도",
  revenueYoy: "매출 YoY",
  revenueQoq: "매출 QoQ",
  opYoy: "영업이익 YoY",
  opQoq: "영업이익 QoQ",
  opmYoyDelta: "OPM YoY",
  pri: "주가 반영도",
  marketCap: "시총",
  per4q: "올해 PER(예상)",
  forwardPer: "내년 F.PER",
  roe: "ROE",
  forwardRoe: "F.ROE",
  ret5d: "최근 5일",
  ...Object.fromEntries(
    HORIZONS.map((d) => [
      `d${d}`,
      d < 0 ? `전 ${Math.abs(d)}일` : d === 0 ? "당일" : `후 ${d}일`,
    ])
  ),
};

const GRADE_RANK = new Map<Grade, number>(["★", "○", "△", "·", "✕"].map((g, i) => [g as Grade, i]));
const PRI_LOW = Number(constants.matrix.pri_low);

/** 흑전·게이트 통과·미반영이 확인된 초기 전환 후보. 수주 증거는 별도 확인 사항이다. */
function isEarlyInflectionCandidate(row: DiscoveryRow): boolean {
  return row.turnaround === true && row.gatePassed === true &&
    (row.grade === "★" || row.grade === "○") &&
    row.pri != null && row.pri < PRI_LOW;
}

/** 기본 정렬 — 가격과 기업 점수를 합산하지 않고 순서대로 비교한다(ADR 5). */
function byDefault(
  a: DiscoveryRow,
  b: DiscoveryRow,
  sectorRank: ReadonlyMap<string, number>,
  sortMode: MacroContext["sortMode"],
  boardRank: ReadonlyMap<string, number>
): number {
  let macroOrder = (sectorRank.get(a.sector) ?? 99) - (sectorRank.get(b.sector) ?? 99);
  // 같은 거시 적합 섹터에서는 당일 한국 시장의 상대강세 보드 흐름을 확인한다.
  macroOrder ||= (boardRank.get(a.board ?? "") ?? 99) - (boardRank.get(b.board ?? "") ?? 99);
  // 초기 흑전은 같은 매크로 적합 섹터 안에서 먼저 본다. 수주가 늘었다고 추정하지 않는다.
  macroOrder ||= Number(isEarlyInflectionCandidate(b)) - Number(isEarlyInflectionCandidate(a));
  if (sortMode === "quality_price") {
    macroOrder ||= (
      ((b.score ?? -Infinity) - (a.score ?? -Infinity)) ||
      ((a.pri ?? Infinity) - (b.pri ?? Infinity)) ||
      ((a.forwardPer ?? Infinity) - (b.forwardPer ?? Infinity)) ||
      ((b.forwardRoe ?? -Infinity) - (a.forwardRoe ?? -Infinity)) ||
      ((b.opYoy ?? -Infinity) - (a.opYoy ?? -Infinity))
    );
  } else if (sortMode === "earnings_growth") {
    macroOrder ||= (
      ((b.score ?? -Infinity) - (a.score ?? -Infinity)) ||
      ((b.opYoy ?? -Infinity) - (a.opYoy ?? -Infinity)) ||
      ((b.forwardRoe ?? -Infinity) - (a.forwardRoe ?? -Infinity)) ||
      ((a.pri ?? Infinity) - (b.pri ?? Infinity))
    );
  } else {
    macroOrder ||= (
      ((b.score ?? -Infinity) - (a.score ?? -Infinity)) ||
      ((a.pri ?? Infinity) - (b.pri ?? Infinity)) ||
      ((b.opYoy ?? -Infinity) - (a.opYoy ?? -Infinity))
    );
  }
  if (macroOrder) return macroOrder;
  // 추천축을 모두 비교한 뒤에만 등급·최신분기를 동률 해소로 쓴다.
  return (
    ((GRADE_RANK.get(a.grade as Grade) ?? 99) - (GRADE_RANK.get(b.grade as Grade) ?? 99)) ||
    (b.quarterIndex - a.quarterIndex) ||
    ((b.marketCap ?? -Infinity) - (a.marketCap ?? -Infinity))
  );
}

const REC = constants.recommendation;
/** 추천 정렬 규칙을 화면에 그대로 적는 한 줄. 가중치는 constants.json에서 읽는다. */
const RECOMMENDATION_RULE =
  `시스템 규칙 점수(0~100) — 실적 가속 지속 ${REC.axis_weights.continuation} · ` +
  `3개월 트리거 ${REC.axis_weights.trigger} · 초기 상승 구간 ${REC.axis_weights.early}. ` +
  "측정되지 않은 신호는 분모에서 빼고, 트리거 근거가 없으면 0이다. 투자 매력도·주가반영도 값은 바꾸지 않는다. 매수 권유가 아니다.";
const REC_AXIS_LABELS = ["실적 지속", "트리거", "초기 구간"] as const;

function fmtAxis(value: number | null): string {
  return value == null ? "–" : (value * 100).toFixed(0);
}

/** 추천 점수와 그 근거. 축 값은 0~100으로 보여 주고, 근거 문장은 펼쳐서 본다. */
function RecommendationCell({ row }: { row: DiscoveryRow }) {
  if (row.recScore == null) {
    return <span className="text-xs text-white" title="실적 지속·초기 구간 신호가 모두 미측정">미측정</span>;
  }
  return (
    <details className="text-left">
      <summary className="cursor-pointer list-none text-right">
        <span className="font-bold text-[#f7c948]">{row.recScore.toFixed(0)}</span>
        <span className="ml-1 block text-[10px] font-normal text-white">
          {row.recAxes.map((value, index) => `${REC_AXIS_LABELS[index]} ${fmtAxis(value)}`).join(" · ")}
        </span>
      </summary>
      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] font-normal leading-4 text-white">
        {row.recReasons.map((reason) => <li key={reason}>{reason}</li>)}
      </ul>
    </details>
  );
}

/**
 * 정렬 키 → 그 행의 값. **없으면 `null`이지 0이 아니다.**
 *
 * ★ 0으로 바꾸면 미측정 종목이 '0%'인 것처럼 다른 종목 사이에 끼어 앉는다.
 *   이 프로젝트는 결측과 0을 반드시 구분한다(`False`와 `None`을 가르는 것과 같은 규칙).
 */
function sortValue(r: DiscoveryRow, key: SortKey): number | null {
  switch (key) {
    case "rec": return r.recScore;
    case "score": return r.score;
    case "revenueYoy": return r.revenueYoy;
    case "revenueQoq": return r.revenueQoq;
    case "opYoy": return r.opYoy;
    case "opQoq": return r.opQoq;
    case "opmYoyDelta": return r.opmYoyDelta;
    case "pri": return r.pri;
    case "marketCap": return r.marketCap;
    case "per4q": return r.per4q;
    case "forwardPer": return r.forwardPer;
    case "roe": return r.roe;
    case "forwardRoe": return r.forwardRoe;
    case "ret5d": return r.ret5d;
    default: {
      // `d-5`·`d0`·`d5`… — 실적 발표일 기준 수익률(절대)
      const day = Number(key.slice(1));
      if (!Number.isFinite(day)) return null;
      return r.excess[day as (typeof HORIZONS)[number]] ?? null;
    }
  }
}

/**
 * 정렬 가능한 머리글 한 칸.
 *
 * ★ `<button>`이어야 한다. `<th onClick>`은 키보드로 닿지 않고 스크린리더가
 *   누를 수 있는 것으로 읽지 않는다. 다중 정렬에서는 1순위 열에만
 *   `aria-sort`를 붙이고 나머지 우선순위는 버튼의 읽기 이름으로 알린다.
 */
function SortableTh({
  label, sortKey, priority, dir, onSort, title, className = "", tone = "",
}: {
  label: string;
  sortKey: SortKey;
  priority: number | null;
  dir: SortDir | null;
  onSort: (k: SortKey) => void;
  title?: string;
  className?: string;
  tone?: string;
}) {
  const active = priority != null && dir != null;
  const state = !active ? "기본" : dir === "desc" ? "내림" : "오름";
  const nextState = !active ? "오름차순" : dir === "asc" ? "내림차순" : "기본";
  return (
    <th
      scope="col"
      aria-sort={priority === 1 ? (dir === "desc" ? "descending" : "ascending") : undefined}
      className={`border-l border-slate-700/70 px-3 py-2.5 text-right font-semibold ${tone} ${className}`}
      title={title}
    >
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        className="inline-flex w-full items-center justify-end gap-1.5 whitespace-nowrap hover:text-white"
        // ★ 지금 상태와 **다음에 무슨 일이 일어나는지**를 함께 읽어 준다.
        aria-label={`${label} 기준 정렬 (${state}${active ? `, ${priority}순위` : ""}; 다음: ${nextState})`}
      >
        <span>{label}</span>
        {active && (
          <span className="rounded-full bg-sky-400/20 px-1.5 py-0.5 text-[10px] text-sky-200" aria-hidden="true">
            {priority}
          </span>
        )}
        <span className={`rounded px-1 py-0.5 text-[10px] ${active ? "bg-sky-400/15 text-sky-200" : "bg-slate-800 text-white"}`} aria-hidden="true">
          {state}
        </span>
      </button>
    </th>
  );
}

const GATE_LABEL: Record<GateFilter, string> = {
  opportunity: "초기 성장",
  growth: "성장 가속",
  revenue_slow_op_accel: "매출 YoY 둔화 + 영익 YoY 가속",
  turnaround: "턴어라운드",
  other: "기타",
  all: "전 종목",
};

function translatedSourceUrl(url: string): string {
  // 공식 사이트는 Google 번역 프록시의 iframe/봇 차단 때문에 빈 화면이 될 수 있다.
  // 수집 때 검증한 한국어 요약을 같은 대시보드 안에서 보여 주고 원문은 그 페이지에서 분리한다.
  return `/macro/translation?source=${encodeURIComponent(url)}`;
}

const GATE_CRITERIA: Record<GateFilter, string[]> = {
  opportunity: ["실적 가속 또는 가속 게이트를 통과한 흑자전환", "★·○와 낮은 주가반영도를 우선", "수주·고객 수요는 공시에서 재확인"],
  growth: ["매출 YoY 가속", "영업이익 YoY 가속", "OPM YoY 상승"],
  revenue_slow_op_accel: ["매출은 둔화", "영업이익은 가속", "원가·제품 믹스 개선 여부 확인"],
  turnaround: ["영업이익 흑자전환", "매출·마진의 지속 가능성 확인", "낮은 주가반영도 우선"],
  other: ["위 성장 유형에 속하지 않은 종목", "최신 실적·가격을 개별 확인", "등급과 주가반영도를 함께 비교"],
  all: ["전체 성장 유형", "사용자 필터와 다중 정렬 적용", "버튼으로 기본 우선순위 복원"],
};

const CAP_BOUNDS: Record<Exclude<CapFilter, "all">, [number, number]> = {
  large: [1e12, Infinity],
  mid: [3e11, 1e12],
  small: [0, 3e11],
};
const CAP_LABEL: Record<CapFilter, string> = {
  all: "시총 전체",
  large: "1조 이상",
  mid: "3천억~1조",
  small: "3천억 미만",
};

const GRADE_ORDER: Grade[] = ["★", "○", "△", "·", "✕"];

interface SectorPriority {
  sector: string;
  macroRank: number;
  candidates: number;
  attractive: number;
  attractiveRate: number;
  underreflectedRate: number;
  positiveOpRate: number;
  medianScore: number | null;
  medianPri: number | null;
  medianRet5d: number | null;
}

const RANKING_CONFIG = constants.discovery_ranking as {
  sector_min_candidates: number;
  sector_top_n: number;
};

function median(values: (number | null)[]): number | null {
  const measured = values.filter((value): value is number => value != null).sort((a, b) => a - b);
  if (measured.length === 0) return null;
  const mid = Math.floor(measured.length / 2);
  return measured.length % 2 ? measured[mid] : (measured[mid - 1] + measured[mid]) / 2;
}

/**
 * 최신 행의 실적·가격에서 만드는 섹터 우선순위.
 * 공식 미국·글로벌 매크로는 기회 묶음만 정하고, 실제 승격은 ★/○가 있는 섹터에 한한다.
 */
function buildSectorPriorities(
  rows: DiscoveryRow[],
  preferredSectors: readonly string[]
): SectorPriority[] {
  const macroRanks = new Map(preferredSectors.map((sector, index) => [sector, index]));
  const buckets = new Map<string, DiscoveryRow[]>();
  for (const row of rows) {
    if (row.gatePassed !== true || row.sector === "기타") continue;
    const bucket = buckets.get(row.sector) ?? [];
    bucket.push(row);
    buckets.set(row.sector, bucket);
  }
  return [...buckets.entries()]
    .filter(([, members]) => members.length >= RANKING_CONFIG.sector_min_candidates)
    .map(([sector, members]) => {
      const attractive = members.filter((row) => row.grade === "★" || row.grade === "○").length;
      const measuredPri = members.filter((row) => row.pri != null);
      const measuredOp = members.filter((row) => row.opYoy != null);
      return {
        sector,
        macroRank: macroRanks.get(sector) ?? Number.MAX_SAFE_INTEGER,
        candidates: members.length,
        attractive,
        attractiveRate: attractive / members.length,
        underreflectedRate: measuredPri.length === 0 ? 0
          : measuredPri.filter((row) => (row.pri as number) <= PRI_LOW).length / measuredPri.length,
        positiveOpRate: measuredOp.length === 0 ? 0
          : measuredOp.filter((row) => (row.opYoy as number) > 0).length / measuredOp.length,
        medianScore: median(members.map((row) => row.score)),
        medianPri: median(members.map((row) => row.pri)),
        medianRet5d: median(members.map((row) => row.ret5d)),
      };
    })
    .filter((row) => row.attractive > 0)
    .sort((a, b) =>
      (a.macroRank - b.macroRank) ||
      (b.attractiveRate - a.attractiveRate) ||
      (b.underreflectedRate - a.underreflectedRate) ||
      ((b.medianRet5d ?? -Infinity) - (a.medianRet5d ?? -Infinity)) ||
      ((b.medianScore ?? -Infinity) - (a.medianScore ?? -Infinity)) ||
      (b.positiveOpRate - a.positiveOpRate) ||
      (b.attractive - a.attractive)
    );
}

function fmtCap(v: number | null): string {
  if (v == null) return "—";
  return v >= 1e12 ? `${(v / 1e12).toFixed(1)}조` : `${Math.round(v / 1e8).toLocaleString("ko-KR")}억`;
}
function fmtNum(v: number | null, digits = 1): string {
  return v == null ? "—" : v.toFixed(digits);
}
function fmtPct(v: number | null | undefined): string {
  if (v == null) return "—";
  return `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;
}
/** 수익률 색 — 표에서 눈이 먼저 가야 하는 열이다. */
function tone(v: number | null | undefined): string {
  if (v == null) return "text-white";
  if (v > 0) return "text-rose-300 font-semibold";
  if (v < 0) return "text-sky-300";
  return "text-white";
}
/**
 * 성장률 칸. 부호가 바뀌는 구간은 **%가 아니라 라벨**이다(T25) —
 * 여기서 0%로 채우면 흑자전환이 '성장 없음'으로 보인다.
 */
function growthCell(value: number | null, label: string | null): string {
  if (value != null) return fmtPct(value);
  return label ?? "—";
}

/** 초기 DOM을 작게 유지하고 필요할 때만 늘린다. 전수 데이터는 필터·정렬에 그대로 쓴다. */
const INITIAL_ROWS = constants.discovery_initial_rows;
const ROW_STEP = constants.discovery_row_step;
const FAVORITES_KEY = "heimdallr.favorite_codes.v1";
const SECTOR_OVERRIDES_KEY = "heimdallr.sector_overrides.v1";

function loadFavorites(): string[] {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(FAVORITES_KEY) ?? "[]");
    return Array.isArray(parsed)
      ? parsed.filter(
          (code): code is string => typeof code === "string" && /^[0-9A-Z]{6}$/.test(code)
        )
      : [];
  } catch {
    return [];
  }
}

function loadSectorOverrides(): Record<string, string> {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(SECTOR_OVERRIDES_KEY) ?? "{}");
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    return Object.fromEntries(Object.entries(parsed).filter(([code, sector]) =>
      /^[0-9A-Z]{6}$/.test(code) && typeof sector === "string" && sector.trim().length > 0 && sector.trim().length <= 40
    ).map(([code, sector]) => [code, canonicalSectorName(String(sector))]));
  } catch {
    return {};
  }
}

function canonicalizeSectorFilters(filters: DiscoveryFilters): DiscoveryFilters {
  return {
    ...filters,
    sectors: [...new Set(filters.sectors.map(canonicalSectorName))],
  };
}

const CUSTOM_SECTOR_VALUE = "__custom_sector__";

function SectorEditor({
  code,
  name,
  sector,
  process,
  originalSector,
  overridden,
  options,
  onSave,
  onReset,
}: {
  code: string;
  name: string;
  sector: string;
  process: "전" | "후" | null;
  originalSector: string;
  overridden: boolean;
  options: string[];
  onSave: (code: string, value: string, originalSector: string) => void;
  onReset: (code: string) => void;
}) {
  const [editingCustom, setEditingCustom] = useState(false);
  const [draft, setDraft] = useState(sector);

  useEffect(() => {
    setDraft(sector);
  }, [sector]);

  function saveCustom() {
    const value = draft.trim();
    if (!value) return;
    onSave(code, value, originalSector);
    setEditingCustom(false);
  }

  if (editingCustom) {
    return (
      <div className="flex items-center gap-1">
        <input
          value={draft}
          maxLength={40}
          autoFocus
          aria-label={`${name} 새 섹터명`}
          className="min-w-0 flex-1 rounded border border-sky-500/70 bg-sky-950/60 px-1.5 py-1 text-[11px] font-semibold text-sky-100 outline-none focus:ring-1 focus:ring-sky-400"
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") saveCustom();
            if (event.key === "Escape") {
              setDraft(sector);
              setEditingCustom(false);
            }
          }}
        />
        <button type="button" onClick={saveCustom} disabled={!draft.trim()}
          className="rounded bg-sky-500 px-1.5 py-1 text-[10px] font-black text-white disabled:cursor-not-allowed"
          aria-label={`${name} 새 섹터 저장`} title="새 섹터 저장">✓</button>
        <button type="button" onClick={() => { setDraft(sector); setEditingCustom(false); }}
          className="rounded px-1 py-1 text-[10px] font-bold text-white hover:bg-slate-800"
          aria-label={`${name} 섹터 수정 취소`} title="취소">×</button>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-0.5">
      <select
        value={sector}
        aria-label={`${name} 섹터 선택`}
        title="섹터를 선택하면 즉시 저장됩니다"
        style={{ width: `${Math.min(9.5, Math.max(5.5, Array.from(sector).length + 1))}em` }}
        className={`min-w-0 shrink rounded border px-0.5 py-1 text-[10px] font-semibold outline-none ${overridden ? "border-sky-500/70 bg-sky-950/60 text-sky-100" : "border-slate-700 bg-slate-900 text-white"}`}
        onChange={(event) => {
          if (event.target.value === CUSTOM_SECTOR_VALUE) {
            setDraft("");
            setEditingCustom(true);
            return;
          }
          onSave(code, event.target.value, originalSector);
        }}
      >
        {options.map((option) => <option key={option} value={option}>{option}</option>)}
        <option value={CUSTOM_SECTOR_VALUE}>＋ 직접 입력…</option>
      </select>
      {process && sector.startsWith("반도체") && (
        <sup className="shrink-0 rounded border border-slate-600 px-0.5 py-px text-[9px] font-bold leading-none text-white"
             title={`${process}공정`}>
          {process}
        </sup>
      )}
      {overridden && (
        <button type="button" onClick={() => onReset(code)}
          className="shrink-0 rounded px-0.5 py-1 text-[10px] font-bold text-sky-300 hover:bg-slate-800"
          aria-label={`${name} 원래 섹터 복원`} title="원래 분류 복원">↺</button>
      )}
    </div>
  );
}

export default function DiscoveryTable({
  wireRows,
  favoriteOnly = false,
  dataAsOf,
  macroContext,
}: {
  wireRows: DiscoveryRowWire[];
  favoriteOnly?: boolean;
  dataAsOf: string | null;
  macroContext: MacroContext;
}) {
  const baseRows = useMemo(() => wireRows.map(unpackDiscoveryRow), [wireRows]);
  const baseSectorByCode = useMemo(
    () => new Map(baseRows.map((row) => [row.code, row.sector])),
    [baseRows]
  );
  // ★ 첫 렌더는 **반드시 기본값**이어야 한다. sessionStorage를 렌더 중에 읽으면
  //   서버가 그린 HTML과 달라져 하이드레이션이 깨진다(화면이 통째로 다시 그려진다).
  //   복원은 마운트 후 effect에서 한다.
  const [filters, setFilters] = useState<DiscoveryFilters>(DEFAULT_FILTERS);
  const [favorites, setFavorites] = useState<string[]>([]);
  const [favoritesRestored, setFavoritesRestored] = useState(false);
  const [visibleLimit, setVisibleLimit] = useState(INITIAL_ROWS);
  const [sectorOverrides, setSectorOverrides] = useState<Record<string, string>>({});
  // ★★ **ref가 아니라 state여야 한다.** ref로 두면 복원 effect가 `true`로 바꾼 값을
  //   같은 커밋의 저장 effect가 곧바로 읽어, 아직 **기본값인** filters를 저장해
  //   방금 복원한 값을 덮어쓴다. 실측: 결과 추적 탭에 갔다 돌아오면 필터가 초기화됐다.
  //   개발 모드의 StrictMode 이중 실행이 이걸 한 번 더 확실히 깨뜨린다
  //   (지워진 저장소를 두 번째 실행이 다시 읽어 기본값을 확정한다).
  //   state면 저장 effect가 **복원된 filters와 같은 렌더**에서만 켜지므로 순서가 보장된다.
  const [restored, setRestored] = useState(false);

  // ── 복원: URL > 저장된 상태 > 기본값 ─────────────────────────
  // ★ URL이 이긴다. 결과 추적에서 `?sectors=반도체`로 들어왔는데 저장된 옛 필터가
  //   덮어쓰면 **링크가 조용히 무시된다** — 누른 사람은 그 섹터를 봤다고 믿는다.
  useEffect(() => {
    const { filters: fromUrl, hadAny } = fromQuery(window.location.search);
    setFilters(canonicalizeSectorFilters(
      hadAny
        ? fromUrl
        : favoriteOnly
          ? { ...DEFAULT_FILTERS, gate: "all" }
          : loadStored() ?? DEFAULT_FILTERS
    ));
    setRestored(true);
    setFavorites(loadFavorites());
    setFavoritesRestored(true);
    setSectorOverrides(loadSectorOverrides());
  }, [favoriteOnly]);

  const rows = useMemo(() => baseRows.map((row) => ({
    ...row,
    sector: sectorOverrides[row.code] ?? row.sector,
  })), [baseRows, sectorOverrides]);

  // ── 저장 + 주소 반영 ──────────────────────────────────────────
  // ★ `history.replaceState`를 쓴다. Next의 router.replace를 쓰면 서버 컴포넌트가
  //   다시 돌아 전 종목을 재조회한다 — 체크박스 하나에 왕복이 붙는다.
  useEffect(() => {
    if (!restored) return;
    if (!favoriteOnly) saveStored(filters);
    const q = toQuery(filters);
    const url = q ? `${window.location.pathname}?${q}` : window.location.pathname;
    window.history.replaceState(null, "", url);
  }, [favoriteOnly, filters, restored]);

  function toggleFavorite(code: string) {
    setFavorites((current) => {
      const next = current.includes(code)
        ? current.filter((item) => item !== code)
        : [...current, code];
      window.localStorage.setItem(FAVORITES_KEY, JSON.stringify(next));
      return next;
    });
  }

  function saveSectorOverride(code: string, rawValue: string, originalSector: string) {
    const value = canonicalSectorName(rawValue);
    if (!/^[0-9A-Z]{6}$/.test(code) || !value || value.length > 40) return;
    setSectorOverrides((current) => {
      const next = { ...current };
      if (value === canonicalSectorName(originalSector)) delete next[code];
      else next[code] = value;
      window.localStorage.setItem(SECTOR_OVERRIDES_KEY, JSON.stringify(next));
      return next;
    });
  }

  function removeSectorOverride(code: string) {
    setSectorOverrides((current) => {
      const next = { ...current };
      delete next[code];
      window.localStorage.setItem(SECTOR_OVERRIDES_KEY, JSON.stringify(next));
      return next;
    });
  }

  function patch(next: Partial<DiscoveryFilters>) {
    setVisibleLimit(INITIAL_ROWS);
    setFilters((f) => ({ ...f, ...next }));
  }

  const { query, gate, grades, sectors, cap, consensus, quarter, sorts } = filters;

  /**
   * 머리글 클릭. 선택한 순서가 1·2·3차 정렬 순서다. 앞서 고른 규칙은
   * 우선순위와 방향이 고정된다. 같은 열은 기본 → 오름 → 내림 → 기본으로 순환하며,
   * 기본 복귀 때도 다른 열의 정렬 규칙은 건드리지 않는다.
   */
  function toggleSort(key: SortKey) {
    if (key === "default") return patch({ sorts: [] });
    return patch({ sorts: cyclePrimarySort(sorts, key) });
  }

  function sortState(key: SortKey): { priority: number | null; dir: SortDir | null } {
    const index = sorts.findIndex((rule) => rule.key === key);
    return index < 0 ? { priority: null, dir: null } : { priority: index + 1, dir: sorts[index].dir };
  }

  const sectorOptions = useMemo(() => {
    const counts = new Map<string, number>();
    for (const r of rows) counts.set(r.sector, (counts.get(r.sector) ?? 0) + 1);
    return [...counts.entries()]
      .sort((a, b) => a[0].localeCompare(b[0], "ko"))
      .map(([value, n]) => ({ value, hint: String(n) }));
  }, [rows]);
  const sectorEditorOptions = useMemo(() => Array.from(new Set([
    ...ALL_SECTORS,
    ...rows.map((row) => row.sector),
  ])).sort((a, b) => a.localeCompare(b, "ko")), [rows]);

  const gradeOptions = useMemo(() => {
    const counts = new Map<string, number>();
    for (const r of rows) if (r.grade) counts.set(r.grade, (counts.get(r.grade) ?? 0) + 1);
    return GRADE_ORDER.map((g) => ({
      value: g,
      label: `${g}  ${GRADE_MEANING[g]}`,
      hint: String(counts.get(g) ?? 0),
      color: GRADE_COLOR[g],
    }));
  }, [rows]);

  const quarters = useMemo(
    () => [...new Set(rows.map((r) => r.quarter))].sort().reverse(),
    [rows]
  );
  const sectorPriorities = useMemo(
    () => buildSectorPriorities(rows, macroContext.preferredSectors),
    [rows, macroContext.preferredSectors]
  );
  const sectorRank = useMemo(
    () => new Map(sectorPriorities.map((row, index) => [row.sector, index])),
    [sectorPriorities]
  );
  const boardRank = useMemo(
    () => new Map((macroContext.preferredBoards ?? ["KOSPI", "KOSDAQ"]).map((board, index) => [board, index])),
    [macroContext.preferredBoards]
  );

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    // ★ 복수 선택은 Set으로 본다. 배열 includes를 행마다 돌리면 1,100행 × 30섹터다.
    const gradeSet = new Set<string>(grades);
    const sectorSet = new Set<string>(sectors);
    const favoriteSet = new Set(favorites);
    return rows
      .filter((r) => {
        if (favoriteOnly && !favoriteSet.has(r.code)) return false;
        if (needle && !r.name.toLowerCase().includes(needle) && !r.code.includes(needle))
          return false;
        if (gate === "opportunity") {
          if (r.category !== "growth" && !(r.category === "turnaround" && r.gatePassed === true)) return false;
        } else if (gate !== "all" && r.category !== gate) return false;
        // 빈 선택 = 전체다. 아무것도 안 고른 상태를 "아무것도 안 보임"으로 읽으면 안 된다.
        if (gradeSet.size > 0 && (r.grade == null || !gradeSet.has(r.grade))) return false;
        if (sectorSet.size > 0 && !sectorSet.has(r.sector)) return false;
        if (quarter !== "all" && r.quarter !== quarter) return false;
        if (consensus === "beat" && !(r.opConsensusGap != null && r.opConsensusGap >= 0)) return false;
        if (consensus === "miss" && !(r.opConsensusGap != null && r.opConsensusGap < 0)) return false;
        if (consensus === "none" && r.opConsensusGap != null) return false;
        if (cap !== "all") {
          const [lo, hi] = CAP_BOUNDS[cap];
          const v = r.marketCap ?? -1;
          if (v < lo || v >= hi) return false;
        }
        return true;
      })
      // ★★ 기본 정렬은 공식 매크로의 섹터 기회와 국면에 따라 비교축 순서를 바꾼다.
      //    PRI와 투자 점수를 합산하지 않는다(ADR 5). 사용자가 머리글을 차례로 누르면
      //    먼저 선택한 규칙을 고정한 채 다음 규칙이 동률을 푼다.
      .sort((a, b) => {
        for (const rule of sorts) {
          const av = sortValue(a, rule.key);
          const bv = sortValue(b, rule.key);
          // ★★ **결측은 방향과 무관하게 언제나 맨 뒤다**(사용자 지정 2026-08-26).
          //   오름차순에서 부호만 뒤집으면 미측정 종목이 **맨 위로 올라온다** —
          //   "가장 낮은 종목"을 찾으려고 누른 사람에게 **측정조차 안 된 종목**이
          //   1등으로 보인다. 그건 답이 아니라 빈칸이다(T25·결측은 0이 아니다).
          if (av == null && bv == null) continue;
          if (av == null) return 1;
          if (bv == null) return -1;
          const diff = rule.dir === "asc" ? av - bv : bv - av;
          if (diff) return diff;
        }
        return byDefault(
          a, b, sectorRank, macroContext.sortMode,
          boardRank
        );
      });
  }, [rows, favoriteOnly, favorites, query, gate, grades, sectors, cap, consensus, quarter, sorts, sectorRank, macroContext.sortMode, boardRank]);

  const shown = filtered.slice(0, visibleLimit);
  const select =
    "rounded border border-slate-600 bg-slate-900 px-2 py-1 text-sm text-white";
  const showTracking = gate === "opportunity" || gate === "growth" || gate === "turnaround" || gate === "all";
  const active =
    query.trim() !== "" || gate !== (favoriteOnly ? "all" : DEFAULT_FILTERS.gate) || grades.length > 0 ||
    sectors.length > 0 || cap !== "all" || consensus !== "all" || quarter !== "all";

  return (
    <div className="space-y-3">
      {!favoriteOnly && (
        <section className="overflow-hidden rounded-2xl border border-sky-700/60 bg-gradient-to-br from-slate-950 via-sky-950/35 to-indigo-950/40 shadow-[0_18px_55px_-30px_rgba(56,189,248,0.55)]">
          <header className="border-b border-sky-800/60 bg-sky-950/45 px-4 py-4 md:px-5">
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
              <div className="flex items-center gap-3">
                <h2 className="whitespace-nowrap text-[clamp(12px,3.2vw,20px)] font-black tracking-tight text-white">🌐 미국·글로벌 매크로 · 한국 증시 흐름</h2>
              </div>
              <div className="flex flex-wrap gap-2 text-[11px]">
                <span className="rounded-full border border-emerald-500/40 bg-emerald-400/10 px-3 py-1 font-bold text-emerald-200">● 자동 계산 정상</span>
                <span className="rounded-full border border-slate-600 bg-slate-900/70 px-3 py-1 text-white">🇺🇸 미국 최근 완료 거래일 {macroContext.marketDate}</span>
                <span className="rounded-full border border-slate-600 bg-slate-900/70 px-3 py-1 text-white">🇰🇷 한국 최근 완료 거래일 {macroContext.koreaMarketDate ?? "미수집"}</span>
                <span className="rounded-full border border-sky-500/60 bg-sky-900/40 px-3 py-1 font-bold text-white" title={`매일 ${constants.macro_refresh.morning_hour_kst}시(미국 마감 후)·${constants.macro_refresh.afternoon_hour_kst}시(한국 마감 후) KST 자동 갱신`}>🕘 자료 갱신 {macroContext.checkedAt}</span>
              </div>
            </div>
            {macroContext.refreshOverdue && (
              <p className="mt-3 rounded-lg border border-amber-500/40 bg-amber-400/10 px-3 py-2 text-xs font-semibold text-amber-200">⚠️ 매크로 자료 갱신이 늦어지고 있습니다(마지막 {macroContext.checkedAt}). 매일 {constants.macro_refresh.morning_hour_kst}시(미국 마감 후)·평일 {constants.macro_refresh.afternoon_hour_kst}시(한국 마감 후) KST에 갱신합니다.</p>
            )}
          </header>

          <div className="space-y-4 p-4 md:p-5">
            <div className="space-y-3">
              <article className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-4">
                <div className="mb-2 flex items-center gap-2">
                  <span className="text-xl" aria-hidden="true">🌡️</span>
                  <h3 className="font-extrabold text-emerald-200">자동 시장 요약</h3>
                </div>
                <p className="mb-2 text-xs">요약 기준 {macroContext.checkedAt} · 같은 실행의 지수·심리 지표로 규칙에 따라 만든 문장입니다. 심층 해설은 상단 분석 메뉴에서 요청할 수 있습니다.</p>
                <div className="grid gap-2 text-sm leading-6 text-white lg:grid-cols-2">{macroContext.summary.current.split("\n").filter(Boolean).map((line, index) => <p key={index}>{line}</p>)}</div>
              </article>
              <article className="rounded-xl border border-violet-500/30 bg-violet-950/20 p-4">
                <div className="mb-2 flex items-center gap-2">
                  <span className="text-xl" aria-hidden="true">🔭</span>
                  <h3 className="font-extrabold text-violet-200">앞으로 볼 변수</h3>
                </div>
                <p className="mb-3 text-xs leading-5 text-white">{macroContext.recentIssueWindow ? `${macroContext.recentIssueWindow.from} ~ ${macroContext.recentIssueWindow.through} · 지난밤 포함` : "최근 7일 · 최신 자료 갱신 대기"}<br />영향은 조건부 해석입니다. 원문 결과와 시장 반응을 함께 확인하세요.</p>
                <div className="grid gap-4 lg:grid-cols-2">{(macroContext.recentIssues ?? []).map((item) => <div key={item.url} className="border-l-2 border-violet-500/50 pl-3">
                  <a href={item.url} target="_blank" rel="noopener noreferrer" title={item.title} className="text-sm font-bold text-violet-100 underline">{item.emoji} {item.label}</a>
                  <p className="mt-0.5 text-[11px] text-white">{item.publishedAt} · {item.source} · 공식 발표 원문</p>
                  <p className="mt-1 text-xs font-semibold text-sky-200">📌 {item.fact}</p>
                  <div className="mt-1 space-y-1 text-sm leading-6 text-white">{item.marketImpact.split(/(?<=다\.)\s+/).map((line, index) => <p key={index}>↳ {line}</p>)}</div>
                  <details className="mt-1 text-[11px] text-white"><summary className="cursor-pointer">원문 제목 확인</summary>{item.title}</details>
                </div>)}</div>
                {!(macroContext.recentIssues ?? []).length && <p className="text-sm leading-6 text-white">🔎 최근 7일 내 확인된 공식 발표가 없습니다. 오래된 발표를 이번 주 이슈로 표시하지 않습니다.</p>}
                {!!macroContext.recentIssueFailures?.length && <p className="mt-2 text-xs text-amber-200">⚠️ 일부 공식 출처를 확인하지 못했습니다. <span className="inline-flex flex-wrap gap-2">{macroContext.recentIssueFailures.map((url) => <a key={url} href={url} target="_blank" rel="noopener noreferrer" className="underline">원문 직접 확인</a>)}</span></p>}
                {(macroContext.globalSectorTilts ?? []).length > 0 && <p className="mt-2 text-xs leading-5 text-violet-200">글로벌 공식 전망 반영 섹터: {(macroContext.globalSectorTilts ?? []).join(" · ")}</p>}
              </article>
            </div>

            <MacroMarketOverview context={macroContext} />

            <article className="overflow-hidden rounded-xl border border-violet-700/50 bg-violet-950/15">
              <div className="border-b border-violet-800/60 px-4 py-3">
                <h3 className="font-extrabold text-violet-100">앞으로 3개월 · 증시를 움직일 공식 일정과 대응</h3>
                <p className="mt-1 text-[11px] text-white">발표 전 예측보다 발표값·시장 반응·기업 이익 전망이 같은 방향인지 확인한다.</p>
              </div>
              {(macroContext.nextEvents ?? []).length ? <div className="overflow-x-auto"><table className="w-full min-w-[920px] text-left text-xs">
                <thead className="bg-slate-900/80 text-white"><tr><th className="px-4 py-2">일정</th><th className="px-4 py-2">볼 변수</th><th className="px-4 py-2">대응 방안</th></tr></thead>
                <tbody className="divide-y divide-slate-800">{macroContext.nextEvents?.map((item) => <tr key={`${item.date}-${item.event}`} className="align-top">
                  <td className="px-4 py-3">
                    <a href={item.url} target="_blank" rel="noopener noreferrer" title="공식 기관 문서를 새 탭에서 열기" className="font-bold text-violet-200 underline">{item.important && <span className="mr-1 text-[#f7c948]" aria-label="핵심 일정">★</span>}{item.date} · {item.event}</a>
                    <span className="mt-1 block text-[10px] text-white">{item.source} 공식 문서 · 새 탭</span>
                    <a href={`/macro/translation?source=${encodeURIComponent(item.url)}&eventDate=${encodeURIComponent(item.date)}`} target="_blank" rel="noopener noreferrer" className="mt-1 inline-block text-[10px] font-bold text-sky-300 underline">한국어 핵심 설명</a>
                  </td>
                  <td className="px-4 py-3 font-semibold text-white">{item.watch}</td>
                  <td className="px-4 py-3 leading-5 text-white">{item.response}</td>
                </tr>)}</tbody>
              </table></div> : <p className="px-4 py-4 text-sm text-white">현재 스냅샷에 향후 3개월 공식 일정이 없습니다.</p>}
            </article>

            <article className="rounded-xl border border-slate-700/80 bg-slate-950/65 p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-extrabold text-white">⚙️ 실적 갱신 자동 계산 흐름</h3>
                <span className="text-[11px] text-white">점수와 가격은 한 숫자로 합산하지 않음</span>
              </div>
              <div className="grid items-stretch gap-2 text-center text-xs font-bold sm:grid-cols-[1fr_auto_1fr_auto_1fr_auto_1fr]">
                <div className="rounded-lg border border-sky-600/50 bg-sky-950/60 px-3 py-3 text-sky-100"><span className="block text-lg">① 📡</span>미국·한국 장·공식 지표 수집</div>
                <span className="hidden self-center text-xl text-sky-400 sm:block" aria-hidden="true">→</span>
                <div className="rounded-lg border border-cyan-600/50 bg-cyan-950/50 px-3 py-3 text-cyan-100"><span className="block text-lg">② 🧭</span>매크로 국면 판정</div>
                <span className="hidden self-center text-xl text-sky-400 sm:block" aria-hidden="true">→</span>
                <div className="rounded-lg border border-indigo-600/50 bg-indigo-950/50 px-3 py-3 text-indigo-100"><span className="block text-lg">③ 🏭</span>적합 섹터·한국 시장 흐름 우선 배치</div>
                <span className="hidden self-center text-xl text-sky-400 sm:block" aria-hidden="true">→</span>
                <div className="rounded-lg border border-emerald-600/50 bg-emerald-950/50 px-3 py-3 text-emerald-100"><span className="block text-lg">④ 📈</span>실적·주가반영도·등급 재정렬</div>
              </div>
            </article>

            <article className="overflow-hidden rounded-xl border border-slate-700/80 bg-slate-950/55">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-700/80 px-4 py-3">
                <h3 className="font-extrabold text-white">📰 공식 발표 핵심 요약</h3>
                {macroContext.briefingOverdue && <span className="rounded-full bg-amber-400/10 px-2.5 py-1 text-[11px] font-semibold text-amber-200">⚠ 최신 발표일 확인 필요</span>}
              </div>
              {macroContext.briefings && macroContext.briefings.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[760px] text-left text-xs">
                    <thead className="bg-slate-900/90 text-white">
                      <tr>
                        <th className="w-[230px] px-4 py-2.5 font-bold">지표·발표일</th>
                        <th className="px-4 py-2.5 font-bold">핵심 내용과 시장 의미</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800">
                      {macroContext.briefings.map((briefing) => (
                        <tr key={briefing.url} className="align-top hover:bg-slate-900/55">
                          <td className="px-4 py-3">
                            <a href={translatedSourceUrl(briefing.url)} target="_blank" rel="noopener noreferrer" className="font-bold text-sky-300 underline decoration-sky-500/60 underline-offset-2">{briefing.title} · 한글 번역</a>
                            <span className="mt-1 block text-[11px] text-white">📅 {briefing.publishedAt}</span>
                          </td>
                          <td className="px-4 py-3 leading-5 text-white">
                            <strong className="block text-white">핵심 · {briefing.keyPoint ?? briefing.summary}</strong>
                            <span className="mt-1 block text-amber-100">시장 의미 · {briefing.marketImpact ?? briefing.summary}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="px-4 py-4 text-xs text-white">공식 발표 요약을 불러오지 못했습니다. 최신 실적과 가격 기준만 적용합니다.</p>
              )}
            </article>

            <div className="grid gap-3 lg:grid-cols-[minmax(0,1.25fr)_minmax(280px,0.75fr)]">
              <article className="rounded-xl border border-sky-700/50 bg-sky-950/25 p-4">
                <h3 className="mb-3 font-extrabold text-sky-100">🏅 매크로 적합 섹터 TOP</h3>
                {sectorPriorities.length > 0 ? (
                  <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
                    {sectorPriorities.slice(0, RANKING_CONFIG.sector_top_n).map((sector, index) => (
                      <div key={sector.sector} className="rounded-lg border border-slate-700 bg-slate-950/70 p-3 text-xs">
                        <div className="mb-2 flex items-center justify-between gap-2">
                          <strong className="text-sm text-sky-200"><span className="mr-1 text-amber-300">#{index + 1}</span>{sector.sector}</strong>
                          <span className="rounded bg-sky-400/10 px-1.5 py-0.5 text-sky-200">★/○ {sector.attractive}/{sector.candidates}</span>
                        </div>
                        <div className="grid grid-cols-3 gap-1 text-center text-white">
                          <span>점수<strong className="mt-0.5 block text-white">{fmtNum(sector.medianScore)}</strong></span>
                          <span>주가반영도<strong className="mt-0.5 block text-white">{fmtNum(sector.medianPri)}</strong></span>
                          <span>5일<strong className="mt-0.5 block text-white">{fmtPct(sector.medianRet5d)}</strong></span>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : <p className="text-xs text-white">현재 비교 가능한 적합 섹터가 없습니다.</p>}
              </article>
              <article className="rounded-xl border border-emerald-700/50 bg-emerald-950/20 p-4">
                <h3 className="font-extrabold text-emerald-200">🌱 {GATE_LABEL[gate]} 기준</h3>
                <ul className="mt-3 space-y-2 text-xs leading-5 text-white">
                  {GATE_CRITERIA[gate].map((criterion) => <li key={criterion} className="flex gap-2"><span className="text-emerald-300">◆</span><span>{criterion}</span></li>)}
                </ul>
              </article>
            </div>

            <footer className="border-t border-slate-800 pt-3 text-[11px] leading-5 text-white">
              {macroContext.items.length > 0 ? (
                <><strong className="text-white">🔗 출처 · {macroContext.source}</strong><span className="mx-2 text-white">|</span>{macroContext.items.map((item, index) => (
                  <span key={`${item.url}-${index}`}>{index > 0 && " · "}<a href={translatedSourceUrl(item.url)} target="_blank" rel="noreferrer" className="text-sky-300 underline underline-offset-2">{item.title} · 한글 번역</a></span>
                ))}</>
              ) : "공식 매크로 원문을 불러오지 못했습니다. 뉴스는 추정하지 않습니다."}
            </footer>
          </div>
        </section>
      )}

      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-700 bg-slate-950/70 p-3" aria-label="발굴 목록 필터">
        <input value={query} onChange={(e) => patch({ query: e.target.value })} placeholder="종목명 또는 코드" className={`${select} w-44 placeholder:text-white`} aria-label="종목 검색" />
        {!favoriteOnly && <select value={gate} onChange={(e) => patch({ gate: e.target.value as GateFilter })} className={select} aria-label="해당 조건의 종목"><option value="all">조건 전체</option>{(Object.keys(GATE_LABEL) as GateFilter[]).filter((k) => k !== "all").map((k) => <option key={k} value={k}>{GATE_LABEL[k]}</option>)}</select>}
        <MultiSelect label="등급" options={gradeOptions} selected={grades} onChange={(next) => patch({ grades: next as Grade[] })} widthClass="w-40" />
        <MultiSelect label="섹터" options={sectorOptions} selected={sectors} onChange={(next) => patch({ sectors: next })} widthClass="w-52" />
        <select value={cap} onChange={(e) => patch({ cap: e.target.value as CapFilter })} className={select} aria-label="시가총액">{(Object.keys(CAP_LABEL) as CapFilter[]).map((k) => <option key={k} value={k}>{CAP_LABEL[k]}</option>)}</select>
        <select value={consensus} onChange={(e) => patch({ consensus: e.target.value as ConsensusFilter })} className={select} aria-label="영업이익 컨센서스 대비"><option value="all">vs 컨센</option><option value="beat">영업이익 컨센 상회</option><option value="miss">영업이익 컨센 하회</option><option value="none">분기 컨센 없음</option></select>
        <select value={quarter} onChange={(e) => patch({ quarter: e.target.value })} className={select} aria-label="분기"><option value="all">분기 전체</option>{quarters.map((q) => <option key={q} value={q}>{q}</option>)}</select>
        {active && <button type="button" onClick={() => setFilters(favoriteOnly ? { ...DEFAULT_FILTERS, gate: "all" } : DEFAULT_FILTERS)} className="rounded border border-slate-600 px-2 py-1 text-sm text-white hover:bg-slate-800">필터 초기화</button>}
      </div>

      <p className="text-sm text-white">
        <strong className="text-white">{filtered.length.toLocaleString("ko-KR")}종목</strong>
        <span className="text-white">
          {favoriteOnly
            ? ` / 관심 종목 ${favorites.length.toLocaleString("ko-KR")}`
            : ` / 전체 ${rows.length.toLocaleString("ko-KR")}`}
        </span>
        {/* ★ 화면이 지금 무슨 순서인지 **글로도** 말한다. 화살표만으로는
            스크롤을 내린 뒤 "내가 뭘로 정렬했더라"를 알 수 없다. */}
        <span className="ml-2 text-xs text-white">
          {sorts.length === 0 ? (
            "기본 순서 적용 중"
          ) : (
            <>
              다중 정렬: {sorts.map((rule, index) => (
                <span key={rule.key}>
                  {index > 0 && <span className="text-white"> → </span>}
                  <strong className="text-sky-300">{index + 1}. {SORT_LABEL[rule.key] ?? rule.key}</strong>{" "}
                  {rule.dir === "desc" ? "내림차순" : "오름차순"}
                  <button
                    type="button"
                    onClick={() => patch({ sorts: removeSortRule(sorts, rule.key) })}
                    className="ml-1 rounded px-1 text-white hover:bg-slate-800 hover:text-white"
                    aria-label={`${SORT_LABEL[rule.key] ?? rule.key} 정렬 제거`}
                    title="이 정렬만 제거"
                  >
                    ×
                  </button>
                </span>
              ))}
              <span className="text-white"> · 미측정은 맨 뒤</span>
              <button type="button"
                      onClick={() => patch({ sorts: [] })}
                      className="ml-2 underline hover:text-white">
                기본으로
              </button>
            </>
          )}
        </span>
      </p>

      {!favoriteOnly && (
        <section className="relative overflow-hidden rounded-xl border border-amber-400/70 bg-gradient-to-r from-amber-950/75 via-yellow-900/45 to-slate-950 px-4 py-3 shadow-[0_0_30px_-12px_rgba(250,204,21,0.9)] md:px-5 md:py-4">
          <div className="pointer-events-none absolute -right-8 -top-12 h-32 w-32 rounded-full bg-amber-300/10 blur-2xl" />
          <div className="relative flex flex-col gap-3 lg:flex-row lg:items-center">
            <div className="flex shrink-0 items-center gap-3 lg:min-w-[210px]">
              <span className="text-3xl drop-shadow-[0_0_12px_rgba(250,204,21,0.7)]" aria-hidden="true">🏆</span>
              <div>
                <p className="text-[10px] font-black tracking-[0.24em] text-amber-200/75">TODAY&apos;S RANKING</p>
                <h2 className="text-2xl font-black tracking-tight text-[#f7c948] drop-shadow-[0_2px_10px_rgba(250,204,21,0.35)] md:text-3xl">기본 정렬</h2>
              </div>
            </div>
            <div className="hidden h-11 w-px bg-gradient-to-b from-transparent via-amber-300/70 to-transparent lg:block" />
            <p className="text-sm font-extrabold leading-6 text-amber-100 md:text-base">
              {macroContext.summary.recommendedSort.replace(/^.*?:\s*/, "")}
            </p>
            {sorts.length > 0 && <span className="shrink-0 rounded-full border border-amber-300/40 bg-black/20 px-3 py-1 text-[11px] font-bold text-amber-200">현재 표는 사용자 정렬 적용 중</span>}
            <button type="button" onClick={() => patch({ sorts: [] })} className="shrink-0 rounded-lg border border-amber-300/70 bg-amber-300 px-3 py-2 text-xs font-black text-white hover:bg-yellow-200">기본 순서 복원</button>
          </div>
          {/* ★ 추천 정렬(ADR53): 규칙 점수 한 열로 내림차순 정렬한다. 점수·PRI 값은 그대로다. */}
          <div className="relative mt-3 flex flex-col gap-2 border-t border-amber-300/30 pt-3 lg:flex-row lg:items-center">
            <h3 className="shrink-0 text-lg font-black text-[#f7c948] lg:min-w-[210px]">⭐ 추천 정렬</h3>
            <p className="text-xs leading-5 text-amber-100">
              {RECOMMENDATION_RULE} 각 행의 <strong>추천 점수</strong>를 누르면 순위 근거가 펼쳐진다.
            </p>
            {sorts.length === 1 && sorts[0].key === "rec" && sorts[0].dir === "desc"
              ? <span className="shrink-0 rounded-full border border-amber-300/40 bg-black/20 px-3 py-1 text-[11px] font-bold text-amber-200">추천 정렬 적용 중</span>
              : <button type="button" onClick={() => patch({ sorts: [{ key: "rec", dir: "desc" }] })}
                        className="shrink-0 rounded-lg border border-amber-300/70 bg-black/30 px-3 py-2 text-xs font-black text-amber-100 hover:bg-amber-300/20">
                  추천 정렬 적용
                </button>}
          </div>
        </section>
      )}

      {/* ★ 높이를 제한해야 머리글 sticky가 먹는다(T64). */}
      <div className="max-h-[70vh] overflow-auto rounded-lg border border-slate-700">
        <table className="w-full min-w-[1820px] border-separate border-spacing-0 text-sm">
          <thead className="sticky top-0 z-20 bg-slate-950 text-xs text-white shadow-[0_1px_0_0_rgba(148,163,184,0.55)]">
            <tr className="border-b border-slate-700 text-[11px] font-bold tracking-[0.14em] text-white">
              <th colSpan={3}
                  className="sticky left-0 z-40 w-[276px] min-w-[276px] max-w-[276px] bg-slate-900 px-1 py-1.5 text-left shadow-[5px_0_8px_-6px_rgba(148,163,184,0.8)]">
                종목 정보
              </th>
              <th colSpan={2} className="bg-slate-900 px-2 py-1.5 text-center">판정</th>
              <th colSpan={14} className="border-l border-slate-700 bg-slate-900 px-3 py-1.5 text-center">실적 · 가격</th>
              <th colSpan={showTracking ? HORIZONS.length : 1}
                  className="border-l border-indigo-700/60 bg-indigo-950/70 px-3 py-1.5 text-center text-indigo-100">
                {showTracking ? "분기실적 발표 전후 주가 변화" : "분류 근거"}
              </th>
            </tr>
            <tr>
              <th scope="col" className="sticky left-0 z-40 w-[120px] min-w-[120px] max-w-[120px] bg-slate-950 px-0.5 py-2.5 text-left font-semibold"
                  title="각 종목의 섹터를 선택하거나 새 섹터명을 직접 입력한다">
                섹터
              </th>
              <th scope="col" className="sticky left-[120px] z-40 w-[44px] min-w-[44px] max-w-[44px] bg-slate-950 px-1 py-2.5 text-center font-semibold">관심</th>
              <th scope="col" className="sticky left-[164px] z-40 w-[112px] min-w-[112px] max-w-[112px] bg-slate-950 px-2 py-2.5 text-left font-semibold shadow-[5px_0_8px_-6px_rgba(148,163,184,0.8)]">종목명</th>
              <th scope="col" className="w-[48px] min-w-[48px] max-w-[48px] bg-slate-950 px-1 py-2.5 text-center font-semibold">등급</th>
              <th scope="col" className="w-[70px] min-w-[70px] max-w-[70px] bg-slate-950 px-2 py-2.5 text-left font-semibold">분기</th>
              <SortableTh label="투자 매력도" sortKey="score" {...sortState("score")}
                          onSort={toggleSort}
                          title="산업 성장·산업 내 위치·실적·성장 스토리·PER/F.PER·ROE·FCF를 결합한 투자 점수. 현재 주가는 주가반영도와 등급에서 별도 반영" />
              <SortableTh label="추천 점수" sortKey="rec" {...sortState("rec")}
                          onSort={toggleSort} tone="text-[#f7c948]"
                          title={RECOMMENDATION_RULE} />
              {/* ★ 사용자 요청(2026-08-22): 게이트가 보는 성장률을 표에 직접 싣는다.
                  스코어만 있으면 "왜 이 점수인가"를 상세 화면에 들어가야 안다. */}
              <SortableTh label="매출 YoY" sortKey="revenueYoy" {...sortState("revenueYoy")}
                          onSort={toggleSort}
                          title="평가 분기의 매출 성장률(전년 동기 대비) — G1이 보는 값" />
              <SortableTh label="매출 QoQ" sortKey="revenueQoq" {...sortState("revenueQoq")}
                          onSort={toggleSort}
                          title="평가 분기의 매출 성장률(직전 분기 대비)" />
              <SortableTh label="영업이익 YoY" sortKey="opYoy" {...sortState("opYoy")}
                          onSort={toggleSort} tone="text-amber-200"
                          title="평가 분기의 영업이익 성장률(전년 동기 대비) — G2가 보는 값이자 기본 정렬 기준" />
              <SortableTh label="영업이익 QoQ" sortKey="opQoq" {...sortState("opQoq")}
                          onSort={toggleSort} tone="text-amber-200"
                          title="평가 분기의 영업이익 성장률(직전 분기 대비)" />
              <SortableTh label="OPM YoY" sortKey="opmYoyDelta" {...sortState("opmYoyDelta")}
                          onSort={toggleSort}
                          title="영업이익률의 전년 동기 대비 변화(%p) — G4가 보는 값" />
              <SortableTh label="주가 반영도" sortKey="pri" {...sortState("pri")}
                          onSort={toggleSort}
                          title="주가가 이 실적을 이미 아는 정도 — 낮을수록 아직 안 올랐다" />
              <SortableTh label="시총" sortKey="marketCap" {...sortState("marketCap")}
                          onSort={toggleSort} title="현재 시가총액" />
              <SortableTh label="올해 PER(예상)" sortKey="per4q" {...sortState("per4q")}
                          onSort={toggleSort} title="네이버증권 연간 기업실적분석의 올해 예상 PER" />
              <SortableTh label="내년 F.PER" sortKey="forwardPer" {...sortState("forwardPer")}
                          onSort={toggleSort} title="네이버증권 연간 기업실적분석의 내년 예상 PER" />
              <SortableTh label="올해 ROE(예상)" sortKey="roe" {...sortState("roe")}
                          onSort={toggleSort} title="네이버증권 올해 예상 ROE" />
              <SortableTh label="내년 F.ROE" sortKey="forwardRoe" {...sortState("forwardRoe")}
                          onSort={toggleSort} title="네이버증권 내년도 예상 ROE" />
              <SortableTh label="최근 5일" sortKey="ret5d" {...sortState("ret5d")}
                          onSort={toggleSort}
                          title="최근 5거래일 주가 상승률" />
              {showTracking
                ? HORIZONS.map((d) => (
                    <SortableTh
                      key={d}
                      label={d < 0 ? `전 ${Math.abs(d)}일` : d === 0 ? "당일" : `후 ${d}일`}
                      sortKey={`d${d}` as SortKey}
                      {...sortState(`d${d}` as SortKey)}
                      onSort={toggleSort}
                      tone="text-indigo-200"
                      className="bg-slate-800/80"
                      title={`실적 발표일 기준 ${horizonLabel(d)} 수익률(영업일, 절대 수익률)`}
                    />
                  ))
                : <th scope="col" className="px-3 py-2 text-left font-medium">분류 근거</th>}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.code} className="group border-t border-slate-800 hover:bg-slate-900/60">
                <td className="sticky left-0 z-10 w-[120px] min-w-[120px] max-w-[120px] whitespace-nowrap bg-slate-950 px-0.5 py-1.5 text-white group-hover:bg-slate-900"
                    title={r.industry ?? undefined}>
                  <SectorEditor
                    code={r.code}
                    name={r.name}
                    sector={r.sector}
                    process={r.sectorProcess}
                    originalSector={baseSectorByCode.get(r.code) ?? r.sector}
                    overridden={Boolean(sectorOverrides[r.code])}
                    options={sectorEditorOptions}
                    onSave={saveSectorOverride}
                    onReset={removeSectorOverride}
                  />
                </td>
                <td className="sticky left-[120px] z-10 w-[44px] min-w-[44px] max-w-[44px] bg-slate-950 px-1 py-2 text-center group-hover:bg-slate-900">
                  <button
                    type="button"
                    onClick={() => toggleFavorite(r.code)}
                    className={favorites.includes(r.code)
                      ? "text-xl leading-none text-amber-300"
                      : "text-xl leading-none text-white hover:text-amber-200"}
                    aria-label={`${r.name} ${favorites.includes(r.code) ? "관심 종목에서 제거" : "관심 종목으로 추가"}`}
                    title={favorites.includes(r.code) ? "관심 종목에서 제거" : "관심 종목으로 추가"}
                  >
                    {favorites.includes(r.code) ? "★" : "☆"}
                  </button>
                </td>
                {/* ★ 종목코드는 표시하지 않는다(사용자 요청). 검색은 코드로도 된다. */}
                <td className="sticky left-[164px] z-10 w-[112px] min-w-[112px] max-w-[112px] whitespace-nowrap bg-slate-950 px-2 py-2 shadow-[5px_0_8px_-6px_rgba(148,163,184,0.8)] group-hover:bg-slate-900">
                  <Link
                    href={`/stock/${r.code}`}
                    prefetch={false}
                    className="font-medium text-sky-300 hover:underline"
                  >
                    {r.name}
                  </Link>
                </td>
                <td className="w-[48px] min-w-[48px] max-w-[48px] px-1 py-2 text-center">
                  {r.grade ? (
                    <span className="text-base font-bold" style={{ color: GRADE_COLOR[r.grade] }}>
                      {r.grade}
                    </span>
                  ) : (
                    <span className="text-white">—</span>
                  )}
                </td>
                <td className="w-[70px] min-w-[70px] max-w-[70px] whitespace-nowrap px-2 py-2 text-white">{r.quarter}</td>
                <td className="px-3 py-2 text-right font-semibold tabular-nums text-white">
                  {fmtNum(r.score)}
                </td>
                <td className="min-w-[150px] px-3 py-2 text-right align-top tabular-nums">
                  <RecommendationCell row={r} />
                </td>
                <td className={`px-3 py-2 text-right tabular-nums ${tone(r.revenueYoy)}`}>
                  {fmtPct(r.revenueYoy)}
                </td>
                <td className={`px-3 py-2 text-right tabular-nums ${tone(r.revenueQoq)}`}>
                  {fmtPct(r.revenueQoq)}
                </td>
                <td className={`whitespace-nowrap px-3 py-2 text-right tabular-nums ${tone(r.opYoy)}`}>
                  {growthCell(r.opYoy, r.opStatusLabel)}
                </td>
                <td className={`whitespace-nowrap px-3 py-2 text-right tabular-nums ${tone(r.opQoq)}`}>
                  {fmtPct(r.opQoq)}
                </td>
                <td className={`px-3 py-2 text-right tabular-nums ${tone(r.opmYoyDelta)}`}>
                  {r.opmYoyDelta == null
                    ? "—"
                    : `${r.opmYoyDelta >= 0 ? "+" : ""}${r.opmYoyDelta.toFixed(1)}%p`}
                </td>
                <td className="px-3 py-2 text-right tabular-nums text-white">{fmtNum(r.pri)}</td>
                <td className="px-3 py-2 text-right tabular-nums text-white">{fmtCap(r.marketCap)}</td>
                <td className="px-3 py-2 text-right tabular-nums text-white">
                  {r.per4q == null ? "—" : `${r.per4q.toFixed(1)}배`}
                </td>
                <td className="px-3 py-2 text-right tabular-nums text-sky-200">
                  {r.forwardPer == null ? "—" : `${r.forwardPer.toFixed(1)}배`}
                </td>
                <td className={`px-3 py-2 text-right tabular-nums ${tone(r.roe)}`}>
                  {fmtPct(r.roe)}
                </td>
                <td className={`px-3 py-2 text-right tabular-nums ${tone(r.forwardRoe)}`}>
                  {fmtPct(r.forwardRoe)}
                </td>
                <td className={`px-3 py-2 text-right tabular-nums ${tone(r.ret5d)}`}>
                  {fmtPct(r.ret5d)}
                </td>
                {showTracking
                  ? HORIZONS.map((d) => (
                      <td key={d}
                          className={`bg-slate-900/50 px-3 py-2 text-right tabular-nums ${tone(r.excess[d])}`}>
                        {fmtPct(r.excess[d])}
                      </td>
                    ))
                  : (
                    <td className="px-3 py-2 text-xs text-white">
                      {r.gatePassed === false
                        ? r.failReasons.join(" · ") || "탈락"
                        : "판정 불가 (데이터 부족)"}
                    </td>
                  )}
              </tr>
            ))}
            {favoritesRestored && shown.length === 0 && (
              <tr>
                <td colSpan={16 + (showTracking ? HORIZONS.length : 1)}
                    className="px-3 py-8 text-center text-white">
                  {favoriteOnly
                    ? "관심 종목이 없다. 발굴 목록에서 ☆를 눌러 추가해라."
                    : "조건에 맞는 종목이 없다."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {filtered.length > shown.length && (
        <div className="flex items-center gap-3 text-sm text-white">
          <button
            type="button"
            onClick={() => setVisibleLimit((current) => current + ROW_STEP)}
            className="rounded border border-sky-600 bg-sky-950/60 px-3 py-1.5 font-semibold text-sky-100 hover:bg-sky-900/70"
          >
            다음 {Math.min(ROW_STEP, filtered.length - shown.length)}종목 더 보기
          </button>
          <span>
            {shown.length.toLocaleString("ko-KR")} / {filtered.length.toLocaleString("ko-KR")}종목 표시
          </span>
        </div>
      )}
    </div>
  );
}

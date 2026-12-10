// PRD Ref: §9 · ADR53 — 발굴 목록 '추천 정렬'(규칙 기반 정렬 키)
//
// ★ 순수 함수다. DB·네트워크를 읽지 않는다 — 입력은 page.tsx가 모아 넘긴다.
// ★ 투자 매력도(score)와 주가반영도(PRI)를 **바꾸지 않는다**(ADR 5). 세 축을 따로 돌려주고,
//   합친 값은 정렬 순서를 정하는 데만 쓴다. 화면은 축별 값과 근거 문장을 함께 보여 준다.
// ★ 임계값·가중치는 전부 `src/config/constants.py`(REC_*) → constants.json에서 온다.
// ★ 결측은 0이 아니다. 실적 지속·초기 구간의 결측 신호는 분모에서 빼고(ADR 2),
//   트리거 축만 '근거 없음 = 0'으로 측정한다(사용자 요구가 "트리거가 있는 종목을 위로"다).
import constants from "./constants.json";

const REC = constants.recommendation;

export interface RecTrigger {
  kind: string | null;
  impact: string | null;
  expected_date: string | null;
}

export interface RecInput {
  /** 평가 분기(qIndex). LLM 분석이 같은 분기인지 가르는 데 쓴다. */
  quarterIndex: number;
  /** 직전 분기 스크린의 게이트 통과 여부. 직전 분기 행이 없으면 null. */
  prevGatePassed: boolean | null;
  /** 평가 분기 영업이익 YoY(%). 흑전 등 부호 전환이면 null(성장률을 계산하지 않는다). */
  opYoy: number | null;
  /** 다음 분기 영업이익 컨센서스(원)와 그 전년 동기 실제 영업이익(원). */
  nextOpEstimate: number | null;
  nextOpYearAgo: number | null;
  /** 연간 컨센서스 수정률(%) — `price_snapshots.earnings_revision_pct`. */
  revisionPct: number | null;
  /** 최신 LLM 분석. 없으면 null. */
  analysis: {
    quarterIndex: number;
    genuine: boolean | null;
    triggers: RecTrigger[] | null;
  } | null;
  /** 최근 단일판매·공급계약 중 매출액 대비 비율이 가장 큰 것. */
  contract: { salesRatioPct: number; name: string | null; disclosedAt: string | null } | null;
  pri: number | null;
  ret3m: number | null;
  ret5d: number | null;
  /** 오늘(KST) `YYYY-MM-DD`. 트리거 예정 시기가 지났는지 판정한다. */
  today: string;
}

export interface RecResult {
  /** 0~100. 실적 지속·초기 구간 둘 다 미측정이면 null — 정렬에서 방향과 무관하게 맨 뒤(T104). */
  score: number | null;
  /** 축별 0~1. 미측정이면 null. 순서: 실적 가속 지속 · 3개월 트리거 · 초기 상승 구간. */
  axes: [number | null, number | null, number | null];
  /** 화면에 그대로 싣는 근거. 숫자와 출처가 들어간 짧은 문장. */
  reasons: string[];
}

type Signal = { points: number | null; weight: number };

/** 측정된 신호만의 가중 평균. 하나도 없으면 null. */
function weighted(signals: Signal[]): number | null {
  let earned = 0;
  let total = 0;
  for (const { points, weight } of signals) {
    if (points == null || weight <= 0) continue;
    earned += points * weight;
    total += weight;
  }
  return total > 0 ? earned / total : null;
}

function monthIndex(text: string | null | undefined): number | null {
  const match = /^(\d{4})-(\d{2})/.exec(String(text ?? ""));
  return match ? Number(match[1]) * 12 + Number(match[2]) - 1 : null;
}

function fmtPct(value: number): string {
  return `${value >= 0 ? "+" : ""}${value.toFixed(1)}%`;
}

function continuation(input: RecInput, reasons: string[]): number | null {
  const w = REC.continuation_weights;

  const prevGate = input.prevGatePassed == null ? null : input.prevGatePassed ? 1 : 0;
  if (input.prevGatePassed === true) reasons.push("직전 분기도 실적 가속(게이트 통과)");
  else if (input.prevGatePassed === false) reasons.push("직전 분기는 가속 아님(게이트 미통과)");

  // 다음 분기 컨센서스 YoY. 부호가 바뀌는 구간은 %를 계산하지 않고 상태로만 본다(CLAUDE.md).
  let nextQuarter: number | null = null;
  const est = input.nextOpEstimate;
  const base = input.nextOpYearAgo;
  if (est != null && base != null) {
    if (base <= 0) {
      nextQuarter = est > 0 ? 1 : 0;
      reasons.push(est > 0 ? "다음 분기 컨센서스 영업이익 흑자 전환 예상" : "다음 분기 컨센서스 영업이익 적자 지속 예상");
    } else {
      const growth = (est / base - 1) * 100;
      if (growth <= 0) nextQuarter = 0;
      else if (input.opYoy == null || growth >= input.opYoy) nextQuarter = 1;
      else nextQuarter = REC.next_quarter_slowing_points;
      const note = nextQuarter === 1 ? "" : nextQuarter === 0 ? " (감익)" : " (성장 둔화)";
      reasons.push(`다음 분기 컨센서스 영업이익 YoY ${fmtPct(growth)}${note}`);
    }
  }

  const revision = input.revisionPct == null ? null : input.revisionPct > 0 ? 1 : 0;
  if (input.revisionPct != null) {
    reasons.push(input.revisionPct > 0
      ? `연간 컨센서스 상향 ${fmtPct(input.revisionPct)}`
      : `연간 컨센서스 하향·정체 ${fmtPct(input.revisionPct)}`);
  }

  // LLM의 '진짜 가속' 판정은 **같은 분기** 분석만 쓴다 — 옛 분기 판정을 이번 분기에 붙이지 않는다(T40).
  const sameQuarter = input.analysis != null && input.analysis.quarterIndex === input.quarterIndex;
  const genuine = sameQuarter && input.analysis!.genuine != null ? (input.analysis!.genuine ? 1 : 0) : null;
  if (genuine === 1) reasons.push("LLM 분석: 기저효과가 아닌 실질 가속");
  else if (genuine === 0) reasons.push("LLM 분석: 실질 가속으로 보기 어려움");
  const measured = [prevGate, nextQuarter, revision, genuine].some((value) => value != null);
  if (!measured) reasons.push("실적 지속 신호 미측정(직전 분기·컨센서스·분석 없음) — 이 축은 분모에서 제외");

  return weighted([
    { points: prevGate, weight: w.prev_gate },
    { points: nextQuarter, weight: w.next_quarter_consensus },
    { points: revision, weight: w.revision },
    { points: genuine, weight: w.llm_genuine },
  ]);
}

function trigger(input: RecInput, reasons: string[]): number {
  const now = monthIndex(input.today)!;
  const excluded = new Set<string>(REC.trigger_excluded_kinds);
  const impactPoints = REC.trigger_impact_points as Record<string, number>;
  let best = 0;
  let bestEvent: string | null = null;
  for (const item of input.analysis?.triggers ?? []) {
    if (!item || excluded.has(String(item.kind ?? "").trim())) continue;
    const month = monthIndex(item.expected_date);
    // 예정 시기를 모르면 '3개월 안'이라고 확인할 수 없다 — 세지 않는다.
    if (month == null || month < now || month > now + REC.trigger_horizon_months) continue;
    const points = impactPoints[String(item.impact ?? "")] ?? 0;
    if (points > best) {
      best = points;
      bestEvent = `${item.kind ?? "트리거"}(${String(item.expected_date).slice(0, 7)}, 영향 ${item.impact})`;
    }
  }
  if (bestEvent) reasons.push(`LLM 3개월 트리거: ${bestEvent}`);

  let contractPoints = 0;
  if (input.contract) {
    for (const [minPct, points] of REC.contract_tiers) {
      if (input.contract.salesRatioPct >= minPct) { contractPoints = points; break; }
    }
    if (contractPoints > 0) {
      const when = input.contract.disclosedAt ? ` ${input.contract.disclosedAt}` : "";
      reasons.push(`공급계약 공시${when} 매출액 대비 ${input.contract.salesRatioPct.toFixed(1)}%`);
    }
  }
  const score = Math.max(best, contractPoints);
  if (score === 0) reasons.push("3개월 트리거 근거 없음(LLM 분석·최근 공급계약 미확인)");
  return score;
}

function early(input: RecInput, reasons: string[]): number | null {
  const w = REC.early_weights;
  const pri = input.pri == null ? null
    : input.pri < REC.pri_low ? 1
    : input.pri < REC.pri_high ? REC.pri_mid_points
    : 0;
  if (input.pri != null) reasons.push(`주가반영도 ${input.pri.toFixed(0)}${input.pri < REC.pri_low ? " (낮음)" : input.pri < REC.pri_high ? " (중간)" : " (높음)"}`);
  const [lo, hi] = REC.ret3m_band_pct;
  const ret3m = input.ret3m == null ? null : input.ret3m >= lo && input.ret3m <= hi ? 1 : 0;
  if (input.ret3m != null) reasons.push(`3개월 수익률 ${fmtPct(input.ret3m)}${ret3m ? "" : " (초기 구간 밖)"}`);
  const ret5d = input.ret5d == null ? null : input.ret5d <= REC.ret5d_max_pct ? 1 : 0;
  if (input.ret5d != null && input.ret5d > REC.ret5d_max_pct) reasons.push(`최근 5일 ${fmtPct(input.ret5d)} 단기 과열`);
  return weighted([
    { points: pri, weight: w.pri },
    { points: ret3m, weight: w.ret_3m },
    { points: ret5d, weight: w.ret_5d },
  ]);
}

/**
 * 손계산 대조(constants 기본값 기준):
 *  - 직전 게이트 통과(1)·다음 분기 컨센 YoY +50% ≥ 이번 +30%(1)·상향(1)·LLM 없음(제외)
 *    → 실적 지속 3/3 = 1.0
 *  - LLM 없음·공급계약 매출 대비 12% → 트리거 1.0
 *  - PRI 35(1×2)·3개월 +10%(1×1)·5일 +3%(1×1) → 초기 구간 4/4 = 1.0
 *  → (40×1 + 30×1 + 30×1) / 100 × 100 = 100
 *  - 같은 종목이 공급계약 없음 → 트리거 0 → (40 + 0 + 30) / 100 × 100 = 70
 *  - 실적 지속 미측정(전부 결측)이면 → (30×0 + 30×1) / 60 × 100 = 50
 */
export function recommend(input: RecInput): RecResult {
  const reasons: string[] = [];
  const axisContinuation = continuation(input, reasons);
  const axisTrigger = trigger(input, reasons);
  const axisEarly = early(input, reasons);
  const weights = REC.axis_weights;
  const score = axisContinuation == null && axisEarly == null
    ? null
    : (() => {
        const parts: Signal[] = [
          { points: axisContinuation, weight: weights.continuation },
          { points: axisTrigger, weight: weights.trigger },
          { points: axisEarly, weight: weights.early },
        ];
        const value = weighted(parts);
        return value == null ? null : Math.round(value * 1000) / 10;
      })();
  return { score, axes: [axisContinuation, axisTrigger, axisEarly], reasons };
}

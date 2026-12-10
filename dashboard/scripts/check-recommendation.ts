// PRD Ref: §9 · ADR53 — 추천 정렬 손계산 대조. 실행: cd dashboard && npx jiti scripts/check-recommendation.ts
import { recommend, type RecInput } from "../lib/recommendation";
const base: RecInput = { quarterIndex: 8107, prevGatePassed: true, opYoy: 30, nextOpEstimate: 150, nextOpYearAgo: 100,
  revisionPct: 5, analysis: null, contract: { salesRatioPct: 12, name: "x", disclosedAt: "2026-12-01" },
  pri: 35, ret3m: 10, ret5d: 3, today: "2026-12-10" };
const cases: [string, RecInput, number | null][] = [
  ["all full", base, 100],
  ["no contract", { ...base, contract: null }, 70],
  ["continuation unmeasured", { ...base, prevGatePassed: null, nextOpEstimate: null, revisionPct: null, contract: null }, 50],
  ["slowing next q (+20 < +30) → cont (1+0.5+1)/3", { ...base, nextOpEstimate: 120 }, Math.round((40*(2.5/3)+30+30)*10)/10],
  ["passed trigger month ignored", { ...base, contract: null, analysis: { quarterIndex: 8107, genuine: null, triggers: [{ kind: "수주", impact: "high", expected_date: "2026-11" }] } }, 70],
  ["earnings kind excluded", { ...base, contract: null, analysis: { quarterIndex: 8107, genuine: null, triggers: [{ kind: "실적확인", impact: "high", expected_date: "2027-01" }] } }, 70],
  ["medium trigger in horizon", { ...base, contract: null, analysis: { quarterIndex: 8107, genuine: null, triggers: [{ kind: "수주", impact: "medium", expected_date: "2027-02" }] } }, 88],
  ["beyond horizon (2027-04)", { ...base, contract: null, analysis: { quarterIndex: 8107, genuine: null, triggers: [{ kind: "수주", impact: "high", expected_date: "2027-04" }] } }, 70],
  ["nothing measurable", { ...base, prevGatePassed: null, nextOpEstimate: null, revisionPct: null, pri: null, ret3m: null, ret5d: null }, null],
  ["PRI high + 5d overheat → early (0*2+1+0)/4", { ...base, pri: 80, ret5d: 20 }, Math.round((40+30+30*0.25)*10)/10],
];
let bad = 0;
for (const [name, input, want] of cases) {
  const got = recommend(input).score;
  const ok = got === want; if (!ok) bad++;
  console.log(ok ? "OK " : "BAD", name, "got", got, "want", want);
}
console.log(recommend({ ...base, prevGatePassed: false, revisionPct: -3 }).reasons.join(" / "));
process.exit(bad ? 1 : 0);

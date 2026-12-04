// PRD Ref: §7/9 · ADR50
import { NextRequest, NextResponse } from "next/server";
import { analysisAdmin, analysisAuthorized, analysisKey } from "@/lib/pro-analysis-server";
import constants from "@/lib/constants.json";
export const dynamic = "force-dynamic";
export const runtime = "nodejs";
const reportKinds = new Set(["market", "strategy"]);
const retired = () => NextResponse.json({status: "retired", message: "기업·산업 분석 접수가 종료되었습니다."}, {status: 410});

export async function GET(request: NextRequest) {
  if (!analysisAuthorized(request)) return NextResponse.json({status: "forbidden", message: "분석 암호를 입력해 주세요."}, {status: 403});
  const q = request.nextUrl.searchParams;
  const kind = q.get("kind") ?? "company";
  if (!reportKinds.has(kind)) return retired();
  const admin = analysisAdmin();
  if (!admin) return NextResponse.json({status: "unavailable"}, {status: 503});
  const key = analysisKey(kind, q.get("target") ?? "");
  const {data, error} = await admin.from("pro_analysis_jobs").select("status,error,requested_at,claimed_at,completed_at,result").eq("request_key", key).limit(1);
  if (error) return NextResponse.json({status: "unavailable", message: "분석 큐 연결을 확인해 주세요."}, {status: 503});
  return NextResponse.json(data?.[0] ?? {status: "idle"});
}
export async function POST(request: NextRequest) {
  if (!analysisAuthorized(request)) return NextResponse.json({status: "forbidden", message: "분석 암호를 입력해 주세요."}, {status: 403});
  const body = await request.json().catch(() => ({}));
  const kind = body?.kind ?? "company", target = String(body?.target ?? "").trim();
  if (!reportKinds.has(kind) || body?.historical) return retired();
  if (!target || target.length > 100)
    return NextResponse.json({status: "invalid", message: "분석 대상을 확인해 주세요."}, {status: 400});
  const admin = analysisAdmin();
  if (!admin) return NextResponse.json({status: "unavailable"}, {status: 503});
  const {data, error} = await admin.rpc("pro_enqueue_analysis", {p_request: {
    request_key: analysisKey(kind, target), kind, target,
    historical: false, force_analysis: body.force === true, daily_limit: constants.pro_analysis.daily_limit,
  }});
  if (error) return NextResponse.json({status: "unavailable", message: "분석 큐 접수에 실패했습니다.", queued: 0}, {status: 503});
  return NextResponse.json({...data, queued: 1}, {status: 202});
}

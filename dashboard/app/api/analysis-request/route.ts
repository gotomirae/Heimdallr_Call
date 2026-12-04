// PRD Ref: §7/9 · ADR51
import { NextResponse } from "next/server";

export function GET() {
  return NextResponse.json({status: "retired", message: "기업 분석 접수가 종료되었습니다."}, {status: 410});
}

export const POST = GET;

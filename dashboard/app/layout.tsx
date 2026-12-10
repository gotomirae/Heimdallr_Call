import type { Metadata } from "next";
import Link from "next/link";
import AutoRefresh from "@/components/AutoRefresh";
import ProAnalysisPanel from "@/components/ProAnalysisPanel";
import FastNav from "@/components/FastNav";
import TableHeaders from "@/components/TableHeaders";
import constants from "@/lib/constants.json";
import "./globals.css";

// ★ Supabase가 서울(ap-northeast-2)에 있다. 함수가 기본 리전(iad1, 미국 동부)에서 돌면
//   DB 왕복마다 태평양을 건너 한 화면이 수십 번 ×180ms를 기다린다(T311). vercel.json과 함께 고정한다.
export const preferredRegion = "icn1";

export const metadata: Metadata = {
  title: "Heimdallr Call",
  description: "분기실적 가속 · 주가 미반영 종목 발굴",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ko">
      <body>
        <header className="sticky top-0 z-50 border-b border-slate-800 bg-slate-900">
          <div className="mx-auto flex max-w-7xl items-center gap-6 px-4 py-3">
            <Link href="/" className="text-lg font-semibold">
              🛡️ Heimdallr Call
            </Link>
            <FastNav />
          </div>
        </header>
        <AutoRefresh seconds={constants.dashboard_refresh_seconds} />
        <main className="mx-auto max-w-7xl px-4 py-6"><ProAnalysisPanel />{children}</main>
        <TableHeaders />
      </body>
    </html>
  );
}

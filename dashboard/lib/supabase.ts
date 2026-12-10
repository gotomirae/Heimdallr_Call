// PRD Ref: §9.2 (방어 코드) · traps.md T7, T40
// 대시보드는 anon key + RLS(읽기 전용)로 Supabase를 직접 조회한다.
import { createClient } from "@supabase/supabase-js";
import constants from "./constants.json";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

if (!url || !anonKey) {
  throw new Error(
    "NEXT_PUBLIC_SUPABASE_URL / NEXT_PUBLIC_SUPABASE_ANON_KEY가 없다. " +
      "dashboard/.env.local을 확인하라."
  );
}

/**
 * ★★ `cache: "no-store"`를 **반드시** 준다 (T59).
 *
 * `export const dynamic = "force-dynamic"`는 **페이지 렌더를 매번 다시 할 뿐**,
 * 그 안에서 supabase-js가 부르는 `fetch`까지 막아 주지는 않는다. Next는 그 응답을
 * `.next/cache/fetch-cache`에 **디스크로 남기고**, Vercel은 그 캐시를 배포 사이에
 * 복원한다 — 그래서 화면이 며칠 전 숫자를 계속 보여준다.
 *
 * 실측(2026-08-17): 게이트를 고쳐 DB가 발송대상 67이 된 뒤에도
 *   로컬 `next start`  → 80 (`.next/cache/fetch-cache`에 08-15자 파일 44개)
 *   배포 사이트        → 80 (`X-Vercel-Cache: MISS`인데도)
 *   fetch-cache 삭제 후 → 67 ✓
 * **에러도 경고도 없고 숫자만 틀린다.** HTTP 200에 화면도 멀쩡해서 알아채기 어렵다.
 */
export const NO_STORE_OPTIONS = {
  global: {
    fetch: (input: RequestInfo | URL, init?: RequestInit) =>
      fetch(input, { ...init, cache: "no-store" as RequestCache }),
  },
};

export const supabase = createClient(url, anonKey, NO_STORE_OPTIONS);

/** PostgREST가 한 번에 1,000행만 주는 한계(T7)를 넘기 위한 페이지 크기. */
const PAGE_SIZE = 1000;

/** `42703` = 컬럼 없음. 스키마 마이그레이션 적용 전 구간에서 난다. */
const UNDEFINED_COLUMN = "42703";

/**
 * 서버 렌더 한 번이 여러 PostgREST 조회를 병렬로 수행하므로, 짧은 DB 연결 흔들림 하나가
 * 페이지 전체 500으로 번지지 않게 한다. 영구적인 4xx·스키마 오류는 즉시 올린다.
 */
const READ_RETRY_DELAYS_MS = constants.dashboard_db_retry_delays_ms;
const TRANSIENT_POSTGREST_CODES = new Set([
  "PGRST000", "PGRST001", "PGRST002", "PGRST003",
  "53300", "57014",
]);
const TRANSIENT_HTTP_STATUSES = new Set([408, 425, 429, 500, 502, 503, 504]);

type ReadError = { code?: string; message?: string };
type ReadResult = {
  data: unknown;
  error: ReadError | null;
  status?: number;
};

function isTransientReadError(error: ReadError | null, status?: number): boolean {
  if (!error) return false;
  if (status != null && TRANSIENT_HTTP_STATUSES.has(status)) return true;
  const code = String(error.code ?? "").toUpperCase();
  if (code.startsWith("08") || TRANSIENT_POSTGREST_CODES.has(code)) return true;
  return /timeout|timed out|connection|fetch failed|network|socket|too many clients/i.test(
    String(error.message ?? "")
  );
}

function isTransientThrownError(error: unknown): boolean {
  if (!(error instanceof Error)) return false;
  return error.name === "TypeError" ||
    /timeout|timed out|connection|fetch failed|network|socket/i.test(error.message);
}

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function readWithTransientRetry<T extends ReadResult>(
  run: () => PromiseLike<T>,
  label: string
): Promise<T> {
  for (let attempt = 0; ; attempt += 1) {
    try {
      const result = await run();
      if (!isTransientReadError(result.error, result.status) || attempt >= READ_RETRY_DELAYS_MS.length) {
        return result;
      }
      console.warn(
        `[dashboard-db] ${label} 일시 오류, 재시도 ${attempt + 1}/${READ_RETRY_DELAYS_MS.length}`,
        result.error?.code ?? result.status ?? "network"
      );
    } catch (error) {
      if (!isTransientThrownError(error) || attempt >= READ_RETRY_DELAYS_MS.length) throw error;
      console.warn(
        `[dashboard-db] ${label} 연결 예외, 재시도 ${attempt + 1}/${READ_RETRY_DELAYS_MS.length}`
      );
    }
    // 동시에 실패한 서버리스 인스턴스가 같은 순간에 다시 몰리지 않도록 작은 지터를 둔다.
    await wait(READ_RETRY_DELAYS_MS[attempt] + Math.floor(Math.random() * 50));
  }
}

/**
 * 에러 메시지에서 없는 컬럼 이름을 뽑는다.
 * PostgREST 메시지 예: `column screen_results.updated_at does not exist`
 */
export function parseMissingColumn(message: string | undefined): string | null {
  if (!message) return null;
  const match = message.match(/column\s+(?:[\w.]+\.)?["']?([\w]+)["']?\s+does not exist/i);
  return match ? match[1] : null;
}

/**
 * 누락 컬럼을 하나씩 걷어내며 재조회한다.
 *
 * ★ PostgREST는 **한 번에 하나씩만** 알려준다. 그래서 한 번 폴백하고 마는 패턴으로는
 *   컬럼이 둘 이상 빠졌을 때 여전히 500이 난다 — 반드시 루프여야 한다(PRD §9.2).
 * ★ DDL은 REST로 실행할 수 없어 사람이 SQL Editor에 적용하기 전까지 공백이 생긴다.
 *   그 사이 새 컬럼 하나 때문에 이미 잘 돌던 화면이 통째로 죽으면 안 된다.
 *
 * 걷어낸 컬럼 이름을 `dropped`로 돌려주므로, 화면에서 "이 값은 아직 없다"를 밝힐 수 있다.
 */
export async function selectWithOptionalColumns<T>(
  table: string,
  columns: string[],
  build: (query: ReturnType<typeof supabase.from>, cols: string) => PromiseLike<{
    data: unknown;
    error: { code?: string; message?: string } | null;
  }>
): Promise<{ rows: T[]; dropped: string[] }> {
  let remaining = [...columns];
  const dropped: string[] = [];

  // 컬럼 수만큼만 돌면 반드시 끝난다 — 무한 루프 방지.
  for (let attempt = 0; attempt <= columns.length; attempt += 1) {
    const { data, error } = await readWithTransientRetry(
      () => build(supabase.from(table), remaining.join(",")),
      `${table} optional-select`
    );
    if (!error) {
      return { rows: (data as T[]) ?? [], dropped };
    }
    if (error.code !== UNDEFINED_COLUMN) throw error;

    const missing = parseMissingColumn(error.message);
    // 어떤 컬럼인지 못 읽으면 더 시도해봐야 같은 실패다.
    if (!missing || !remaining.includes(missing)) throw error;

    remaining = remaining.filter((c) => c !== missing);
    dropped.push(missing);
    if (remaining.length === 0) return { rows: [], dropped };
  }
  return { rows: [], dropped };
}

/**
 * range() 페이징으로 전 행을 읽는다.
 *
 * ★ `.limit(5000)`을 줘도 1,000행만 온다(T7). 잘려나가는 건 정렬 하위 —
 *   시총으로 정렬하면 소형주가 사라지는데, 이 시스템의 발굴 대상이 정확히 그 구간이다.
 *   실측: 같은 테이블이 limit(5000) → 1,000행 / 페이징 → 1,322행.
 */
export async function selectAll<T>(
  table: string,
  columns: string,
  refine?: (q: any) => any,
  options: { order?: string[] } = {}
): Promise<T[]> {
  if (options.order?.length) return selectAllParallel<T>(table, columns, options.order, refine);
  const out: T[] = [];
  for (let offset = 0; ; offset += PAGE_SIZE) {
    let query: any = supabase.from(table).select(columns);
    if (refine) query = refine(query);
    const { data, error } = await readWithTransientRetry(
      () => query.range(offset, offset + PAGE_SIZE - 1),
      `${table} range ${offset}-${offset + PAGE_SIZE - 1}`
    );
    if (error) throw error;
    const chunk = (data as T[]) ?? [];
    out.push(...chunk);
    if (chunk.length < PAGE_SIZE) break;
  }
  return out;
}

/**
 * 전수 페이징을 **병렬로** 읽는다 (T313).
 *
 * ★ 순차 페이징은 페이지 수만큼 DB 왕복이 줄을 선다. 컨센서스 이력처럼 매일 1,000행씩
 *   늘어나는 테이블은 한 화면이 30번 넘게 왕복했고, 그 수가 **날마다 하나씩 늘었다.**
 * ★ 병렬 offset 페이징은 **전순서(total order)** 가 있어야 행이 겹치거나 빠지지 않는다.
 *   그래서 호출자가 유일키 정렬(`order`)을 명시해야만 이 경로를 쓴다 — 정렬이 없으면
 *   Postgres는 요청마다 다른 순서를 줄 수 있고, 그 실패는 에러 없이 행 몇 개가 사라지는 것이다.
 * ★ 첫 페이지의 exact count로 나머지를 동시에 요청하고, 그 사이 행이 늘었으면(마지막
 *   페이지가 꽉 찼으면) 짧은 페이지가 나올 때까지 순차로 이어 읽는다 — 1,000행 절단(T7) 방지.
 */
async function selectAllParallel<T>(
  table: string,
  columns: string,
  order: string[],
  refine?: (q: any) => any
): Promise<T[]> {
  const page = (offset: number, count = false) => {
    let query: any = supabase.from(table).select(columns, count ? { count: "exact" } : undefined);
    if (refine) query = refine(query);
    for (const column of order) query = query.order(column, { ascending: true });
    return readWithTransientRetry(
      () => query.range(offset, offset + PAGE_SIZE - 1),
      `${table} range ${offset}-${offset + PAGE_SIZE - 1}`
    ) as Promise<ReadResult & { count?: number | null }>;
  };
  const first = await page(0, true);
  if (first.error) throw first.error;
  const pages: T[][] = [(first.data as T[]) ?? []];
  const total = first.count ?? null;
  const offsets: number[] = [];
  if (total != null) {
    for (let offset = PAGE_SIZE; offset < total; offset += PAGE_SIZE) offsets.push(offset);
  }
  const parallel = Math.max(1, constants.dashboard_parallel_pages);
  for (let start = 0; start < offsets.length; start += parallel) {
    const results = await Promise.all(offsets.slice(start, start + parallel).map((offset) => page(offset)));
    for (const result of results) {
      if (result.error) throw result.error;
      pages.push((result.data as T[]) ?? []);
    }
  }
  // count를 못 받았거나 읽는 사이 행이 늘었으면 짧은 페이지가 나올 때까지 이어 읽는다.
  let offset = PAGE_SIZE * pages.length;
  while (pages[pages.length - 1].length === PAGE_SIZE) {
    const result = await page(offset);
    if (result.error) throw result.error;
    pages.push((result.data as T[]) ?? []);
    offset += PAGE_SIZE;
  }
  return pages.flat();
}

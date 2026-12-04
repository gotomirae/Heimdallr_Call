# PRD Ref: §7, §9, §10 · ADR50
"""시장·전략 보고서 전용 Pro 큐."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from src.db.supabase_client import get_client, service_error_code
from src.llm.subscription import SubscriptionWait, execute, read_json, write_json, single_worker, STATE

REPORT_KINDS = {"market", "strategy"}

REPORT_SCHEMA = {"type": "object", "properties": {
    "title": {"type": "string"}, "report": {"type": "string"},
    "sources": {"type": "array", "items": {"type": "string"}},
    "limitations": {"type": "array", "items": {"type": "string"}}},
    "required": ["title", "report", "sources", "limitations"], "additionalProperties": False}


def report(job: dict) -> dict:
    if job["kind"] not in REPORT_KINDS:
        raise ValueError("ANALYSIS_RETIRED")
    root = Path(__file__).resolve().parents[2]
    macro = json.loads((root / "dashboard/lib/macro-daily.json").read_text(encoding="utf-8"))
    inputs = {"kind": job["kind"], "target": job["target"], "macro": macro}
    if job["kind"] == "strategy":
        inputs["existing_strategy"] = json.loads((root / "dashboard/lib/season-strategies.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(json.dumps(inputs, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    key = f"{job['request_key']}:{digest}" + (f":{job['requested_at']}" if job.get("force_analysis") else "")
    prompt = ("한국 분기실적 기반 발굴을 위한 분석이다. 원자료 기준일/실제·예상/단위를 구분하고 "
              "미확보를 표시하라. 투자 반대논거·검증조건을 포함하고 자료에 없는 수치를 추측하지 말라. "
              "공개 1차 출처를 직접 열람한 경우만 sources에 기록하라. JSON report는 한국어 Markdown이다.\n"
              + json.dumps(inputs, ensure_ascii=False))
    draft = execute(prompt, REPORT_SCHEMA, key=key, phase="draft")
    result = execute(prompt + "\n다음 초안의 출처·수치·반대논거를 검수하고 전체 최종본을 반환하라.\n"
                     + json.dumps(draft, ensure_ascii=False), REPORT_SCHEMA, key=key, phase="review")
    if not isinstance(result.get("report"), str) or not result["report"].strip():
        raise ValueError("PRO_REPORT_EMPTY")
    return {**result, "evidence_hash": digest}


def run_once() -> dict:
    try:
        with single_worker(STATE / "queue-lock"):
            return _run_once()
    except SubscriptionWait as exc:
        return {"status": "deferred", "model_calls": 0, "error": str(exc), "retry_after": exc.retry_at}


def _run_once() -> dict:
    db = get_client()
    now = datetime.now(timezone.utc)
    # Paginate: deferred work cannot hide current requests behind PostgREST's first 1000 rows.
    from src.db.supabase_client import select_all
    jobs = [row for status in ("pending", "deferred")
            for row in select_all("pro_analysis_jobs", "*", filters={"status": status}, order="requested_at")]
    # Only recover jobs this machine claimed. CLI PID tickets independently block live orphans.
    for row in select_all("pro_analysis_jobs", "*", filters={"status": "working"}, order="requested_at"):
        ticket = read_json(STATE / "jobs" / f"{row['id']}-claim.json")
        if ticket.get("requested_at") == row["requested_at"]:
            jobs.append(row)
    jobs = [j for j in jobs if j["kind"] in REPORT_KINDS and (
        not j.get("retry_after") or datetime.fromisoformat(j["retry_after"]) <= now
    )]
    jobs.sort(key=lambda j: j["requested_at"])
    if not jobs:
        return {"status": "idle", "model_calls": 0}
    quota = read_json(STATE / "usage-wait.json")
    if quota.get("retry_at") and datetime.fromisoformat(quota["retry_at"]) > now:
        return {"status": "deferred", "model_calls": 0, "retry_after": quota["retry_at"]}
    job = jobs[0]
    write_json(STATE / "jobs" / f"{job['id']}-claim.json", {"requested_at": job["requested_at"]})
    claimed = db.table("pro_analysis_jobs").update({"status": "working", "claimed_at": now.isoformat()}).eq("id", job["id"]).eq("status", job["status"]).execute().data
    if not claimed:
        return {"status": "busy", "model_calls": 0}
    try:
        # Delivery retry never reruns completed model work.
        checkpoint = STATE / "jobs" / f"{job['id']}.json"
        previous = read_json(checkpoint)
        result = previous.get("result") if previous.get("requested_at") == job["requested_at"] else None
        result = result or report(job)
        write_json(checkpoint, {"requested_at": job["requested_at"], "result": result})
        update = {"status": "completed", "result": result, "evidence_hash": result["evidence_hash"],
                  "completed_at": datetime.now(timezone.utc).isoformat(), "error": None, "retry_after": None}
    except SubscriptionWait as exc:
        update = {"status": "deferred", "error": str(exc), "retry_after": exc.retry_at}
    except Exception as exc:
        update = {"status": "failed", "error": service_error_code(exc)}
    changed = db.table("pro_analysis_jobs").update(update).eq("id", job["id"]).eq("status", "working").execute().data
    if not changed:
        raise RuntimeError("PRO_JOB_STATE_CHANGED")
    return {"id": job["id"], **update}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        print(json.dumps({"jobs": len(get_client().table("pro_analysis_jobs").select("id").range(0, 0).execute().data or []), "model_calls": 0}))
    else:
        print(json.dumps(run_once(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

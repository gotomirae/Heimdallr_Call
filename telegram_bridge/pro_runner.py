# PRD Ref: §7/9/10 · ADR51
"""로컬 시장·전략 보고서 실행기."""
from datetime import datetime, timezone
import json

from src.analysis.pro_worker import run_once as dashboard
from src.db.supabase_client import service_error_code
from src.llm.subscription import STATE, SubscriptionWait, single_worker, write_json


def run_once() -> dict:
    try:
        with single_worker(STATE / "runner-lock"):
            return dashboard()
    except SubscriptionWait as exc:
        return {"status": "deferred", "error": str(exc), "retry_after": exc.retry_at}


if __name__ == "__main__":
    try:
        result = run_once()
    except Exception as exc:
        result = {"status": "error", "error": service_error_code(exc)}
    write_json(STATE / "worker.json", {"checked_at": datetime.now(timezone.utc).isoformat(), **result})
    print(json.dumps(result, ensure_ascii=False))

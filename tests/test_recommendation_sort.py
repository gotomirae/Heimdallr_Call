# PRD Ref: §9 · ADR53 — 발굴 목록 '추천 정렬'
"""추천 정렬은 규칙 점수로 **순서만** 정한다. 투자 매력도·PRI 값은 바꾸지 않는다(ADR 5)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.config import constants
from src.config.export_constants import build

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
REC_TS = (DASH / "lib/recommendation.ts").read_text(encoding="utf-8")
TABLE = (DASH / "components/DiscoveryTable.tsx").read_text(encoding="utf-8")
PAGE = (DASH / "app/page.tsx").read_text(encoding="utf-8")


def test_weights_live_only_in_constants_and_are_exported():
    exported = json.loads((DASH / "lib/constants.json").read_text(encoding="utf-8"))["recommendation"]
    assert exported == json.loads(json.dumps(build()["recommendation"]))
    assert exported["axis_weights"] == constants.REC_AXIS_WEIGHTS
    assert sum(constants.REC_AXIS_WEIGHTS.values()) == 100
    # 임계값을 TS에 박지 않는다 — 전부 constants.json(REC)에서 읽는다.
    assert "const REC = constants.recommendation;" in REC_TS
    for key in ("pri_low", "pri_high", "ret3m_band_pct", "ret5d_max_pct", "contract_tiers",
                "trigger_horizon_months", "trigger_impact_points", "trigger_excluded_kinds"):
        assert f"REC.{key}" in REC_TS, key


def test_score_and_pri_are_not_overwritten():
    # 추천 점수는 별도 칸(recScore)이다. score·pri를 다시 계산하거나 덮어쓰지 않는다.
    assert "recScore: rec.score" in PAGE
    assert "score: s.score_final ?? s.score_flash" in PAGE and "pri: s.pri" in PAGE
    assert 'case "rec": return r.recScore;' in TABLE


def test_ui_states_rule_not_advice_and_shows_reasons():
    assert "매수 권유가 아니다" in TABLE
    assert "RecommendationCell" in TABLE and "recReasons" in TABLE
    assert 'patch({ sorts: [{ key: "rec", dir: "desc" }] })' in TABLE


@pytest.mark.skipif(shutil.which("npx") is None or not (DASH / "node_modules/jiti").exists(),
                    reason="node/jiti 없음 — 대시보드 의존성 설치 후 실행")
def test_hand_computed_cases():
    result = subprocess.run([shutil.which("npx"), "jiti", "scripts/check-recommendation.ts"], cwd=DASH,
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "BAD" not in result.stdout

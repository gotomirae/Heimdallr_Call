# PRD Ref: §9 /settings · CLAUDE.md 코딩 컨벤션
"""임계값을 대시보드가 읽을 JSON으로 내보낸다.

    python -m src.config.export_constants

★★ **임계값은 `constants.py` 한 곳에만 있어야 한다.**
   대시보드는 TypeScript라 파이썬 상수를 직접 못 읽는데, 그렇다고 TS에 다시 적으면
   두 곳이 조용히 어긋난다 — 참고 프로젝트에서 딥분석 문턱이 3곳에 흩어져
   실제로 겪은 사고다. 그래서 **생성물**로 만들고 손으로 고치지 않는다.

★ 생성물이 낡는 것도 같은 종류의 사고라 `tests/test_constants_export.py`가
  파일이 현재 상수와 일치하는지 검사한다.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.config import constants
from src.universe.sector_map import (
    DISTRIBUTION_INDUSTRY_WORDS,
    DISTRIBUTION_OVERRIDE_EXCLUDED,
    DISTRIBUTION_SECTOR,
    INDUSTRY_ONLY_KEYWORDS,
    SECTOR_ALIASES,
    SECTOR_EXCLUDES,
    SECTOR_ETF_THEMES,
    SECTOR_RULES,
    SEMICONDUCTOR_BACK_PROCESS_KEYWORDS,
    SEMICONDUCTOR_BACK_PROCESS_OVERRIDES,
    SEMICONDUCTOR_CONTEXT,
    SEMICONDUCTOR_EQUIPMENT_STANDALONE,
    SEMICONDUCTOR_FRONT_PROCESS_KEYWORDS,
    SEMICONDUCTOR_SPECIFIC_ORDER,
    UNKNOWN_SECTOR,
)
from src.utils.console import enable_utf8_stdout

OUTPUT = Path(__file__).resolve().parents[2] / "dashboard" / "lib" / "constants.json"


def build() -> dict:
    """대시보드가 보여줄 임계값만 추린다. 전부 내보내면 무엇이 중요한지 흐려진다."""
    return {
        "pro_analysis": {"model": constants.CODEX_ANALYSIS_MODEL, "history_max_items": constants.ANALYSIS_HISTORY_MAX_ITEMS,
                         "daily_limit": constants.ANALYSIS_REQUEST_DAILY_LIMIT},
        "indicator_details": {"history_years": constants.INDICATOR_DETAIL_HISTORY_YEARS,
                              "concurrency": constants.INDICATOR_DETAIL_CONCURRENCY,
                              "page_size": constants.POSTGREST_PAGE_SIZE},
        "_generated_by": "python -m src.config.export_constants",
        "_warning": "손으로 고치지 마라. src/config/constants.py가 유일한 출처다.",
        "dashboard_refresh_seconds": constants.DASHBOARD_REFRESH_SECONDS,
        "strategy": {"months": list(constants.STRATEGY_MONTHS),
            "first_week_days": constants.STRATEGY_FIRST_WEEK_DAYS,
            "flow_sessions": constants.STRATEGY_FLOW_SESSIONS,
            "catalyst_months": constants.STRATEGY_CATALYST_MONTHS},
        "pri_rule_version": constants.PRI_RULE_VERSION,
        "pri_review_min_rows": constants.PRI_REVIEW_MIN_ROWS,
        "pri_review_min_quarters": constants.PRI_REVIEW_MIN_QUARTERS,
        "dashboard_db_retry_delays_ms": list(constants.DASHBOARD_DB_RETRY_DELAYS_MS),
        "dashboard_price_fallback_query_codes": constants.DASHBOARD_PRICE_FALLBACK_QUERY_CODES,
        "dashboard_parallel_pages": constants.DASHBOARD_PARALLEL_PAGES,
        "dashboard_consensus_window_hours": constants.DASHBOARD_CONSENSUS_WINDOW_HOURS,
        "dashboard_price_newest_lookback_days": constants.DASHBOARD_PRICE_NEWEST_LOOKBACK_DAYS,
        "macro_refresh": {"morning_hour_kst": constants.MACRO_MORNING_HOUR_KST,
                          "afternoon_hour_kst": constants.INDICATORS_HOUR_KST,
                          "grace_hours": constants.MACRO_REFRESH_GRACE_HOURS},
        "discovery_initial_rows": constants.DISCOVERY_INITIAL_ROWS,
        "discovery_row_step": constants.DISCOVERY_ROW_STEP,
        "recommendation": {
            "axis_weights": constants.REC_AXIS_WEIGHTS,
            "continuation_weights": constants.REC_CONTINUATION_WEIGHTS,
            "next_quarter_slowing_points": constants.REC_NEXT_QUARTER_SLOWING_POINTS,
            "trigger_horizon_months": constants.REC_TRIGGER_HORIZON_MONTHS,
            "trigger_impact_points": constants.REC_TRIGGER_IMPACT_POINTS,
            "trigger_excluded_kinds": list(constants.REC_TRIGGER_EXCLUDED_KINDS),
            "contract_lookback_days": constants.REC_CONTRACT_LOOKBACK_DAYS,
            "contract_tiers": [list(tier) for tier in constants.REC_CONTRACT_TIERS],
            "early_weights": constants.REC_EARLY_WEIGHTS,
            "pri_low": constants.PRI_LOW,
            "pri_high": constants.PRI_HIGH,
            "pri_mid_points": constants.REC_PRI_MID_POINTS,
            "ret3m_band_pct": list(constants.REC_RET3M_BAND_PCT),
            "ret5d_max_pct": constants.REC_RET5D_MAX_PCT,
        },
        "discovery_ranking": {
            "sector_min_candidates": constants.DISCOVERY_SECTOR_MIN_CANDIDATES,
            "sector_top_n": constants.DISCOVERY_SECTOR_TOP_N,
        },
        # ★ 섹터 분류 규칙을 함께 내보낸다.
        #   대시보드가 `industry`·`products`로 **읽는 시점에** 분류하므로
        #   DB에 `sector` 컬럼이 없어도 투자 섹터명이 보인다.
        #   규칙을 TS에 다시 적으면 두 곳이 조용히 어긋난다 — 생성물로 둔다.
        "sector_rules": [
            {"sector": name, "keywords": list(keywords)}
            for name, keywords in SECTOR_RULES
        ],
        # ★ 제외어·업종전용 키워드도 같이 내보낸다. 이 둘이 없으면 대시보드만
        #   옛 방식으로 분류해 **같은 종목이 화면과 DB에서 다른 섹터로 보인다.**
        "sector_excludes": {k: list(v) for k, v in SECTOR_EXCLUDES.items()},
        "sector_aliases": dict(SECTOR_ALIASES),
        "sector_industry_only": sorted(INDUSTRY_ONLY_KEYWORDS),
        # B-13 — 제품의 '도매·유통'이 본업을 덮지 않게 업종으로 교정하는 규칙.
        "sector_distribution": {
            "sector": DISTRIBUTION_SECTOR,
            "industry_words": list(DISTRIBUTION_INDUSTRY_WORDS),
            "excluded_sectors": list(DISTRIBUTION_OVERRIDE_EXCLUDED),
        },
        "semiconductor_context": list(SEMICONDUCTOR_CONTEXT),
        "semiconductor_front_process_keywords": list(SEMICONDUCTOR_FRONT_PROCESS_KEYWORDS),
        "semiconductor_back_process_keywords": list(SEMICONDUCTOR_BACK_PROCESS_KEYWORDS),
        "semiconductor_back_process_overrides": list(SEMICONDUCTOR_BACK_PROCESS_OVERRIDES),
        "semiconductor_equipment_standalone": list(SEMICONDUCTOR_EQUIPMENT_STANDALONE),
        "semiconductor_specific_order": list(SEMICONDUCTOR_SPECIFIC_ORDER),
        "sector_unknown": UNKNOWN_SECTOR,
        "sector_etf_themes": dict(SECTOR_ETF_THEMES),
        "order_company": {
            "query_codes": constants.ORDER_COMPANY_QUERY_CODES,
            "query_parallel": constants.ORDER_COMPANY_QUERY_PARALLEL,
        },
        "gate": {
            "market_cap_floor_krw": getattr(constants, "MARKET_CAP_FLOOR_KRW", None),
            "min_quarters_history": constants.MIN_QUARTERS_HISTORY,
        },
        "score_axes": {
            "A_성장가속": sum(constants.A_WEIGHTS.values()),
            "B_수익성": sum(constants.B_WEIGHTS.values()),
            "C_서프라이즈": sum(constants.C_WEIGHTS.values()),
            "D_회계품질": sum(constants.D_WEIGHTS.values()),
        },
        "score_items": {
            **{f"a{i}": v for i, v in enumerate(constants.A_WEIGHTS.values(), 1)},
            **{f"b{i}": v for i, v in enumerate(constants.B_WEIGHTS.values(), 1)},
            **{f"c{i}": v for i, v in enumerate(constants.C_WEIGHTS.values(), 1)},
            **{f"d{i}": v for i, v in enumerate(constants.D_WEIGHTS.values(), 1)},
        },
        "denominators": {
            "flash_with_consensus": constants.SCORE_DENOM_FLASH_WITH_CONSENSUS,
            "flash_no_consensus": constants.SCORE_DENOM_FLASH_NO_CONSENSUS,
            "final_with_consensus": constants.SCORE_DENOM_FINAL_WITH_CONSENSUS,
            "final_no_consensus": constants.SCORE_DENOM_FINAL_NO_CONSENSUS,
        },
        "investment_score": {
            **constants.INVESTMENT_SCORE_WEIGHTS,
            "min_denominator": constants.INVESTMENT_SCORE_MIN_DENOMINATOR,
            "peer_min_count": constants.INVESTMENT_PEER_MIN_COUNT,
        },
        "pri": {
            **constants.PRI_NEW_WEIGHTS,
            "min_denominator": constants.PRI_CORE_MIN_DENOMINATOR,
            "min_confidence": constants.PRI_MIN_CONFIDENCE,
            "implied_growth_years": constants.PRI_IMPLIED_GROWTH_YEARS,
            "peer_min_count": constants.PRI_PEER_MIN_COUNT,
            "overheat_min_signals": constants.PRI_OVERHEAT_MIN_SIGNALS,
            # 기존 설정 검증·구 저장 결과와의 호환을 위해 평탄한 p1~p5도 남긴다.
            **constants.PRI_WEIGHTS,
        },
        "matrix": {
            "score_high": constants.SCORE_HIGH,
            "score_mid": constants.SCORE_MID,
            "pri_low": constants.PRI_LOW,
            "pri_high": constants.PRI_HIGH,
        },
        "notify": {
            "grades": list(constants.NOTIFY_GRADES),
            "daily_max": constants.FLASH_DAILY_MAX,
            "technical_daily_max": constants.TECHNICAL_ALERT_DAILY_MAX,
            "technical_company_growth_quarters": constants.TECHNICAL_COMPANY_GROWTH_QUARTERS,
            "technical_sector_growth_quarters": constants.TECHNICAL_SECTOR_GROWTH_QUARTERS,
            "technical_sector_min_members": constants.TECHNICAL_SECTOR_MIN_MEMBERS,
            "technical_post_announcement_correction_pct": constants.TECHNICAL_POST_ANNOUNCEMENT_CORRECTION_PCT,
            "technical_falling_ret_20d_range_pct": list(constants.TECHNICAL_FALLING_RET_20D_RANGE_PCT),
            "technical_sideways_ret_10d_abs_max_pct": constants.TECHNICAL_SIDEWAYS_RET_10D_ABS_MAX_PCT,
            "technical_sideways_range_10d_max_pct": constants.TECHNICAL_SIDEWAYS_RANGE_10D_MAX_PCT,
            "technical_macd_gap_max_abs_pct": constants.TECHNICAL_MACD_GAP_MAX_ABS_PCT,
            "technical_sma_gap_max_abs_pct": constants.TECHNICAL_SMA_GAP_MAX_ABS_PCT,
            "technical_pullback_2_pct": constants.TECHNICAL_PULLBACK_2_PCT,
            "technical_sma_fast": constants.TECHNICAL_SMA_FAST,
            "technical_sma_slow": constants.TECHNICAL_SMA_SLOW,
            "technical_cross_just_after_days": constants.TECHNICAL_CROSS_JUST_AFTER_DAYS,
            "technical_base_drawdown_range_pct": list(constants.TECHNICAL_BASE_DRAWDOWN_RANGE_PCT),
            "technical_base_sideways_days_min": constants.TECHNICAL_BASE_SIDEWAYS_DAYS_MIN,
            "technical_rsi_strong_max": constants.TECHNICAL_RSI_STRONG_MAX,
            "technical_rsi_trend_days": constants.TECHNICAL_RSI_TREND_DAYS,
            "technical_price_max_age_calendar_days": constants.TECHNICAL_PRICE_MAX_AGE_CALENDAR_DAYS,
            "technical_min_daily_fetch_rate": constants.TECHNICAL_MIN_DAILY_FETCH_RATE,
        },
        "consensus": {"min_estimates": constants.MIN_ESTIMATES},
        "cost": {
            "monthly_ceiling_usd": constants.MONTHLY_COST_CEILING_USD,
            "input_token_budget": constants.LLM_INPUT_TOKEN_BUDGET,
            "model": constants.ANALYSIS_MODEL,
            "input_per_mtok": constants.SONNET_INPUT_PER_MTOK,
            "output_per_mtok": constants.SONNET_OUTPUT_PER_MTOK,
        },
        "data": {
            "start_year": constants.DATA_START_YEAR,
            "start_quarter": constants.DATA_START_QUARTER,
        },
    }


def main() -> int:
    enable_utf8_stdout()
    payload = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"✓ {OUTPUT.relative_to(OUTPUT.parents[2])} 생성")
    print(f"  축 배점: {payload['score_axes']}")
    print(f"  PRI 분모 하한: {payload['pri']['min_denominator']}")
    print(f"  월 비용 실링: ${payload['cost']['monthly_ceiling_usd']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

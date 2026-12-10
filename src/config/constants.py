# PRD Ref: 부록 A (상수 테이블)
"""임계값 · 배점 · 외부 API 상수의 **단 하나의** 출처.

참고 프로젝트는 딥분석 문턱이 3곳(triage.py · workflow yml · costActions.ts)에
흩어져 있어 조용히 어긋난 적이 있다. 새 임계값을 코드에 하드코딩하지 말고
반드시 여기에 추가한 뒤 import해서 쓴다.

환경변수로 조정 가능한 항목(비용 실링 등)도 "해석은 여기 한 곳"에서만 한다.
"""

from __future__ import annotations

from src.utils.env import optional_env, optional_env_float, optional_env_int

# ═══ 유니버스 ═══
MARKET_CAP_FLOOR_KRW = 100_000_000_000  # 1,000억원
MIN_QUARTERS_HISTORY = 5  # 신규 상장 판정 (5개 분기 미만이면 G3 탈락)
GPM_HISTORY_QUARTERS = 10  # 대시보드 실제 분기 표시 구간
GPM_HISTORY_BATCH_SIZE = 40  # 예약 작업의 과거 GPM 점진 보충 한도(분기 행)
GPM_HISTORY_MAX_SECONDS = 1500  # 새 분기 시작 전 확인하는 실행 예산
GPM_HISTORY_FAILURE_STREAK_LIMIT = 3  # 연속 원천 오류 때 중단, 이미 확인한 행만 저장

# ═══ 게이트 ═══
# G4 — 영업이익률(OPM)이 **전년 동기보다 올랐는가**. 기준은 `opm_yoy_delta > 0`이다.
# ★ 이 값을 올리면(예: 1.0) "조금 오른" 종목이 통째로 탈락한다. 게이트는 방향을 묻고,
#   크기는 스코어 B1(OPM YoY %p)이 점수로 잰다 — 같은 것을 두 번 재지 않는다.
G4_OPM_DELTA_MIN_PP = 0.0

# ═══ 스코어 배점 (100점) ═══
SCORE_WEIGHTS = {"A": 35, "B": 32, "C": 15, "D": 18}
# ★ 2026-08-22 사용자 지시로 A축 배점을 재분배했다(합계 35는 그대로 —
#   바뀌면 정규화 분모 82/67/100/85가 전부 어긋난다).
#   a1 매출 YoY 10 · a2 영업이익 YoY 15 · a3 TTM 영업이익 상승 4 · a4 2분기 연속 가속 6
#   a3는 이때 **TTM 매출 → TTM 영업이익**으로 대상이 바뀌었다.
A_WEIGHTS = {"a1": 10, "a2": 15, "a3": 4, "a4": 6}
B_WEIGHTS = {"b1": 14, "b2": 7, "b3": 6, "b4": 5}
C_WEIGHTS = {"c1": 9, "c2": 6}
D_WEIGHTS = {"d1": 6, "d2": 4, "d3": 4, "d4": 4}

# ═══ 스코어 구간 경계 ═══
A1_DELTA_MAX_PP = 20.0  # 매출 YoY 델타 만점 기준
A2_DELTA_MAX_PP = 40.0
B1_OPM_TIERS_PP = (1.0, 3.0, 5.0)
B2_TTM_OPM_TIERS_PP = (0.5, 2.0)
C1_SURPRISE_TIERS_PCT = (3.0, 10.0, 20.0)
C2_SURPRISE_TIERS_PCT = (2.0, 5.0, 10.0)
D2_DILUTION_TIERS_PCT = (2.0, 5.0)
D4_LIQUIDITY_TIERS_KRW = (500_000_000, 1_000_000_000)

# TTM 영업이익 증가율이 이 값 이상이면 A3 만점(증가 판정 절반 + 증가율 보너스 절반).
# ★ 이름에 OP가 들어간다 — 2026-08-22 이전에는 매출 기준이었다.
A3_TTM_OP_GROWTH_BONUS_PCT = 5.0
B4_SECTOR_TIERS_PCT = (50.0, 25.0)  # 업종 내 상위 50% → 3점, 상위 25% → 5점
D1_CFO_TO_OP_MIN = 0.5  # TTM CFO / TTM 영업이익 ≥ 0.5

# ═══ 컨센서스 ═══
MIN_ESTIMATES = 2  # 추정기관 1개는 컨센서스가 아니다

# ═══ PRI (주가반영도, 0~100 · 낮을수록 아직 안 올랐음) ═══
# PRI 4.0은 주가에 영향을 주는 원자료 8개를 투자자가 읽는 핵심 5개 요인으로 묶는다.
# 원자료를 버리지 않고 각 요인 안에서 측정된 값만 정규화한다. 데이터 신뢰도는
# 점수에 합산하지 않고 confidence로 별도 표시한다.
PRI_NEW_WEIGHTS = {
    "earnings_reaction": 20,
    "expectation_gap": 20,
    "earnings_vs_multiple": 20,
    "valuation_burden": 20,
    "momentum_overheat": 20,
}
# 숫자 계산 하한과 신뢰도 경고는 다른 계약이다. PRI 4.0의 60점은 적어도
# 세 개 핵심 요인이 있어 단일 신호 오판을 막는다. 80점 미만은 숫자를
# 숨기지 않고 참고용 경고를 붙인다(T146).
PRI_CORE_MIN_DENOMINATOR = 60
PRI_MIN_CONFIDENCE = 80
PRI_EVENT_ANCHORS_PCT = (-20.0, 30.0)
PRI_REVISION_GAP_ANCHORS_PCT = (-30.0, 30.0)
PRI_VALUATION_ANCHORS_PCT = (-30.0, 50.0)
PRI_DRIVER_SHARE_ANCHORS_PCT = (0.0, 100.0)
PRI_IMPLIED_GROWTH_GAP_ANCHORS_PCT = (-15.0, 20.0)
PRI_PEER_PEG_PREMIUM_ANCHORS_PCT = (-30.0, 50.0)
PRI_RELATIVE_RETURN_ANCHORS_PCT = (-30.0, 30.0)
PRI_OVERHEAT_ANCHORS_PCT = (20.0, 80.0)
PRI_OVERHEAT_RSI_ANCHORS = (50.0, 75.0)
PRI_OVERHEAT_RET_5D_ANCHORS_PCT = (0.0, 15.0)
PRI_OVERHEAT_DRAWDOWN_ANCHORS_PCT = (-20.0, 0.0)
PRI_OVERHEAT_MIN_SIGNALS = 2
PRI_IMPLIED_GROWTH_YEARS = 3
PRI_PEER_MIN_COUNT = 5

# ═══ 기업 투자 매력도 (0~100 · 높을수록 매력) ═══
# 가격은 PRI 별도 축과 2축 매트릭스에서 반영한다(ADR 5). 스코어에 넣으면 같은 가격을
# 두 번 감점하게 되므로 산업·기업 펀더멘털 7축만 결합한다. 결측은 분모 제외(ADR 2).
INVESTMENT_SCORE_WEIGHTS = {
    "industry_growth": 10,
    "industry_position": 10,
    "earnings": 25,
    "growth_story": 20,
    "valuation": 20,
    "roe": 8,
    "fcf": 7,
}
INVESTMENT_SCORE_MIN_DENOMINATOR = 60
INVESTMENT_PEER_MIN_COUNT = 5
INVESTMENT_GROWTH_STORY_ANCHORS_PCT = (-10.0, 30.0)
INVESTMENT_FCF_CONVERSION_ANCHORS = (-0.2, 1.0)
INDUSTRY_POSITION_WEIGHTS = {"exclusive": 25, "global_share": 35, "domestic_share": 20, "global_chain": 20}
INDUSTRY_POSITION_MIN_DENOMINATOR = 50
INDUSTRY_POSITION_SHARE_ANCHORS = {"global_share": (0.0, 60.0), "domestic_share": (0.0, 80.0)}
INDUSTRY_POSITION_GLOBAL_NAMES = ("NVIDIA", "엔비디아", "Apple", "애플", "TSMC", "AMD", "Intel", "인텔", "Microsoft", "마이크로소프트", "Boeing", "보잉", "Airbus", "에어버스", "Tesla", "테슬라")

# 구 PRI 입력을 읽는 과거 screen_results와 회귀 테스트 호환용.
PRI_WEIGHTS = {"p1": 25, "p2": 25, "p3": 20, "p4": 10, "p5": 20}
# 항목 하나만으로 '미반영'을 선언하지 않는 분모 하한. 최소 두 개 신호가 필요하다.
PRI_MIN_DENOMINATOR = 45
P1_HIGH_DRAWDOWN_FLOOR_PCT = -30.0
P2_ANNOUNCEMENT_RETURN_MAX_PCT = 30.0
P3_PER_PREMIUM_MAX_PCT = 50.0
P4_FOREIGN_NET_RATIO_ANCHORS_PCT = (-5.0, 0.0, 5.0)
P5_RSI_ANCHORS = (30.0, 45.0, 70.0)

# ═══ 매트릭스 임계 ═══
SCORE_HIGH = 75
SCORE_MID = 60
PRI_LOW = 40
PRI_HIGH = 65

# ═══ 알림 ═══
FLASH_DAILY_MAX = 15
NOTIFY_GRADES = ("★", "○")  # △와 ·는 대시보드에만

# ═══ 기술적 매수 관찰 알림 ═══
# 펀더멘털을 먼저 통과한 종목만 일봉 기술 신호를 본다. 절대 MACD 차이는 주가가
# 비싼 종목일수록 커지므로 반드시 종가 대비 %로 비교한다(T158).
TECHNICAL_ALERT_DAILY_MAX = 2
TECHNICAL_COMPANY_GROWTH_QUARTERS = 2
TECHNICAL_SECTOR_GROWTH_QUARTERS = 2
TECHNICAL_SECTOR_MIN_MEMBERS = 5
# 눌림 정의(JARVIS 10/9 사용자 지정 · 모든 프로젝트 공통): 고점 대비 −10% = 1차 눌림 · −20% 이상 = 2차 눌림.
# 주가 미반영 구간(A 경로)은 1차 눌림부터 인정한다(옛 −20%).
TECHNICAL_POST_ANNOUNCEMENT_CORRECTION_PCT = -10.0
TECHNICAL_MIN_HIGH_DRAWDOWN_PCT = -10.0
TECHNICAL_PULLBACK_2_PCT = -20.0
TECHNICAL_MIN_SECTOR_CAGR_PCT = 15.0
TECHNICAL_INVESTOR_BUY_STREAK_DAYS = 3
# "하락"은 20거래일 수익률이 음수인 경우로 정의한다.
TECHNICAL_FALLING_RET_20D_RANGE_PCT = (-100.0, 0.0)
TECHNICAL_SIDEWAYS_RET_10D_ABS_MAX_PCT = 3.0
TECHNICAL_SIDEWAYS_RANGE_10D_MAX_PCT = 8.0
TECHNICAL_MACD_GAP_MAX_ABS_PCT = 0.30
TECHNICAL_SMA_GAP_MAX_ABS_PCT = 2.0
# 주가 위치 필수 조건 — 둘 중 하나 (JARVIS D69, 사용자 지정 2026-10-09 · 모든 프로젝트 공통):
#   A. 5일선이 10일선 상향 돌파 직전 또는 직후(돌파 후 3거래일 이내) — 기존 5·20일선을 5·10일선으로 교체
#   B. 52주 고점 대비 10~20% 조정 후 10거래일 이상 횡보(종가 폭 ≤ TECHNICAL_SIDEWAYS_RANGE_10D_MAX_PCT)
# MACD 상향 돌파 직전·당일·직후(3거래일 이내)는 계속 필수.
TECHNICAL_SMA_FAST = 5
TECHNICAL_SMA_SLOW = 10
TECHNICAL_CROSS_JUST_AFTER_DAYS = 3
TECHNICAL_BASE_DRAWDOWN_RANGE_PCT = (-20.0, -10.0)
TECHNICAL_BASE_SIDEWAYS_DAYS_MIN = 10
# RSI는 필수 게이트가 아니라 30~45 회복 시 강력 추천 표시만 한다.
TECHNICAL_RSI_STRONG_MAX = 45.0
TECHNICAL_RSI_TREND_DAYS = 5
TECHNICAL_PRICE_MAX_AGE_CALENDAR_DAYS = 5
TECHNICAL_MIN_DAILY_FETCH_RATE = 0.80
# JARVIS 병행 운영 스위치(INTEGRATION_TASKS B-8). False면 `technical_setup`·
# `earnings_breakout`은 notifications에 **기록만** 하고 텔레그램은 보내지 않는다.
# ⚡ 실적 알림·일일 요약은 이 값과 무관하게 유지된다.
TECHNICAL_TELEGRAM_ENABLED = True

# ═══ JARVIS 진입 필수 조건 M1·M2·M5 (`entry_checks`) ═══
# ★★ JARVIS `config/rules.yaml > entry_core`와 **같은 값**이어야 한다(PRD §8.8).
#   한쪽만 바꾸면 JARVIS 🟢 판정과 이 테이블이 에러 없이 어긋난다(T216).
#   `tests/test_entry_checks.py`가 JARVIS 저장소가 있으면 두 값을 대조한다.
# M1 — (실적 지속·가속 또는 영업이익 턴어라운드) + 주가 미반영
ENTRY_M1_CONSECUTIVE_YOY_QUARTERS = 2
ENTRY_M1_TTM_REVENUE_GROWTH_MIN_PCT = 0.0
ENTRY_M1_TTM_OP_GROWTH_MIN_PCT = 0.0
ENTRY_M1_POST_EARNINGS_DRAWDOWN_MAX_PCT = -10.0
ENTRY_M1_HIGH_52W_DRAWDOWN_MAX_PCT = -10.0  # 1차 눌림 −10% (10/9 눌림 정의 통일, 옛 −15%)
ENTRY_M1_RANGE_20D_MAX_PCT = 12.0
ENTRY_M1_ABS_RETURN_20D_MAX_PCT = 5.0
ENTRY_M1_PRI_MAX = 50
# M1 실적 조건의 두 번째 경로 — 영업이익 턴어라운드(매출 증가). JARVIS D68(2026-10-08 사용자 지정).
#   실적 조건 = (위 증가·가속 전부) **또는** (최근 분기 영업이익 흑자 ∧ 전년 동기 영업이익 ≤ 0(흑전) ∧ 매출 YoY > 0).
#   적자축소는 아직 적자라 제외. 기저효과·연간 컨센서스는 증가·가속 경로에만 적용한다.
#   JARVIS `entry_core.M1_earnings_up_price_not.turnaround`·`earnings_pass_if_any`와 같은 값.
ENTRY_M1_TURNAROUND_ENABLED = True
ENTRY_M1_TURNAROUND_OP_YEAR_AGO_MAX = 0
ENTRY_M1_TURNAROUND_REVENUE_YOY_MIN_PCT = 0.0
# JARVIS `tech_display.high_lookback_days`와 같은 52주 = 250거래일 종가 고점.
ENTRY_HIGH_LOOKBACK_SESSIONS = 250
ENTRY_SIDEWAYS_SESSIONS = 20
# M2 — MACD(12,26,9) 상향 교차 직전
ENTRY_M2_MACD_PARAMS = (12, 26, 9)
ENTRY_M2_HIST_RISING_BARS_MIN = 2
ENTRY_M2_NEAR_CROSS_GAP_PCT_OF_CLOSE_MAX = 0.30
ENTRY_M2_PROJECTED_BARS_TO_CROSS_MAX = 3
ENTRY_M2_ALLOW_CROSS_TODAY = True
# M5 — 외국인·기관·합산 중 하나가 2거래일 연속 순매수
ENTRY_M5_STREAK_DAYS = 3  # 외국인·기관 연속 순매수 3일 (10/9 모든 프로젝트 3일 통일, 옛 2일)
# 무효화선(JARVIS entry_gate.invalidation) — PB=10일 저가, SW=20일 저가
ENTRY_INVALIDATION_PB_SESSIONS = 10
ENTRY_INVALIDATION_SW_SESSIONS = 20
# 일봉 요청 기간. MACD 워밍업(26+9)과 52주 고점(250거래일)을 함께 덮는다.
ENTRY_DAILY_LOOKBACK_CALENDAR_DAYS = 400

# ═══ 🔵 K1 실적 돌파 관찰 (진입 아님 · JARVIS breakout_watch.K1_kr) ═══
K1_GRADES = ("★", "○")
K1_GAP_OPEN_MIN_PCT = 3.0
K1_CLOSE_RETURN_MIN_PCT = 5.0
K1_VOLUME_MULT_MIN = 2.5
K1_VOLUME_AVG_SESSIONS = 20
K1_CLOSE_LOCATION_MIN = 0.7
# D0가 이보다 오래된 잠정실적은 다시 보지 않는다. 예약 실행 지연·휴장을 덮는 여유다.
K1_LOOKBACK_TRADING_DAYS = 5

# §9 — 미국 장마감 매크로 스냅샷의 국면 분류 (투자 점수와 합산하지 않음)
US_MACRO_VIX_RISK_OFF = 25.0
US_MACRO_EQUITY_DAILY_DROP_PCT = -1.0
US_MACRO_MARKET_CLOSE_GRACE_MINUTES = 30
US_MACRO_MAX_STALE_CALENDAR_DAYS = 5
US_MACRO_ISSUE_LOOKBACK_DAYS = 7
MACRO_COMPARISON_MONTHS = 12
PRI_RULE_VERSION = "4.0-2026-10-04"
PRI_REVIEW_MIN_ROWS = 100
PRI_REVIEW_MIN_QUARTERS = 2
US_MACRO_RECENT_ISSUE_LIMIT = 6
# 한국 종가는 정규장 종료 뒤 공급자 지연까지 감안해 16:00 KST부터만 완료로 인정한다.
KOREA_MARKET_COMPLETED_HOUR_KST = 16
# 정규장 시작. 이 시각 전에 끝나지 못할 실행은 시작하지 않는다(T229 — 장중가가 종가로 저장된다).
KOREA_MARKET_OPEN_HOUR_KST = 9

# §9.1 — 분기 수주 그래프를 위해 보존할 정기보고서 깊이와 일일 DART 목록 탐색량.
ORDER_HISTORY_QUARTERS = 10
# OpenDART 전송 재시도 소진이 연속되면 원천 장애로 중단한다(미수집 상태 보존).
ORDER_EXCERPT_HTTP_FAILURE_LIMIT = 3
# 1,300종목을 20개씩 보면 약 13주가 걸려 상세 그래프가 장기간 비어 보인다.
# 작은 list.json 조회는 100종목씩, 대용량 원문은 별도 30분 예산으로 나눠 호출한다.
ORDER_HISTORY_DISCOVERY_CODES_PER_RUN = 100
# 미발표 분기를 요구하지 않는 보수적 목록 재조회 기준(법적 제출기한 판정 아님).
ORDER_HISTORY_REPORT_GRACE_DAYS = 45
ORDER_HISTORY_ANNUAL_GRACE_DAYS = 90

# ═══ 정규화 분모 (PRD §4.2 — 이 프로젝트에서 가장 중요한 계산 규칙) ═══
# 측정 불가능한 축은 0점 처리하지 않고 분모에서 제외한다.
#   score_norm = raw_sum / (100 - sum(미측정축_배점)) * 100
# 0점 처리하면 커버리지 없는 종목(코스닥 약 60%)이 구조적으로 15점 손해를 보고
# 상위에서 밀려나 시스템의 존재 이유가 사라진다. SC6으로 상시 감시한다.
SCORE_DENOM_FLASH_WITH_CONSENSUS = 82  # A+B+C
SCORE_DENOM_FLASH_NO_CONSENSUS = 67  # A+B
SCORE_DENOM_FINAL_WITH_CONSENSUS = 100  # A+B+C+D
SCORE_DENOM_FINAL_NO_CONSENSUS = 85  # A+B+D

# ═══ 대시보드 ═══
# ★ 텔레그램 메시지의 링크가 여기서 나온다. 틀리면 **에러 없이 링크만 죽는다** —
#   메시지는 멀쩡해 보이고 눌러보기 전까지 아무도 모른다.
#   운영 값은 저장소 변수 `DASHBOARD_BASE_URL`이 덮는다(워크플로에서 주입).
#   이 상수는 그게 없을 때의 fallback이므로 **실제 배포 도메인과 같아야** 의미가 있다.
DASHBOARD_URL_DEFAULT = "https://heimdallr-call.vercel.app"

# ═══ 비용 ═══
# 날짜 기준 가격 전환 로직 금지(traps.md T19).
# Sonnet 5는 $2/$10이 정가로 확정됐고 2026-09-01 인상은 시행되지 않는다.
# 월 LLM 비용 실링.
# ★ 실측 단가(2026-08-21, cost_log 247건 $8.4972): **평균 $0.0344/건**.
#   (2026-08-17 25건 기준으로는 캐시히트 $0.0315 · 미스 $0.0363이었다.)
#   실적 시즌이 한 달에 몰리므로 **분기 비용 ≈ 그 달 비용**이다.
#
# ★ 실링은 종목 수를 따라가야 한다. 2Q 전면 전환으로 게이트 통과가
#   **238 → 298종목**이 되면서 분기 비용도 $7.51 → **약 $10.25**로 올랐다.
#   $12로 두면 85%라 텔레그램 재질의·재분석이 겹치면 월중에 막힌다 → **$20**.
#
# ★★ 2026-08-24 $20 → **$24** (사용자 결정). **종목이 아니라 단가가 올랐다.**
#   공시 발췌를 실으면서 입력이 길어지자 모델 출력도 함께 늘었다 —
#   출력 중앙 **2,911 → 4,125토큰(+42%)** · 건당 **$0.0362 → $0.0628(+73%)**.
#   비용의 대부분이 출력이라(T69) 입력 증가분보다 출력 증가분이 훨씬 크다.
#   → 게이트 통과 262종목 분기 비용도 $9.5 → **약 $16.5**로 다시 잡아야 한다.
#   **일시 증액이 아니라 상시 값이다** — 다음 달에 되돌리지 마라.
#
# ★★ 2026-08-24 $24 → **$27** (사용자 지시: "발송등급 88종목 전부 채워줘").
#   T101로 프롬프트를 상세화하면서 단가가 한 번 더 올랐다 —
#   실측 43건 **평균 $0.0622** · 중앙 $0.0599 · 최대 $0.1336(꼬리가 길다).
#   $24로는 88종목 중 40건에서 멈춘다. 남은 48건 × $0.0622 ≈ $3.0 →
#   누적 $25.1 예상이고, 꼬리를 감안해 **$27**로 여유를 준다.
#   ($8 → $12 → $20 → $24 → $27. **종목 수와 건당 단가를 같이** 본다.)
#
# ★ 이 값이 진짜 방어선이다. `DAILY_ANALYSIS_LIMIT`은 하루 배치 크기를 정할 뿐이다.
# ★ env로 낮출 수 있다 — 워크플로가 `MONTHLY_COST_CEILING_USD`를 넘긴다.
#   넘기지 않으면 저장소 변수를 만들어도 **에러 없이 무시된다**(T82).
MONTHLY_COST_CEILING_USD = optional_env_int("MONTHLY_COST_CEILING_USD", 27)

# 일 상한 — 하루에 몇 건까지 부를 것인가.
#
# ★ 실측 단가(2026-08-17, cost_log 25건): 캐시히트 $0.0315 · 미스 $0.0363.
#   비용의 대부분은 **출력**이다(2,400~2,800토큰) — 캐시 절감은 13%뿐이다.
# ★ 실측 소요: 호출당 **36~56초**. 238종목이면 2.4~3.7시간이라 **하루에 못 끝낸다.**
#   그래서 `batch.py`가 `--max-seconds`로 시간을 끊고 여러 실행에 나눠 누적한다.
#   상한 80은 "하루에 태울 수 있는 최대"이고 실제로는 시간 예산이 먼저 걸린다.
#
# ★ 이 값이 비용을 결정하지 않는다 — **월 실링이 결정한다.**
#   이 상한을 올려도 실링($27)을 넘을 수 없다. 둘을 헷갈리지 마라(T83).
#
# ★★ 2026-08-24 80 → **120**. 발송등급 88종목을 하루에 끝내려면 80으로는 모자랐다
#   (41건 소진 후 50건이 남아 11건이 다음 날로 밀린다). 일 상한은 **배치 크기
#   조절 장치**이지 비용 방어가 아니므로, 실링을 올린 마당에 여기서 막을 이유가 없다.
DAILY_ANALYSIS_LIMIT = optional_env_int("DAILY_ANALYSIS_LIMIT", 120)

# 단가 ($/MTok). 2026-08-13 Anthropic 공식 pricing 페이지 실측 확인.
#   "The $2/$10 pricing for Claude Sonnet 5 ... is now the standard price.
#    The previously scheduled increase to $3/$15 on September 1, 2026 will not occur."
# → 참고 프로젝트의 날짜 기준 전환 로직이 틀렸다. 이식하지 않는다 (T19).
SONNET_INPUT_PER_MTOK = 2.0
SONNET_OUTPUT_PER_MTOK = 10.0
SONNET_CACHE_WRITE_PER_MTOK = 2.50  # 5분 캐시 쓰기 = 1.25× 입력
SONNET_CACHE_READ_PER_MTOK = 0.20  # 캐시 히트 = 0.1× 입력
HAIKU_INPUT_PER_MTOK = 1.0
HAIKU_OUTPUT_PER_MTOK = 5.0
HAIKU_CACHE_WRITE_PER_MTOK = 1.25
HAIKU_CACHE_READ_PER_MTOK = 0.10

# ═══ LLM 호출 ═══
ANALYSIS_MODEL = "claude-sonnet-5"  # PRD §5.1 L6 — 해석 전용
FALLBACK_MODEL = "claude-haiku-4-5"  # PRD §5.1 L2' — 잠정실적 규칙 파서 실패 시만
# Provider 전환은 코드 수정이 아니라 명시적 설정으로 한다. 기본값은 현재 운영 중인
# Anthropic을 보존한다. OpenAI는 동일 replay 검증 뒤 이 값만 바꿔 Primary로 전환한다.
ANALYSIS_LLM_PROVIDER = "codex_subscription"  # ADR50: 환경변수로 API 폴백하지 않는다.
# 구독 처리/운영 일정의 단일 출처. 가격표와 구독 사용량을 환산하지 않는다.
CODEX_ANALYSIS_MODEL = optional_env("CODEX_ANALYSIS_MODEL", "gpt-6.1-sol")
CODEX_EXEC_TIMEOUT_SECONDS = 3600
CODEX_USAGE_RETRY_SECONDS = 1800
CODEX_INPUT_MAX_CHARS = 160_000
INDICATORS_HOUR_KST = 16
DISCLOSURE_INTERVAL_HOURS = 2
# T310: 분기 키로 잡히지 않는 미반영 종목 보충. 한 번에 받는 신규 편입 종목 수와,
# 분기 판정 불가(비12월 결산) 보고서를 감지한 뒤 OpenDART 구조화 재무를 기다리는 시간.
UNREFLECTED_NEW_ENTRANT_LIMIT = 20
UNPERIODED_REPORT_RETRY_HOURS = 24
# 활성 종목의 이 비율 이상이 도달한 확정 분기를 '나와 있어야 할 분기'로 본다.
UNREFLECTED_LAGGARD_MIN_SHARE = 0.9
# 보충한 종목의 정기보고서 공시 행을 되찾는 범위(직전 분기 보고서까지 덮는다).
UNREFLECTED_DISCLOSURE_LOOKBACK_DAYS = 120
# 잠정공시의 당기실적 기간이 이 범위면 연간 누적이다 — 4분기는 확정 1~3분기를 빼서 얻는다.
PROVISIONAL_ANNUAL_DAYS = (360, 370)
ANALYSIS_REQUEST_DAILY_LIMIT = 20
ANALYSIS_HISTORY_MAX_ITEMS = 100
KOREA_EXTRA_HOLIDAYS = tuple(filter(None, (optional_env("KOREA_EXTRA_HOLIDAYS", "") or "").split(",")))
# 집중기간부터 확정 보고서 기간까지. 법정 마감일을 판단하는 상수가 아니다.
EARNINGS_SEASON_WINDOWS = ((1, 15, 3, 31), (4, 15, 5, 31), (7, 15, 8, 31), (10, 15, 11, 30))
# 매크로 스냅샷에서 매 실행 새로 쓰는 칸. 2026-12-10 사용자 지시로 규칙 기반 요약·최근 7일 공식 발표·
# 3개월 일정·선호 섹터까지 넓혔다(ADR53). 전부 Python 규칙 출력이라 모델 호출은 여전히 0이다.
# ★ 숫자(markets)만 갱신하고 그 숫자를 설명하는 요약 줄을 고정하면 화면이 "10-30 미국 마감 −1.82%"
#   같은 한 달 전 문장을 오늘 지수 옆에 보여 준다(T314). 빠진 칸은 `briefings`(손으로 고른 공식 전망 파일)뿐이다.
MACRO_DYNAMIC_FIELDS = (
    "source", "checkedAt", "marketDate", "koreaMarketDate", "items", "markets", "fearGreed", "flags",
    "sortMode", "koreaMode", "summary", "recentIssues", "recentIssueFailures", "recentIssueWindow",
    "nextEvents", "preferredSectors", "globalSectorTilts", "preferredBoards",
)
# 매크로 갱신 시각(KST). 07시 = 미국 정규장 마감(05~06시 KST) 직후, 16시 = 한국 마감 후(INDICATORS_HOUR_KST).
# 화면은 이 시각에서 유예(`MACRO_REFRESH_GRACE_HOURS`)가 지나도 갱신이 없으면 지연 경고를 띄운다.
MACRO_MORNING_HOUR_KST = 7
MACRO_REFRESH_GRACE_HOURS = 1
INDICATOR_DETAIL_HISTORY_YEARS = 3
INDICATOR_DETAIL_CONCURRENCY = 2
OPENAI_ANALYSIS_MODEL = optional_env("OPENAI_ANALYSIS_MODEL")
# OpenAI 단가는 모델마다 다르고 바뀔 수 있다. 추측한 기본값을 두지 않는다.
# 네 값이 모두 없으면 OpenAI 호출 **전에** UnknownModelError로 차단한다.
OPENAI_INPUT_PER_MTOK = optional_env_float("OPENAI_INPUT_PER_MTOK")
OPENAI_OUTPUT_PER_MTOK = optional_env_float("OPENAI_OUTPUT_PER_MTOK")
OPENAI_CACHE_WRITE_PER_MTOK = optional_env_float("OPENAI_CACHE_WRITE_PER_MTOK")
OPENAI_CACHE_READ_PER_MTOK = optional_env_float("OPENAI_CACHE_READ_PER_MTOK")
# 출력 상한. `stop_reason == "max_tokens"`이면 **저장하지 않고 명시적 실패** 처리한다
# (잘린 JSON을 저장하면 화면이 조용히 반쪽 분석을 보여준다).
# ★ 실측(2026-08-17, 78건): 출력 중앙 2,928토큰 · 상한에 닿은 것 2건(3%).
#   잘린 2건은 비용 $0.0857씩 발생하고 저장은 안 된다 — 전체 비용의 6%가 버려졌다.
#   중앙값이 상한의 36%뿐이므로 상한을 올려도 평균 비용은 거의 안 오른다
#   (모델은 필요한 만큼만 쓴다). 12,288으로 올려 낭비를 줄인다.
# ★ 이 값은 **사고 + 응답 합계**의 상한이다. `LLM_EFFORT="low"`로 사고를 억제해
#   출력 자리를 확보한다 — 둘을 같이 봐야 한다.
# ★★ 2026-08-24 재실측 12,288 → **16,384**(T101). 프롬프트를 "구체적으로 쓰라"로
#   바꾸자 출력이 늘었다 — 중앙 2,911 → **4,989**. 9건 중 1건이 상한에 정확히
#   닿아 **잘렸고, 저장은 안 되면서 $0.1336는 나갔다**(T84: 실패한 호출도 돈은 나간다).
#   ★ 상한을 올려도 **평균 비용은 거의 안 오른다** — 모델은 필요한 만큼만 쓰고,
#     중앙값이 상한의 30%뿐이다. 반대로 상한이 낮으면 **낭비가 확정된다.**
#   ★ 16,384는 비스트리밍 HTTP 타임아웃 안에서 안전한 범위다. 더 올리려면
#     `.stream()`으로 바꿔야 한다.
LLM_MAX_TOKENS = 16384
# ★ Sonnet 5는 `thinking`을 생략하면 **적응형 사고가 켜진다**(실측 확인: 공식 마이그레이션
#   가이드). max_tokens는 사고 + 응답을 합친 상한이므로, 생략하면 8,192 안에서 사고가
#   출력 자리를 먹어 JSON이 잘린다. 해석 과제는 깊은 사고가 필요하지 않으므로 effort를
#   낮게 고정한다 — 이게 이 Phase 비용 설계의 일부다.
LLM_EFFORT = "low"
# ★★ 입력 토큰 상한. **실측 기준이다**(2026-08-23 · count_tokens API).
#   그전에는 5,000이었는데 **아무 데서도 검사하지 않는 죽은 값**이었고,
#   실제로는 발췌 없이도 이미 10,300토큰이었다 — 문서와 현실이 2배 어긋나 있었다.
#     시스템 프롬프트            4,573
#     도구 스키마(record_analysis) 3,765   ← 캐시되지만 토큰은 센다
#     8분기 표 + 판정 + 시세      ~1,700
#     공시 발췌(최대)            ~2,500   ← 여기만 가변이다
#                               ─────────
#                               ~12,500
#   ★ 시스템+도구(8,338)는 **캐시된다** — 비용은 대부분 출력이다(T69).
#     그래서 이 상한은 비용 방어가 아니라 **발췌 폭주 방어**다.
#
# ★★ 2026-08-24 재실측 14,000 → **16,000**. 두 가지가 늘었다(T101):
#     시스템 프롬프트  4,573 → ~5,600  (구체성 요구 · 주가 궤적 해석 지침)
#     분기말 종가 13행 + 최근 공시 목록 + 기준일   신규 ~700
#   게이트 통과 14종목 실측: 중앙 13,611 · **최대 13,768**.
#   14,000이면 여유가 232뿐이라 **긴 발췌를 가진 종목이 통째로 실패**한다
#   (`analyze()`가 상한을 실제로 강제한다 — T97). 최대 + 16% 여유로 잡는다.
#   ★ 늘릴 때는 반드시 **실측 최대**를 다시 재라. 짐작으로 올리면 T97이 되돌아온다.
LLM_INPUT_TOKEN_BUDGET = 16000
# 기본/canary 승인 계약은 유지. 2026-10-04 자동 배치 계약 무료 실측:
# strict 5종목 최대 20,147 · 같은 최대 기업 웹검색 포함 25,735.
# 가장 큰 계약에 약 16% 여유. 입력 허용 크기이며 일/월 비용 실링은 그대로다.
AUTOMATIC_ANALYSIS_INPUT_TOKEN_BUDGET = 30000
# 대시보드 즉시 분석은 Anthropic 웹검색 도구 계약까지 붙이면 입력이 크게 늘어난다.
# 토큰 상한 초과 시 구조화 재무는 보존하고 현재 분기 공시 발췌만 이 길이로 줄여
# 같은 Provider를 검색 없이 한 번 호출한다. SK하이닉스 2026.2Q 실측 15,900토큰.
DASHBOARD_ON_DEMAND_EXCERPT_MAX_CHARS = 800
# 2026-10-04 최근 4분기/이전 판단 포함 무료 사전계측 5종목 최대 17,280.
# 압축 후 웹검색 포함 최대 22,868 · 약 5% 여유. 일/월 비용 실링은 변경하지 않는다.
DASHBOARD_ANALYSIS_INPUT_TOKEN_BUDGET = 24000
ANALYSIS_PREVIOUS_MAX_CHARS = 1200

# ═══ LLM offline eval · canary 승인 기준 ═══
# Provider 결과를 같은 replay 입력으로 비교하는 **결정론적** 평가다. LLM judge를
# 쓰면 평가 자체가 Provider·모델에 따라 흔들리고 비용도 생기므로 사용하지 않는다.
LLM_EVAL_WEIGHTS = {
    "schema": 25,
    "factual_grounding": 25,
    "evidence_coverage": 20,
    "trigger_timing": 15,
    "actionability": 15,
}
LLM_EVAL_MIN_SCORE = 80.0
LLM_EVAL_MIN_EVIDENCE_COVERAGE = 0.75
LLM_EVAL_MIN_DIMENSION_EVIDENCE_COVERAGE = 0.50
# 실제 투자판단 사례집의 최소 횡단면. ★/○ × 컨센서스 유/무 네 셀을 채우려면
# 최소 4건이 필요하며, 한 업종의 우연한 문체 적합성을 일반화하지 않도록 3개 업종을 요구한다.
LLM_EVAL_CASEBOOK_MIN_CASES = 4
LLM_EVAL_CASEBOOK_MIN_INDUSTRIES = 3
LLM_EVAL_INVESTMENT_DIMENSIONS = (
    "improvement",
    "sustainability",
    "price_reflection",
    "catalyst",
    "risk",
)
# 승인 요청 전 제시할 단건 canary 하드캡. 최근 Anthropic 실측 최대 $0.1336보다
# 약 12% 높은 값이다. 이 값은 실행 승인이 아니며, 모델·공식 단가가 없으면 호출 전 차단된다.
LLM_CANARY_MAX_COST_USD = 0.15
# canary 전용 출력 상한. Terra에서 입력 16,000토큰이 전부 가장 비싼 cache-write
# 단가($2.50/M)로 잡혀도 16,000×2.5/M + 9,100×12/M = $0.1492다(T106).
# 공통 운영 상한(16,384)을 낮추지 않는다 — canary 요청에만 명시적으로 주입한다.
LLM_CANARY_MAX_OUTPUT_TOKENS = 9_100
# 같은 단위의 한 자리 소수를 정수로 표시 반올림해도 의미가 유지되는 큰 성장률 하한.
# OPM·마진 차이는 0.1%p도 판정을 바꾸므로 이 하한 아래 비율은 정확한 표기를 요구한다(T87).
LLM_NUMERIC_WHOLE_ROUNDING_MIN_PERCENT = 100

# 정기보고서 뒤 증권사 추정치 변경을 기다리는 실제 거래일 수.
# `index_snapshots`의 KOSPI 거래일을 사용하므로 주말·휴장일을 달력으로 추측하지 않는다.
REPORT_REFRESH_TRADING_DAYS = 5
# 3단계 최종 갱신에서 확인할 증권사 리포트 발행 기간. 사용자가 "10일 내"라고
# 지정했고 거래일이라고 하지 않았으므로 달력일 10일(양 끝 포함)로 해석한다.
BROKER_REPORT_LOOKBACK_DAYS = 10
# 2026-10-07 사용자 결정: Telegram 리서치를 모든 분석 소스에서 제외한다.
BROKER_REPORT_PRIORITY_CHANNELS = ()
TELEGRAM_RESEARCH_CHANNELS = ()
TELEGRAM_ATTACHMENT_FILENAME_MAX_CHARS = 120
# 3단계에서 지난 4개 분기 정기보고서 발췌를 함께 대조할 총 글자 수.
# 현재 분기 EXCERPT_MAX_CHARS와 별도다. 네 분기 원문을 전부 싣지 않고 출처별 핵심
# 앞부분만 균등 배분해 LLM_INPUT_TOKEN_BUDGET 안에서 내러티브 실현 여부를 검증한다.
NARRATIVE_HISTORY_MAX_CHARS = 3_600

# ═══ 공시 발췌 길이 — **여기 한 곳만이다** ═══
# ★★ 이 값이 두 곳에 흩어져 조용히 어긋나 있었다(T100 · 2026-08-24 실측).
#   수집기는 2,400자로 뽑는데 분석기가 2,000자에서 잘라, 저장된 발췌 453건 중
#   **428건(94%)이 평균 432자씩 버려지고 있었다.** 잘려나가는 건 항상 **마지막 절
#   `주요계약 및 연구개발활동`** — 수주계약·국책과제가 적힌, 이벤트 트리거를
#   뽑으려고 발췌를 도입한 바로 그 절이다(T93). 에러도 경고도 없었다.
#: 수집기가 4개 절에 배분하는 총 예산.
EXCERPT_BUDGET_CHARS = 2_400
#: 출처 라벨(`[출처: ★ 2026년 2분기 …이 아니다…]`) 자리. 가장 긴 경고문이 ~90자다.
EXCERPT_LABEL_HEADROOM_CHARS = 200
# ★ 분석기 상한은 **수집기 예산보다 반드시 크다.** 작으면 저장해 둔 것을 버린다.
#   `test_excerpt_budget.py`가 이 부등식을 지킨다.
EXCERPT_MAX_CHARS = EXCERPT_BUDGET_CHARS + EXCERPT_LABEL_HEADROOM_CHARS

# ═══ LLM 웹 서치 (사용자 지시 2026-08-23) ═══
# ★★ **출처를 제한한다.** 종목 토론방·블로그·유튜브 요약이 섞이면 분석이 통째로
#   오염된다 — 모델은 출처의 신빙성을 스스로 가리지 못한다.
#   여기 없는 도메인은 검색 결과에 아예 오지 않는다(`allowed_domains`).
# ★ 증권사 리포트 원문을 대량 수집하지 않는다. 3단계에서 공개 웹검색으로 최근
#   리포트의 메타데이터·핵심 논점·직접 링크만 확인한다(ADR 13).
WEB_SEARCH_ALLOWED_DOMAINS = (
    "dart.fss.or.kr",        # 전자공시 — 1차 출처
    "kind.krx.co.kr",        # 거래소 공시
    "krx.co.kr",
    "www.hankyung.com",      # 경제지
    "www.sedaily.com",
    "www.etnews.com",        # 산업 전문지
    "www.thelec.kr",
    "t.me",                  # 사용자 지정 공개 리포트 큐레이션 채널 2곳
)
#: 한 분석에서 허용할 검색 횟수. 늘리면 비용과 지연이 함께 는다.
#: ★ 검색은 건당 과금이다($10/1,000회) — 월 실링을 쓰는 속도가 바뀐다.
WEB_SEARCH_MAX_USES = 3
# Anthropic 서버 웹검색 공식 단가: $10 / 1,000회 = $0.01/회.
WEB_SEARCH_COST_PER_USE_USD = 0.01
#: 웹 서치를 켤 것인가. 기본은 **끔** — 비용이 붙으므로 명시적으로 켠다.
ENABLE_WEB_SEARCH = optional_env("ENABLE_WEB_SEARCH", "").lower() in ("1", "true", "yes")

# ═══ DART ═══
DART_BASE_URL = "https://opendart.fss.or.kr/api"

# ═══ 데이터 시작 시점 (사용자 결정 2026-08-13) ═══
# 이보다 앞선 분기는 수집·저장하지 않는다.
# 2024.1Q 하한에서 계산 가능/불가 (t = 2026.2Q 기준):
#   ✓ G0·G1·G2 게이트 · TTM · A4(연속 가속) · rev_2y_stack
#   ✗ rev_2y(t) > rev_2y(t-1) — t-9(2024.1Q 이전)가 필요하다.
#     기저효과 경고 3조건 중 ①2년스택 가속이 빠지고 ②TTM 8분기 최고(11분기 필요)도
#     초기에는 불가. ③분기 최고 매출만 온전하다 (PRD §2 검토①).
#   하한을 낮추면 자동으로 복구된다.
DATA_START_YEAR = 2024
DATA_START_QUARTER = 1
DART_MULTI_ACNT_MAX_CORP_CODES = 100  # 규격상 상한: 쉼표로 최대 100개/콜
# ★ 실제 배치 크기는 100보다 작게 잡는다 (traps.md T24).
#   100개를 묶으면 응답이 커져 DART가 302 → error1.html로 리다이렉트하고,
#   follow_redirects 상태에서는 HTTP 200 + HTML이 돌아온다(에러가 아니다).
#   50이면 실측상 안전하며, 초과 시에는 수집기가 청크를 자동 분할한다.
DART_MULTI_ACNT_BATCH_SIZE = 50
REPRT_CODE = {1: "11013", 2: "11012", 3: "11014", 4: "11011"}
#   11013 1분기보고서 : thstrm_amount = 3개월 단독
#   11012 반기보고서   : 6개월 누적    → Q2 = 반기 − Q1
#   11014 3분기보고서  : 3개월 단독 (+ 9개월 누적도 제공)
#   11011 사업보고서   : 12개월 누적   → Q4 = 연간 − 3Q누적

# ═══ KIS Open API ═══
KIS_BASE_URL = "https://openapi.koreainvestment.com:9443"
# ★ 문서·PRD는 "실전 초당 20건"이라고 하지만 **실측 1.8건/초에서도 EGW00201이 났다**
#   (1,112종목 순회 중 111종목 10%). 문서값을 믿지 말고 낮게 잡고, 재시도로 회복한다(T32).
KIS_RATE_LIMIT_PER_SEC = 8
KIS_TOKEN_CACHE_PATH = ".cache/kis_token.json"
KIS_TR_PRICE = "FHKST01010100"
KIS_TR_DAILY_CHART = "FHKST03010100"
# 주식현재가 투자자(외국인·기관·개인 일별 순매수). M5 판정 원천이다(JARVIS PRD §7.3).
# `quotations` 시세 조회 경로라 주문 API 방어선의 성격을 바꾸지 않는다.
KIS_TR_INVESTOR = "FHKST01010900"
KIS_ALLOWED_PATHS = (  # ★ 주문 API 호출 금지 — 클라이언트 내부에서 강제 차단
    "/oauth2/tokenP",
    "/uapi/domestic-stock/v1/quotations/inquire-price",
    "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice",
    "/uapi/domestic-stock/v1/quotations/inquire-investor",
)

# ═══ 운영 ═══
DASHBOARD_REFRESH_SECONDS = 60
# 서버 렌더 DB 읽기 재시도 대기(ms). 4xx·스키마 오류는 대상이 아니며, 연결·pool·timeout만 쓴다.
DASHBOARD_DB_RETRY_DELAYS_MS = (150, 600, 1500)
DASHBOARD_PRICE_FALLBACK_QUERY_CODES = 100
# 대시보드 전수 페이징의 동시 요청 수(T313). 순차 페이징은 페이지 수만큼 왕복이 줄을 선다.
DASHBOARD_PARALLEL_PAGES = 6
# 발굴 목록 연간 컨센서스: 최신 스냅샷부터 이 시간 안의 회차만 전수로 읽고, 그 밖의 종목만
# 종목 지정으로 과거 이력을 읽는다(T313). 하루 두 번 수집한 날도 한 회차로 묶이도록 36시간.
DASHBOARD_CONSENSUS_WINDOW_HOURS = 36
# 발굴 목록 최신 시세일 탐색 창(일). 연휴가 길어도 이 안에 거래일이 있다 — 비면 전체 이력에서 찾는다(T313).
DASHBOARD_PRICE_NEWEST_LOOKBACK_DAYS = 14
# 발굴 표는 전수 데이터를 보존하되 초기 DOM을 작게 그리고 같은 수만큼 점진 확장한다.
DISCOVERY_INITIAL_ROWS = 120
DISCOVERY_ROW_STEP = 120
# 발굴 목록의 자동 섹터 우선순위는 표본이 너무 작은 섹터를 제외한다.
# 1~2종목만 있는 섹터의 100%를 전체 산업의 강세로 읽으면 조용히 과대평가된다.
DISCOVERY_SECTOR_MIN_CANDIDATES = 3

# ═══ 발굴 목록 '추천 정렬' (2026-12-10 사용자 지시 · ADR53) ═══
# 규칙 기반 정렬 키다. **투자 매력도(score)·PRI 값은 바꾸지 않는다**(ADR 5) — 화면은 세 축을
# 따로 보여 주고, 이 점수는 정렬 순서를 정하는 데만 쓴다. 매수 권유가 아니라 시스템 규칙이다.
#   축 점수 = 측정된 하위 신호의 가중 평균(0~1). 결측 신호는 분모에서 뺀다(ADR 2 — 컨센서스가
#   없는 종목을 0점으로 만들면 커버리지 공백 구간이 통째로 밀려난다).
#   추천 점수 = 측정된 축의 가중 평균 × 100. 실적 지속·초기 구간 둘 다 미측정이면 None(맨 뒤).
#   ★ 트리거 축은 '근거 없음 = 0'으로 측정한다. 사용자는 "트리거가 있는 종목"을 위로 원했다 —
#     근거를 못 찾은 종목을 분모에서 빼면 근거가 확인된 종목보다 위에 설 수 있다.
REC_AXIS_WEIGHTS = {"continuation": 40, "trigger": 30, "early": 30}
# 실적 가속 지속: 직전 분기도 게이트 통과 · 다음 분기 영업이익 컨센서스 YoY · 연간 컨센 상향 ·
# 평가 분기 LLM 분석의 '진짜 가속' 판정.
REC_CONTINUATION_WEIGHTS = {"prev_gate": 1, "next_quarter_consensus": 1, "revision": 1, "llm_genuine": 1}
# 다음 분기 컨센 YoY가 이번 분기 YoY 이상이면 1(가속 지속), 플러스지만 낮으면 이 값(성장 지속·둔화).
REC_NEXT_QUARTER_SLOWING_POINTS = 0.5
# 3개월 트리거: LLM `triggers.within_3m` 중 예정 시기가 이번 달~N개월 안이고 실적 발표가 아닌 사건.
# 실적 발표는 모든 종목에 있어 트리거가 아니다(T93).
REC_TRIGGER_HORIZON_MONTHS = 3
REC_TRIGGER_IMPACT_POINTS = {"high": 1.0, "medium": 0.6, "low": 0.3}
REC_TRIGGER_EXCLUDED_KINDS = ("실적", "실적확인")
# 공시 근거: 최근 N일 단일판매·공급계약 중 매출액 대비 비율(%) 단계별 점수. 높은 단계부터 본다.
REC_CONTRACT_LOOKBACK_DAYS = 30
REC_CONTRACT_TIERS = ((10.0, 1.0), (5.0, 0.5))
# 초기 상승 구간: PRI(PRI_LOW 미만 1 · PRI_HIGH 미만 0.5) · 3개월 수익률 밴드 · 5일 과열 여부.
REC_EARLY_WEIGHTS = {"pri": 2, "ret_3m": 1, "ret_5d": 1}
REC_PRI_MID_POINTS = 0.5
REC_RET3M_BAND_PCT = (-15.0, 30.0)
REC_RET5D_MAX_PCT = 15.0
DISCOVERY_SECTOR_TOP_N = 3
SEASON_MODE = optional_env("SEASON_MODE", "off")  # 'on'이면 공시 폴링 15분 주기
KST = "Asia/Seoul"
POSTGREST_PAGE_SIZE = 1000  # max-rows 1,000 — 초과 테이블은 반드시 range() 페이징(T7)
# 수익률 기간 시작일 뒤 첫 거래일 허용 여유. 신규 상장 종목의 짧은 이력을
# 12개월 수익률로 둔갑시키지 않되 장기 연휴는 허용한다.
RETURN_WINDOW_START_TOLERANCE_DAYS = 10

# §9.3 실적 시즌 전략: 발표 전 판단을 고정하고 다음 시즌에만 피드백 반영.
STRATEGY_MONTHS = (1, 2, 4, 5, 7, 8, 10, 11)
STRATEGY_MAX_CANDIDATES = 20
STRATEGY_MIN_SAMPLE = 5
STRATEGY_MIN_SEASONS = 2
STRATEGY_HORIZONS = (20, 40, 60)
STRATEGY_NEWS_DAYS = 90
STRATEGY_TREND_SESSIONS = 60
STRATEGY_RULE_VERSION = "season-v2"
STRATEGY_FIRST_WEEK_DAYS = 7
STRATEGY_FLOW_SESSIONS = 3
STRATEGY_CATALYST_MONTHS = 6
STRATEGY_REVISION_MIN_DAYS = 7

# §8.7 G: local JARVIS / SEC / Drive / deck worker budgets.
KAIROS_SOURCE_MONTHS = 3
KAIROS_LISTENER_CATALOG_CACHE_SECONDS = 3600
KAIROS_REPORT_COUNT = 4
KAIROS_SEC_CACHE_SECONDS = 86400
KAIROS_DOWNLOAD_INTERVAL_SECONDS = 1.0
KAIROS_ANALYSIS_TIMEOUT_SECONDS = 5400
KAIROS_DECK_TIMEOUT_SECONDS = 7200
KAIROS_DECK_RETRY_MINUTES = 30
KAIROS_DECK_USAGE_RETRIES = 3
KAIROS_DECK_RECOVERY_MINUTES = 1
KAIROS_INTAKE_MIN_REMAINING_PERCENT = 10
KAIROS_INTAKE_RPC_TIMEOUT_SECONDS = 5
KAIROS_INTAKE_PROBE_INTERVAL_SECONDS = 600
KAIROS_CLAUDE_LOGIN_NOTICE_MINUTES = 30

KAIROS_REGISTRY_BATCH_SIZE = 500

KAIROS_READBACK_MAX_AGE_MINUTES = 15
KAIROS_JARVIS_MAX_OPEN = 6
KAIROS_REUSE_DAYS = 30
# 공식 IR 목록/분기 수집 범위 (§9.1-3)
ORDER_IR_LIST_PAGES = 3
ORDER_IR_QUARTERS = 10
ORDER_IR_AUDIT_PAGE_SIZE = 100
ORDER_IR_AUDIT_WORKERS = 3

# §9.1-3 수주기업 JSON 조사 장부는 code 색인으로 조회 범위를 제한한다.
ORDER_COMPANY_QUERY_CODES = 100
ORDER_COMPANY_QUERY_PARALLEL = 3

# Heimdallr_Call — PRD v2.1 (Final)

> **2026-11-01 최신 운영 기준(배포·DB 예약 적용 확인)**: 분기실적 국내종목 자동/수동발굴. 매일변경지표는16시KST 자동갱신(토/일·한국공휴일제외),종목포함 고정지표/내용/해설/보고서는 `분석` 버튼으로만 갱신. 시즌2시간공시확인/정량발굴은유지하되새공시만으로AI보고서자동갱신하지않는다. 과거분기까지Pro로그인Codex 순차처리,OpenAI/Anthropic/Batch API사용안함·자동크레딧구매금지. [ADR50](decisions/050-trading-day-indicators-pro-only-analysis.md)이ADR49와관련이전규칙보다우선한다. SC3는 시즌 2시간 감지 + 처리 지연이다. 적용 실측은 2026-11-01-pro-only-implementation 세션을 따른다.

> **이 문서 하나만으로 구현이 가능해야 한다.** Claude Code 세션 시작 시 이 파일을 먼저 읽힌다.
> 버전: v2.1 · 작성일: 2026-08-13
> 참고 프로젝트: `C:\Claude\dev\HermesCall` (코드 패턴 참고, 인프라·스키마는 완전 분리)
> 변경 이력: v1.0(게이트+스코어 3축) → v2.0(설계 검토 반영 — §2) → **v2.1(KIS Open API를 시세 1차 소스로 채택 — §5.4)**

---

## 목차

1. 목적과 성공 기준
2. **v1 설계 검토 결과 — 무엇을 왜 바꿨는가** ← 먼저 읽을 것
3. 유니버스
4. 발굴 로직 (게이트 · 스코어 · 주가반영도 · 2축 매트릭스)
5. 데이터 아키텍처
6. DB 스키마
7. LLM 분석
8. 텔레그램
9. 대시보드
10. 자동화 · 운영
11. 비용 설계
12. 함정 목록 (조용히 틀리는 것들)
13. Phase 계획 · 검증 게이트
14. 리스크
- 부록 A: 상수 테이블
- 부록 B: 업종 예외 처리

---

## 1. 목적과 성공 기준

### 1.1 목적

KOSPI/KOSDAQ 시가총액 1,000억원 이상 약 1,300종목을 대상으로, **분기실적이 실제로 가속되고 있으면서 그 사실이 아직 주가에 충분히 반영되지 않은 종목**을 매 분기 자동 발굴하고, 텔레그램(🛡️ @Invest_EarningCallBot)으로 알리며, 전용 대시보드에서 투자 판단에 필요한 근거를 한 화면에서 확인하게 한다.

> **목적문에서 "아직 주가에 반영되지 않은"이 v2의 핵심 추가다.** v1은 "가속 종목 발굴"까지였다. 발굴만으로는 "최적의 투자 판단"에 도달하지 못한다 — 좋은 기업과 좋은 투자는 다르다.

### 1.2 성공 기준 (측정 가능)

| # | 기준 | 측정 방법 | 목표 |
|---|---|---|---|
| SC1 | 유니버스 누락 0건 | KIND 원문 `<tr>` 수 대조 + 네이버 전수 스캔 교차 | 100% |
| SC2 | 분기 수치 정확도 | 대형·중형·소형 3사 × 8분기를 DART 원문과 수동 대조 | 100% 일치 |
| SC3 | 시즌 공시 감지 → 사실 알림 | `disclosed_at` vs `notifications.sent_at` | 2시간 + 처리 지연 |
| SC4 | 중복 알림 | `notifications` UNIQUE 제약 위반 건수 | 0건 |
| SC5 | 추가 LLM API 비용 | API 호출 차단·구독 실행 로그 | API $0, 추가 크레딧 자동 구매 0, 동일 근거 재호출 0 |
| SC6 | **커버리지 편향 부재** | 분기 상위 20종목 중 `has_consensus=false` 비율 | ≥ 30% |
| SC7 | **발굴 유효성** | ★등급 종목의 D+20 지수대비 초과수익 중앙값 | > 0% (시즌 2회 후 평가) |
| SC8 | **기저효과 오탐** | `base_effect_warning=true`인데 ★로 분류된 비율 | < 10% |

> SC6·SC7·SC8이 v2 신설이다. SC6은 시스템의 존재 이유를, SC7은 실제로 맞았는지를, SC8은 가짜 가속을 거르는지를 잰다.

---

## 2. v1 설계 검토 결과 — 무엇을 왜 바꿨는가

v1 구조(게이트 = 매출 YoY 가속 + 영업이익 흑자·성장 / 스코어 A40·B35·C15·D10)를 목적 달성 관점에서 검토한 결과, **구조 자체는 옳으나 6개 지점에서 조용히 오작동할 수 있다.** 각각을 어떻게 고쳤는지 아래에 정리한다.

### 검토 ① 기저효과가 "가짜 가속"으로 잡힌다 — **가장 큰 결함**

`rev_yoy(t) > rev_yoy(t-1)`은 분자(당기)뿐 아니라 **분모(전년동기)에도 좌우된다.** 전전년 동기(t-5)가 비정상적으로 높았으면 `rev_yoy(t-1)`이 낮게 나오고, 그 결과 t가 자동으로 "가속"으로 잡힌다. 매출이 실제로는 정체 중인데도 그렇다.

**대응 — 2년 스택 성장률(2-year stacked growth)을 보조 지표로 도입:**
```
rev_2y(t) = revenue(t) / revenue(t-8) - 1
```
기저효과가 중화된다. 게이트는 통과시키되 다음 중 어느 것도 만족하지 못하면 `base_effect_warning = true`를 붙이고 알림 등급을 한 단계 내린다.
- `rev_2y(t) > rev_2y(t-1)` (2년 스택도 가속) — t-9까지 필요
- `TTM_revenue(t)`가 8분기 중 최고
- `revenue(t) > max(revenue(t-1..t-4))` (분기 최고 매출 경신)

### 검토 ② QoQ 지표가 계절성에 통째로 오염된다

한국 기업 상당수가 강한 계절성을 갖는다(4Q 비용 몰아넣기, 1Q 저조, 반도체·화학의 성수기 편중). v1의 A3(매출 QoQ)와 B2(OPM QoQ)는 계절성을 그대로 점수로 환산한다. **계절적으로 좋은 분기에 발표하는 기업이 구조적으로 유리해진다.**

**대응 — QoQ를 TTM(4분기 누적) 추세로 교체:**
- A3: `TTM_revenue(t) > TTM_revenue(t-1)` 및 증가율 (계절성 자동 제거)
- B2: `TTM_OPM(t) - TTM_OPM(t-1)` (%p)

TTM은 4분기를 다 담으므로 계절 요인이 상쇄된다. QoQ 원자료는 계속 저장·표시하되 **점수에는 쓰지 않는다.**

### 검토 ③ 일회성 이익과 회계 품질을 거르지 못한다 — v1의 D축이 너무 약했다

영업이익에는 충당금 환입, 보험금 수령, 재고평가손 환입 같은 일회성이 섞일 수 있다. 이익은 늘었는데 현금은 안 들어오는 경우(accrual anomaly)도 흔하다. 코스닥 소형주는 유상증자·전환사채로 **주식 수가 늘어 주주 몫은 그대로**인 경우가 특히 잦다.

**대응 — D축을 10점 → 18점으로 강화하고 항목을 재구성:**
- D1 현금흐름 정합성: `TTM CFO > 0` **AND** `TTM CFO / TTM 영업이익 ≥ 0.5` (6점)
- D2 **주식수 희석**: 발행주식총수 YoY < +5% (4점) — DART `stockTotqySttus.json`으로 무료 조회
- D3 운전자본: `(매출채권+재고) YoY < 매출 YoY` (4점) — 밀어내기·부실채권 방어
- D4 유동성: 20일 평균 거래대금 ≥ 10억원 (4점)

### 검토 ④ "이미 주가에 반영되었는가"라는 축이 스코어와 분리만 되어 있었다 — **목적 달성의 급소**

v1은 밸류에이션을 LLM 해석과 대시보드 표시로만 두었다. 그러나 실적 가속 종목의 상당수는 **발표 전 3개월간 이미 올라 있다.** 발굴은 됐는데 "지금 사도 되는가"에는 답하지 못하는 시스템이 된다.

**대응 — 주가반영도 지수(PRI, Price Reflection Index)를 별도 축으로 신설하고 2축 매트릭스로 분류한다.**

> **스코어에 합산하지 않는다.** 기업의 펀더멘털 매력과 주가 반영도는 서로 다른 축이고, 하나의
> 숫자로 뭉개면 둘 다 못 읽는다. 반드시 **2축으로 병기**한다.

### 검토 ⑤ 잠정실적 시점에는 D축 데이터가 아예 없다

잠정실적 공정공시는 매출·영업이익·순이익 3개만 준다. FCF·CFO·운전자본·주식수는 45일 뒤 정기보고서에서 온다. v1은 이 시차를 설계에 반영하지 않아, 잠정 시점 스코어가 D축 0점으로 계산되어 **모든 종목이 부당하게 낮게 나온다.**

**대응 — 2단계 스코어:**
- `score_flash` — 잠정실적 시점. A+B+C(82점 만점)를 100점으로 정규화. 발송·알림은 이 값 기준.
- `score_final` — 정기보고서 확정 후. A+B+C+D(100점 만점).
- 둘의 차이(`score_delta`)를 대시보드에 표시. **확정치가 잠정보다 나빠졌으면 그 자체가 경고 신호다.**

### 검토 ⑥ 발굴이 맞았는지 검증할 방법이 없다 — 지금 안 넣으면 영원히 못 넣는다

배점(14점/10점/6점…)에는 현재 이론적 근거가 없다. 초기에는 불가피하지만, **나중에 데이터로 조정할 수 있는 구조**를 지금 만들어 두지 않으면 이 시스템은 영구히 검증 불가능한 자의적 룰로 남는다.

**대응 — `outcome_tracking` 테이블 신설.** 발표일 D 기준 D+1 / D+5 / D+20 / D+60의 주가 수익률과 동일 기간 지수(KOSPI/KOSDAQ) 대비 초과수익을 자동 기록한다. 시즌 2회(6개월) 뒤 각 스코어 축의 정보계수(IC)를 계산해 가중치를 조정한다. **`screen_results`에 정규화 전 raw 값을 전부 저장**해 두어야 사후 재계산이 가능하다.

### 검토 ⑦ (추가) 업종에 따라 지표가 무의미해진다

- **금융업**(은행·보험·증권·여신): 매출액 개념이 다르고 영업이익률이 의미 없음
- **지주회사**: 연결 매출이 자회사 합산이라 가속 판정이 왜곡
- **부동산·리츠·스팩**: 분기 실적 개념 부적합
- **건설·조선·플랜트**: 진행기준 매출이라 분기 변동이 크고 수주잔고 병행 필요

**대응 — 게이트 G3에 업종 제외 필터 신설**(부록 B). 건설·조선·바이오는 제외하지 않되 `sector_caveat` 플래그로 화면에 주의를 표시한다.

### 검토 결과 종합 — v1 → v2 변경 요약

| 항목 | v1 | v2 | 이유 |
|---|---|---|---|
| 게이트 | G0·G1·G2 | + **G3 업종 제외**, G1에 **기저효과 경고** | 검토 ①⑦ |
| A 성장 가속 | 40 (QoQ 포함) | **35** (QoQ → **TTM 추세**) | 검토 ② |
| B 수익성 | 35 (QoQ 포함) | **32** (QoQ → **TTM 추세**) | 검토 ② |
| C 서프라이즈 | 15 | 15 (변경 없음) | — |
| D 질 | 10 | **18** (CFO 정합성·주식수 희석 신설) | 검토 ③ |
| 주가 반영 | LLM 해석에만 | **PRI 별도 축 + 2축 매트릭스** | 검토 ④ |
| 스코어 시점 | 단일 | **flash / final 2단계** | 검토 ⑤ |
| 결과 검증 | 없음 | **outcome_tracking** | 검토 ⑥ |

> **바꾸지 않은 것과 그 이유**: 게이트를 "실적 가속"으로 두고 서프라이즈를 C축 가점으로 내린 v1의 핵심 판단은 그대로다. 코스닥 1,819사 중 1,089사(59.9%)가 최근 1년 증권사 리포트 0건이라는 사실(에프앤가이드, 2026-06)이 바뀌지 않았기 때문이다. 컨센서스 없는 종목의 C축을 **0점이 아니라 분모 제외 정규화**로 처리하는 규칙도 그대로다 — 이것이 이 시스템의 존재 이유를 지키는 단 하나의 규칙이다.

---

## 3. 유니버스

### 3.1 범위
- KOSPI + KOSDAQ 전 상장사 중 **시가총액 1,000억원 이상**
- 참고 실측: 2026-08-09 기준 1,311종목 (HermesCall)
- 우선주·ETF·ETN·리츠는 KIND 상장법인목록(법인 기준) 조인에서 자연 제외

### 3.2 제외 (게이트 G3)
- 관리종목 · 투자주의환기종목 · 거래정지
- 스팩(SPAC)
- 업종 제외 리스트 (부록 B)
- 신규 상장 후 5개 분기 미만 (별도 "신규 상장 관찰" 리스트로 분리)

### 3.3 갱신
하루 1회 06:00 KST. KIND 상장법인목록 + 네이버 시가총액 API + DART `corpCode.xml`을 조인.

---

## 4. 발굴 로직

### 4.1 성장 가속 판정 (전부 AND — 하나라도 실패하면 알림 대상 아님)

**사용자 화면 정의: 성장 가속 = 매출 YoY 가속 + 영업이익 YoY 가속 + OPM YoY 상승.**
G0·G3는 데이터 신뢰성과 유니버스 적합성을 보장하는 운영 조건이며 성장의 뜻에는 포함하지 않는다.
흑자전환은 YoY 비율을 만들 수 없으므로 `턴어라운드`로 별도 분류한다.

| ID | 조건 | 실패 시 |
|---|---|---|
| **G0** | `t`, `t-1`, `t-4`의 매출·영업이익이 모두 존재 | 판정 불가 (None) — False와 구분할 것 |
| **G1** | `rev_yoy(t) > rev_yoy(t-1)` **AND** `rev_yoy(t) > 0` | 탈락 |
| **G2** | `op(t) > 0` **AND** `op_yoy(t) > op_yoy(t-1)` **AND** `op_yoy(t) > 0` | 탈락 (단, 흑자전환은 `turnaround=true`로 별도 리스트) |
| **G3** | 업종 제외 리스트 · 관리종목 · 스팩 · 히스토리 부족에 해당하지 않음 | 탈락 |
| **G4** | `opm_yoy_delta(t) > 0` (영업이익률이 전년 동기보다 상승) | 탈락 · 결측이면 판정 불가 (None) |

**G4 — OPM YoY 상승** (2026-08-22 추가)
매출과 영업이익이 둘 다 가속해도 **이익률이 전년보다 낮아졌다면** 그것은 '싸게 많이 판 것'이다.
G1·G2가 성장의 *속도*를 본다면 G4는 *질*을 본다. 화면 문구가
"매출 YoY 가속 + 영업이익 YoY 가속 + OPM YoY 상승"이라고 말하려면 게이트가 실제로 셋을 봐야 한다.
**크기가 아니라 방향만 묻는다**(`G4_OPM_DELTA_MIN_PP = 0.0`) — 얼마나 올랐는지는 스코어 B1이 점수로 잰다.

**G1 보조 판정 — 기저효과 경고**
다음 3개 중 **하나도** 충족하지 못하면 `base_effect_warning = true`:
- `rev_2y(t) > rev_2y(t-1)` where `rev_2y(t) = revenue(t)/revenue(t-8) - 1`
- `TTM_revenue(t)`가 최근 8분기 TTM 중 최고
- `revenue(t) > max(revenue(t-1), revenue(t-2), revenue(t-3), revenue(t-4))`

경고가 붙으면 **2축 매트릭스 등급을 한 단계 낮춘다**(★→○, ○→·).

**적자 기업 취급**
- `op(t) ≤ 0` → 게이트 탈락. 단 `op(t-4) ≤ 0 < op(t)`(흑자전환) 또는 적자 축소는 `turnaround=true`로 대시보드에만 표시하고 텔레그램 발송은 하지 않는다.
- **부호가 바뀌는 구간에서 성장률 %는 계산하지 말 것.** `'흑전' | '적전' | '적자축소' | '적자확대'` 상태 라벨을 쓴다.

### 4.2 실적 원점수 (100점, 감사·근거용)

#### A. 성장 가속 — 35점

| ID | 항목 | 배점 | 산식 |
|---|---|---|---|
| A1 | 매출 YoY 델타 | 10 | `Δ = rev_yoy(t) − rev_yoy(t−1)` · Δ≤0→0 · Δ≥20%p→10 · 선형 |
| A2 | **영업이익 YoY 델타** | 15 | 동일 방식 · Δ≥40%p→15 |
| A3 | **TTM 영업이익 상승** | 4 | `TTM_op(t) > TTM_op(t−1)`→2 · 증가율 ≥5%→+2 |
| A4 | 2분기 연속 가속 | 6 | 2분기 연속 G1 충족→6 |

**2026-08-22 개정** (사용자 지시): A축 35점을 재분배했다 — 합계는 그대로다(바뀌면 정규화 분모
82/67/100/85가 전부 어긋난다). A2를 A축 최대 배점으로 올렸고, A3는 대상을 **TTM 매출 → TTM
영업이익**으로 바꿨다. 그 결과 A축은 매출 1항목 · 이익 3항목이 된다.
A3의 증가율 보너스는 `TTM_op(t−1) > 0`일 때만 준다 — 적자 구간에서 %를 만들면 적자 축소가
수백 %의 '성장'으로 둔갑한다.

#### B. 수익성 — 32점

| ID | 항목 | 배점 | 산식 |
|---|---|---|---|
| B1 | OPM YoY %p | 14 | +1%p→5 · +3%p→10 · +5%p 이상→14 (선형 보간) |
| B2 | **TTM OPM 추세 %p** | 7 | `TTM_OPM(t) − TTM_OPM(t−1)` · +0.5%p→3 · +2%p 이상→7 |
| B3 | 영업레버리지 | 6 | `op_yoy(t) > rev_yoy(t)`→6 |
| B4 | 업종 대비 OPM | 5 | 동일 KRX 업종 중앙값 대비 상위 50%→3 · 상위 25%→5 |

#### C. 서프라이즈 — 15점 (컨센서스 보유 종목만)

| ID | 항목 | 배점 | 산식 |
|---|---|---|---|
| C1 | 영업이익 서프라이즈 | 9 | `(op − op_est)/\|op_est\|` · +3%→3 · +10%→6 · +20% 이상→9 |
| C2 | 매출 서프라이즈 | 6 | +2%→2 · +5%→4 · +10% 이상→6 |

> **추정기관 수 `n_estimates` ≥ 2**일 때만 컨센서스로 인정한다. 1개는 컨센서스가 아니다.

#### D. 회계 품질 — 18점 (정기보고서 확정 후에만 측정 가능)

| ID | 항목 | 배점 | 산식 |
|---|---|---|---|
| D1 | 현금흐름 정합성 | 6 | `TTM CFO > 0`→3 · `TTM CFO / TTM OP ≥ 0.5`→+3 |
| D2 | 주식수 희석 | 4 | 발행주식총수 YoY < +2%→4 · < +5%→2 · 그 이상→0 |
| D3 | 운전자본 | 4 | `(매출채권+재고) YoY < 매출 YoY`→4 |
| D4 | 유동성 | 4 | 20일 평균 거래대금 ≥ 10억원→4 · ≥ 5억원→2 |

#### 정규화 규칙 (★ 이 프로젝트에서 가장 중요한 계산 규칙)

측정 불가능한 축은 **0점 처리하지 않고 분모에서 제외한다.**

```python
score_norm = raw_sum / (100 - sum(미측정축_배점)) * 100
```

| 상황 | 측정 축 | 분모 | 비고 |
|---|---|---|---|
| 잠정실적 + 컨센서스 있음 | A+B+C | 82 | `score_flash` |
| 잠정실적 + 컨센서스 없음 | A+B | 67 | `score_flash`, 배지 표시 |
| 확정 + 컨센서스 있음 | A+B+C+D | 100 | `score_final` |
| 확정 + 컨센서스 없음 | A+B+D | 85 | `score_final`, 배지 표시 |

> **왜 0점 처리하면 안 되는가**: 코스닥의 60%는 애널리스트 커버리지가 없다. C축을 0점 처리하면 커버리지 없는 종목이 구조적으로 15점 손해를 보고 상위에서 밀려난다. 그러면 이 시스템은 결국 대형주만 뽑게 되고 — **존재 이유가 사라진다.** SC6(상위 20 중 커버리지 없는 종목 ≥30%)으로 이 규칙이 지켜지는지 상시 감시한다.

#### 4.2-1 투자 매력도 (기업·산업 대표 스코어, 100점)

발굴 목록의 대표 점수는 실적 가속만 나타내는 원점수가 아니라, 산업·기업·가치를 함께 본
**투자 매력도(기업·산업)**다. 현재 가격은 이 점수에 넣지 않고 PRI와 최종 등급에서 별도로 반영한다(ADR 5).
실적 원점수 A~D는 감사·근거용으로 보존하고, 대표 점수는 아래 7축을 측정 가능한 축만 분모에 넣어 계산한다.

| 축 | 배점 | 반영 내용 |
|---|---:|---|
| 산업 성장 | 10 | 같은 분기의 산업별 매출·영업이익 성장 순위 |
| 산업 내 위치 | 10 | 산업 내 매출·이익 성장률·OPM 상대 위치 |
| 실적 | 25 | 기존 A~D 실적 원점수 정규화 |
| 성장 스토리 | 20 | 전망 성장률·TTM 이익 개선·연속 가속 근거 |
| 밸류에이션 | 20 | 동일 산업 내 PER·F.PER 상대 위치(낮을수록 가점) |
| ROE | 8 | 올해·내년 예상 ROE의 동일 산업 내 상대 위치 |
| FCF | 7 | 최근 분기 FCF의 시총 대비 수익률·영업이익 현금전환 |

측정 불가능한 축은 0점이 아니라 분모에서 제외한다. 측정 배점 합계가 60점 미만이면 대표 점수를
판정하지 않는다. FCF는 정밀 수집 범위가 분기마다 다르므로 화면에 **최근 분기 FCF**라고 명시하며,
4분기 누적이라고 추정하지 않는다. 성장 스토리는 LLM 문장이 아니라 구조화된 수치 근거로 계산한다.
이 점수만으로 최종 등급을 정하지 않는다. §4.4에서 PRI와 교차해 현재 가격까지 반영한다.

### 4.3 주가반영도 지수 PRI (0~100, 낮을수록 미반영)

**스코어와 합산하지 않는다. 별도 축으로 병기한다.**

| ID | 항목 | 배점 | 산식 |
|---|---|---|---|
| P1 | 실적 발표~현재 주가 반응 | 20 | 실적 발표 당일 종가 대비 현재 상승·하락률. 양수일수록 발표 실적이 가격에 더 반영됨 |
| P2 | 밸류에이션 | 20 | 네이버 내년 F.PER의 자기 과거 3개년 평균 PER 대비 할증·할인 |
| P3 | PEG(주가 수익 성장 비율) | 20 | 선행 이익 성장 1%당 PER을 같은 투자섹터 피어 중앙값과 비교. 유효 피어가 없으면 결측 |
| P4 | 이익 전망 반영 | 20 | 3·6·12M 상대수익률과 이익전망 변화의 괴리 + 현재 배수를 정당화할 내재 성장률과 컨센서스 성장률의 갭 |
| P5 | 가격 모멘텀·과열 | 20 | MACD·Signal 교차를 일간 차트에 명시하고, 반영도 계산은 중기 상대수익률·RSI 45 방향·5일 수익률·52주 고점 접근의 확인 가능한 값만 사용 |

> **낮을수록 아직 덜 반영됨.** 공개 원자료가 없는 항목은 0점으로 만들지 않고 각 핵심 요인 안에서 측정된 원자료만 정규화한다. 핵심 요인 세 개, 즉 측정 가능 배점 60점 미만이면 PRI 자체를 판정하지 않으며, 80점 미만은 숫자를 숨기지 않고 참고용 경고를 붙인다. 내재 성장률은 할인율·영구성장률을 추측한 DCF가 아니라 **자기 역사 배수로의 3년 정상화 역산**이다. PEG형 비교는 위험·자본효율을 제거하지 못하므로 시장 전체가 아닌 동일 투자섹터 안에서만 보조적으로 쓴다. 과열은 미래 매수자를 예언하지 않고 현재 가격의 단기 쏠림만 측정한다. 발표 직후 5거래일 외국인 수급은 시간축이 달라 이 축에 섞지 않는다.

### 4.4 2축 매트릭스 — 최종 분류 (알림·판단의 결론)

|  | **PRI < 40 (미반영)** | **PRI 40~65 (부분반영)** | **PRI > 65 (선반영/과열)** |
|---|---|---|---|
| **기업·산업 점수 ≥ 75** | ★ **최우선** | ○ **관심** | △ **추격 주의** |
| **기업·산업 점수 60~75** | ○ **관심** | · 관찰 | · 관찰 |
| **기업·산업 점수 < 60** | · 관찰 | · 관찰 | ✕ 제외 |

기업의 질과 현재 가격을 각각 보존한다. 최종 등급은 두 축을 교차해 현재 기준 투자 매력도를
표현하며, PRI를 기업 점수에 산술 합산하지 않는다.

- **텔레그램 ⚡ 즉시 알림: ★ 와 ○ 만.** △와 ·는 대시보드에만 표시한다.
- `base_effect_warning = true`면 등급을 한 단계 낮춘다 (★→○, ○→·).
- `sector_caveat = true`(건설·조선·바이오 등)면 등급은 유지하되 알림 본문에 주의 문구를 붙인다.
- **자동 LLM 분석 대상: 성장 가속 중 알림 등급 ★·○만.** 성장 가속 종목·산업 전수는
  결정론적 스크리너와 대시보드가 계속 보여 주며, △··에는 매일 LLM 비용을 쓰지 않는다.

> **△(기업 고점수·선반영) 종목을 버리지 않는 이유**: 좋은 기업이지만 가격이 앞선 종목은
> **조정 시 담을 후보**다. 기업 점수가 유지된 채 PRI가 떨어지면 자동으로 ○/★로 승격된다.

### 4.5 예상 통과량 (설계 검산)

| 단계 | 추정 | 근거 |
|---|---|---|
| 유니버스 | 1,300종목 | 실측 1,311 |
| 실적 데이터 확보 | ~1,200 | 결측·업종 제외 |
| 게이트 통과 | **~130종목 (약 10%)** | 매출 가속 ~30% × 이익 성장 ~35% |
| 투자 매력도 ≥ 60 | ~70종목 | |
| ★ + ○ | **~30종목/분기** | LLM 분석 대상 |
| ★ | ~10종목/분기 | 최우선 |

시즌 4~5주에 분산되므로 **하루 평균 1~2건 알림**. 피크일에도 상위 15건으로 컷.

---

## 5. 데이터 아키텍처

### 5.1 계층

| 계층 | 소스 | 주기 | LLM | 비용 |
|---|---|---|---|---|
| L0 유니버스 | KIND 상장법인목록 + 네이버 시총 + DART `corpCode.xml` | 1일 1회 | ✗ | $0 |
| L1 이벤트 감지 | DART `list.json` (`corp_cls=Y/K`, corp_code 없이 전체) | 15분(시즌) | ✗ | $0 |
| L2 확정 재무 | DART `fnlttMultiAcnt.json` (**최대 100 corp_code/콜**) | 분기 배치 | ✗ | $0 |
| L2' 잠정 재무 | 잠정실적 공정공시 표 → 규칙 파서, 실패 시 Haiku | 이벤트 시 | 폴백만 | ~$0.012/건 |
| **L2″ 정밀 재무** | DART `fnlttSinglAcntAll.json` (CF 포함) + `stockTotqySttus.json` | **게이트 통과 종목만** | ✗ | $0 |
| L3 컨센서스 | **네이버 증권 기업실적분석 사전 스냅샷** | 주 1회(시즌 전~중) | ✗ | $0 |
| L4 시세 | **한국투자증권 KIS Open API** (1차) / 네이버 시세 API (폴백) + 지수 | 1일 1회 | ✗ | $0 |
| L5 스크리닝 | 순수 함수 (게이트·스코어·PRI·매트릭스) | 이벤트 시 | ✗ | **$0** |
| L6 해석 | Provider Adapter(OpenAI Responses / Anthropic), **구조화 입력만** | ★○ 종목만 | ✓ | Provider·모델별 실측 |
| L7 결과 추적 | 네이버 시세 (D+1/5/20/60) | 1일 1회 | ✗ | $0 |

**설계 원칙 3개**
1. **선별에 LLM을 쓰지 않는다.** DART가 구조화 재무를 무료로 준다. LLM은 해석 전용.
2. **정밀 데이터는 게이트 통과 후에만 수집한다.** 전체 재무제표(종목당 1콜)를 1,300종목에 돌리면 1,300콜이지만, 게이트 통과 130종목만 받으면 130콜이다. 10배 차이.
3. **LLM 입력에 공시 원문 전체를 넣지 않는다.** 숫자는 이미 정확히 DB에 있다.

### 5.2 DART API 사용량 검산

| 작업 | 콜 수 | 비고 |
|---|---|---|
| `corpCode.xml` | 1회/주 | 전체 고유번호 ZIP |
| 최초 10분기 백필 (`fnlttMultiAcnt`) | 13 × 10 = **130콜** | 1,300÷100=13 |
| 분기 갱신 | **13콜/분기** | |
| 정밀 재무 (게이트 통과분) | 종목당 **최대 6콜** | 현재·직전·전년동기·전년연간 전체재무 + 현재·전년동기 주식총수. 이미 측정된 종목은 건너뜀 |
| 공시 폴링 | 15분 × 09:00~18:30(38회) × 3페이지 = **114콜/일** | |
| 문서 원문 다운로드 | 피크일 150~200콜 | |
| **피크일 합계** | **약 350콜/일** | |

OpenDART 일일 한도(널리 인용되는 값 **20,000건/일** — *운영 전 공식 안내 재확인 필요, 추정*) 대비 **2% 미만**.

### 5.3 주요 엔드포인트 (검증 완료)

| 용도 | 엔드포인트 | 핵심 파라미터 |
|---|---|---|
| 공시 검색 | `https://opendart.fss.or.kr/api/list.json` | `corp_cls`(Y/K), `bgn_de`, `end_de`, `page_count`(최대 100). corp_code 미입력 시 조회기간 3개월 제한 |
| 다중회사 주요계정 | `https://opendart.fss.or.kr/api/fnlttMultiAcnt.json` | `corp_code`(쉼표 **최대 100개**), `bsns_year`, `reprt_code` |
| 단일회사 전체 재무제표 | `https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json` | `corp_code`, `bsns_year`, `reprt_code`, `fs_div`(CFS/OFS). `sj_div`로 BS/IS/CIS/**CF** 구분 |
| 주식의 총수 현황 | `https://opendart.fss.or.kr/api/stockTotqySttus.json` | `corp_code`, `bsns_year`, `reprt_code` → `istc_totqy`(발행주식 총수) |
| 문서 원문 | `https://opendart.fss.or.kr/api/document.xml` | `rcept_no` (ZIP 반환) |

`reprt_code`: 11013(1Q) · 11012(반기) · 11014(3Q) · 11011(사업보고서)

### 5.4 시세 소스 — 한국투자증권 KIS Open API를 1차로 쓴다

프로젝트 `.env`에 **KIS Open API 실전계좌 키(`KIS_APP_KEY` / `KIS_APP_SECRET`, `KIS_PAPER_TRADING=false`)가 이미 준비되어 있다.** 공식 API이므로 네이버 스크래핑보다 안정적이고, PRI 계산에 필요한 값(52주 고저·PER·PBR·거래대금)을 한 번에 준다.

| 용도 | 엔드포인트 | `tr_id` |
|---|---|---|
| 접근토큰 발급 | `POST https://openapi.koreainvestment.com:9443/oauth2/tokenP` | — |
| 주식현재가 시세 | `GET /uapi/domestic-stock/v1/quotations/inquire-price` | `FHKST01010100` |
| 기간별 시세(일봉) | `GET /uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice` | `FHKST03010100` |

- 요청 파라미터: `FID_COND_MRKT_DIV_CODE=J`(주식), `FID_INPUT_ISCD`=종목코드 6자리. 일봉은 `FID_INPUT_DATE_1/2`(YYYYMMDD), `FID_PERIOD_DIV_CODE=D`, `FID_ORG_ADJ_PRC=0`(수정주가).
- **유량 제한 실전계좌 초당 20건**(모의계좌는 훨씬 낮음). 1,300종목 × 1콜 = 65초 이상 — **반드시 초당 토큰버킷 스로틀러를 구현**할 것. 1건이라도 초과하면 `EGW00201` 오류가 난다.
- **접근토큰은 유효기간이 있고 재발급 호출 자체에도 제한이 있다.** 발급받은 토큰을 파일/DB에 캐시하고 만료 전까지 재사용할 것. 매 실행마다 새로 받으면 곧 발급이 막힌다.
- ⚠️ **응답 필드명은 반드시 실제 호출 1회로 확인한 뒤 코드에 박을 것.** 유력 후보: `stck_prpr`(현재가) · `prdy_ctrt`(전일대비율) · `w52_hgpr`/`w52_lwpr`(52주 최고/최저) · `per` · `pbr` · `eps` · `hts_avls`(시가총액, 억원 단위) · `acml_tr_pbmn`(누적거래대금). **추정이므로 실측 전에는 신뢰하지 말 것.**
- **폴백**: KIS 장애·토큰 문제 시 네이버 시세 API로 자동 전환. 시세 실패가 스크리닝 파이프라인 전체를 막으면 안 된다(PRI만 미측정 처리하고 정규화).
- 지수(KOSPI/KOSDAQ)도 KIS의 업종/지수 시세 API로 받되, 없으면 네이버로 폴백.

> KIS 계좌 정보(`CANO` 등)는 **주문 API에만 필요**하다. 시세 조회는 앱키/시크릿만으로 된다. 이 프로젝트는 **주문 API를 절대 호출하지 않는다** — 시세 조회 엔드포인트 화이트리스트를 코드에 두고 그 밖은 호출 금지.

---

## 6. DB 스키마 (Supabase 신규 프로젝트)

> HermesCall과의 근본 차이: **`watchlist` 개념이 없다.** 모든 테이블의 앵커는 `code`(6자리 종목코드)이며 FK로 감시목록에 묶이지 않는다. 대상이 "등록된 종목"이 아니라 "시총 하한을 넘는 전 종목"이기 때문이다.

```sql
-- ═══ L0: 유니버스 ═══
CREATE TABLE krx_universe (
  code TEXT PRIMARY KEY,                    -- '005930'
  symbol TEXT NOT NULL,                     -- '005930.KS' / '196170.KQ'
  name TEXT NOT NULL,
  board TEXT NOT NULL,                      -- 'KOSPI' | 'KOSDAQ'
  industry TEXT,                            -- KRX 업종명
  industry_code TEXT,                       -- 업종 코드 (제외 필터용)
  products TEXT,
  market_cap_krw BIGINT,
  corp_code TEXT,                           -- DART 고유번호 8자리 ★ 배치 수집 키
  listed_at DATE,                           -- 상장일 (히스토리 부족 판정)
  is_admin_issue BOOLEAN DEFAULT false,     -- 관리종목/투자주의환기
  is_spac BOOLEAN DEFAULT false,
  is_excluded BOOLEAN DEFAULT false,        -- G3 업종 제외 결과 (캐시)
  exclude_reason TEXT,
  sector_caveat BOOLEAN DEFAULT false,      -- 건설/조선/바이오 등 주의 업종
  refreshed_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX ON krx_universe (corp_code);
CREATE INDEX ON krx_universe (market_cap_krw DESC);

-- ═══ L2: 분기 재무 (핵심) ═══
CREATE TABLE quarterly_fundamentals (
  code TEXT NOT NULL,
  fiscal_year INT NOT NULL,
  fiscal_quarter INT NOT NULL,              -- 1~4 (회계분기)
  fs_div TEXT NOT NULL,                     -- 'CFS' | 'OFS'
  -- 손익
  revenue NUMERIC, gross_profit NUMERIC, op NUMERIC,
  np NUMERIC, np_ctrl NUMERIC, eps NUMERIC,
  -- 성장률 (부호 전환 시 NULL + status_label)
  revenue_yoy NUMERIC, revenue_qoq NUMERIC,
  op_yoy NUMERIC, op_qoq NUMERIC, np_yoy NUMERIC, eps_yoy NUMERIC,
  op_status_label TEXT,                     -- '흑전'|'적전'|'적자축소'|'적자확대'|NULL
  -- 마진
  opm NUMERIC, opm_yoy_delta NUMERIC, opm_qoq_delta NUMERIC,
  gpm NUMERIC, npm NUMERIC,
  -- TTM (계절성 제거용) ★ v2 신설
  ttm_revenue NUMERIC, ttm_op NUMERIC, ttm_opm NUMERIC, ttm_cfo NUMERIC,
  ttm_revenue_qoq NUMERIC, ttm_opm_delta NUMERIC,
  -- 2년 스택 (기저효과 방어) ★ v2 신설
  rev_2y_stack NUMERIC,
  -- 현금흐름·재무상태 (L2″ — 게이트 통과 종목만)
  cfo NUMERIC, capex NUMERIC, fcf NUMERIC,
  receivables NUMERIC, inventory NUMERIC,
  equity NUMERIC, assets NUMERIC, liabilities NUMERIC,
  shares_outstanding BIGINT, shares_yoy NUMERIC,   -- ★ v2 신설
  -- 메타
  source TEXT,                              -- 'dart_periodic'|'dart_provisional'
  is_estimate BOOLEAN DEFAULT false,
  restated BOOLEAN DEFAULT false,
  delta_from_preliminary JSONB,
  disclosed_at TIMESTAMPTZ,
  updated_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (code, fiscal_year, fiscal_quarter, fs_div)
);

-- ═══ L3: 컨센서스 사전 스냅샷 ═══
-- 발표 후에는 (E)가 실적치로 덮여 사라지므로 미리 저장해야 한다
CREATE TABLE consensus_snapshots (
  code TEXT NOT NULL,
  fiscal_year INT NOT NULL, fiscal_quarter INT NOT NULL,
  revenue_est NUMERIC, op_est NUMERIC, np_est NUMERIC, eps_est NUMERIC,
  per NUMERIC, fwd_per NUMERIC,              -- 네이버 최근 확정 / 올해 (E) PER
  roe_est NUMERIC, roe_next_est NUMERIC,     -- 네이버 올해 / 내년 (E) ROE
  roe_next_year INT,
  n_estimates INT,                          -- < 2면 컨센서스로 인정하지 않음
  source TEXT,                              -- 'fnguide' | 'naver'
  snapshot_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (code, fiscal_year, fiscal_quarter, snapshot_at)
);

-- ═══ L1: 공시 이벤트 ═══
CREATE TABLE earnings_disclosures (
  rcept_no TEXT PRIMARY KEY,                -- DART 접수번호 (자연 멱등키)
  code TEXT NOT NULL, corp_code TEXT,
  report_nm TEXT,
  doc_type TEXT,                            -- 'provisional'|'periodic'|'pl_change'
  fiscal_year INT, fiscal_quarter INT,
  disclosed_at TIMESTAMPTZ,
  detected_at TIMESTAMPTZ DEFAULT now(),
  parse_status TEXT,                        -- 'ok'|'llm_fallback'|'failed'
  processed BOOLEAN DEFAULT false
);
CREATE INDEX ON earnings_disclosures (code, disclosed_at DESC);

-- ═══ L4: 시세 스냅샷 ═══
CREATE TABLE price_snapshots (
  code TEXT NOT NULL, snap_date DATE NOT NULL,
  close NUMERIC, chg_pct NUMERIC,
  high_52w NUMERIC, low_52w NUMERIC, pos_52w NUMERIC,
  ret_1m NUMERIC, ret_3m NUMERIC, ret_6m NUMERIC, ret_12m NUMERIC,
  rel_ret_3m NUMERIC,                       -- 소속 지수 대비 초과수익(표시용)
  rel_ret_6m NUMERIC, rel_ret_12m NUMERIC,  -- 상세화면 6·12M 지수대비
  market_cap_krw BIGINT, per NUMERIC, pbr NUMERIC, fwd_per NUMERIC,
  roe_est NUMERIC, roe_next_est NUMERIC, roe_next_year INT,
  per_pctile_3y NUMERIC,                    -- 구버전 표시 호환
  high_52w_drawdown_pct NUMERIC,
  announcement_date DATE, announcement_close NUMERIC, announcement_return_pct NUMERIC,
  per_current_ttm NUMERIC, per_avg_9q NUMERIC, per_avg_quarters INT, per_vs_9q_avg_pct NUMERIC,
  foreign_net_qty_5d BIGINT, foreign_volume_5d BIGINT, foreign_net_ratio_5d NUMERIC,
  rsi_14 NUMERIC,
  avg_value_20d NUMERIC,
  PRIMARY KEY (code, snap_date)
);

CREATE TABLE weekly_prices (                 -- 실제 거래일 기준 ISO 주 마지막 종가
  code TEXT NOT NULL, trade_date DATE NOT NULL, close NUMERIC NOT NULL,
  refreshed_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (code, trade_date)
);

CREATE TABLE index_snapshots (               -- 상대수익률 계산용
  index_name TEXT NOT NULL,                  -- 'KOSPI' | 'KOSDAQ'
  snap_date DATE NOT NULL, close NUMERIC,
  PRIMARY KEY (index_name, snap_date)
);

-- ═══ L5: 스크리닝 결과 ═══
CREATE TABLE screen_results (
  code TEXT NOT NULL, fiscal_year INT NOT NULL, fiscal_quarter INT NOT NULL,
  -- 게이트
  gate_passed BOOLEAN, gate_detail JSONB,   -- {g0,g1,g2,g3 + 각 근거 수치}
  base_effect_warning BOOLEAN DEFAULT false,
  turnaround BOOLEAN DEFAULT false,
  -- 스코어 (raw = 정규화 전, 사후 가중치 재계산용으로 반드시 저장)
  raw_a1 NUMERIC, raw_a2 NUMERIC, raw_a3 NUMERIC, raw_a4 NUMERIC,
  raw_b1 NUMERIC, raw_b2 NUMERIC, raw_b3 NUMERIC, raw_b4 NUMERIC,
  raw_c1 NUMERIC, raw_c2 NUMERIC,
  raw_d1 NUMERIC, raw_d2 NUMERIC, raw_d3 NUMERIC, raw_d4 NUMERIC,
  score_a NUMERIC, score_b NUMERIC, score_c NUMERIC, score_d NUMERIC,
  score_flash NUMERIC,                      -- 잠정 시점 (A+B+C 정규화)
  score_final NUMERIC,                      -- 확정 후 (A+B+C+D 정규화)
  score_delta NUMERIC,                      -- final − flash
  has_consensus BOOLEAN,
  pctile_in_quarter NUMERIC,                -- 분기 내 백분위
  -- 주가반영도
  pri NUMERIC, pri_detail JSONB,
  -- 최종 분류
  grade TEXT,                               -- '★'|'○'|'△'|'·'|'✕'
  computed_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (code, fiscal_year, fiscal_quarter)
);
CREATE INDEX ON screen_results (fiscal_year DESC, fiscal_quarter DESC, score_flash DESC);

-- ═══ L6: LLM 분석 ═══
CREATE TABLE analyses (
  id BIGSERIAL PRIMARY KEY,
  code TEXT NOT NULL, fiscal_year INT, fiscal_quarter INT,
  model TEXT, cost_usd NUMERIC,
  payload JSONB,                            -- §7.2 스키마
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (code, fiscal_year, fiscal_quarter)
);

-- ═══ L7: 결과 추적 ★ v2 신설 — 이게 없으면 시스템을 검증할 수 없다 ═══
CREATE TABLE outcome_tracking (
  code TEXT NOT NULL, fiscal_year INT NOT NULL, fiscal_quarter INT NOT NULL,
  announce_date DATE,
  grade_at_announce TEXT, score_at_announce NUMERIC, pri_at_announce NUMERIC,
  ret_d1 NUMERIC, ret_d5 NUMERIC, ret_d20 NUMERIC, ret_d60 NUMERIC,
  excess_d1 NUMERIC, excess_d5 NUMERIC, excess_d20 NUMERIC, excess_d60 NUMERIC,
  updated_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (code, fiscal_year, fiscal_quarter)
);

-- ═══ 운영 ═══
CREATE TABLE notifications (
  id BIGSERIAL PRIMARY KEY,
  code TEXT, kind TEXT,                     -- 'flash'|'daily'|'budget'|'upgrade'|'technical_setup'
  fiscal_year INT, fiscal_quarter INT,
  sent_at TIMESTAMPTZ DEFAULT now(), payload JSONB,
  UNIQUE (code, fiscal_year, fiscal_quarter, kind)   -- ★ 중복 발송 차단
);

CREATE TABLE cost_log (
  id BIGSERIAL PRIMARY KEY, model TEXT,
  input_tokens INT, cache_write_tokens INT, cached_tokens INT, output_tokens INT,
  cost_usd NUMERIC,
  env TEXT DEFAULT 'prod',                  -- ★ 개발 실행이 운영 상한을 먹지 않도록
  created_at TIMESTAMPTZ DEFAULT now()
);

-- ═══ RLS (HermesCall과 동일 원칙) ═══
-- 전 테이블 ENABLE, cost_log 제외 anon SELECT 정책. 쓰기는 service_role 서버사이드만.
```

**HermesCall의 미해결 과제 3개를 스키마에 미리 반영했다**
1. `notifications`의 `UNIQUE(code, fy, fq, kind)` — 재시도 중복 발송 차단
2. `cost_log.env` — 개발 실행이 운영 일일 상한을 잡아먹던 문제 (HermesCall CLAUDE.md에 "아직 미구현"으로 남아 있음)
3. `rcept_no` PK — NULL 섞인 복합 UNIQUE가 멱등성을 깨던 문제 회피

---

## 7. LLM 분석

현재: 기업·산업·시장·전략 및 과거 분기는 사용자가 분석 버튼으로 접수한 작업만 Pro 로그인 Codex로 작성→검수→저장한다. 신규 공시는 원자료·정량 선별과 갱신 필요 표시만 바꾼다. API/Batch/Claude 자동 단계는 비활성이다. 동일 종목·분기·근거는 재사용하며 명시적 강제 재분석은 별도 선택한다. 한도 대기와 실행·게시 체크포인트는 로컬 영속 장부로 재개한다.

### 이전 API 설계 기록 (ADR50으로 비활성)

자동 유료 대상은 **성장 가속 종목 중 투자 알림 등급 ★·○만**이다. 한 분기 분석은
다음 세 번을 최대치로 삼되, 해당 이벤트와 실제 정보 변화가 있을 때만 호출한다(ADR 11).

1. `(1단계) 잠정실적 발표` — 잠정실적이 수집되자마자 초기 분석
2. `(2단계) 정기보고서 공시` — 같은 분기의 분기·반기·사업보고서 확정 재무와 발췌 반영
3. `(3단계) 리포트 창 종료` — 2단계 공시 뒤 **KOSPI 실제 5거래일**이 지난 시점에,
   최근 10달력일 내 증권사 리포트를 공개 웹검색으로 확인해 한 번 최종 분석

종목 상세의 **LLM 분석 버튼**은 자동 대상 밖의 종목도 현재 평가 분기 기준으로 단건 요청할
수 있다. Vercel은 장시간 모델 호출을 직접 실행하지 않고 private Supabase 큐에 접수하며,
GitHub 5분 예약 worker와 PC가 켜진 동안의 Windows 1분 worker가 비용 가드 뒤에서 처리한다. 최근 24시간 접수 상한과 종목·분기별 7일
재요청 간격을 적용한다. 일·월 사용량 소진 시 `deferred`로 보존하고 갱신 뒤 자동 재개한다.
즉시 분석은 Anthropic strict grammar의 내부 크기 제한을 피하도록 검색 전용 선택 필드를 뺀
필수 Canonical 계약을 사용한다. 생성 뒤에는 자동 배치와 같은 전체 스키마 검증을 통과한 결과만
저장한다. 웹검색 응답이 구조 검증 실패 또는 출력 상한에 걸리면 공시 발췌를 압축한 strict 계약으로
딱 한 번 자동 복구하고, 복구 실패는 반복 과금하지 않는다. Provider가 재개 UTC를 명시한 사용량
제한은 `failed`가 아니라 `deferred`로 저장하고 그 시각 전에는 다시 호출하지 않는다.

3단계 검색은 증권사 공식 리서치센터·회사 IR·공시 원문에서 시작한다. Telegram 채널·게시물·첨부는 분석 소스에서 제외한다. 발행 증권사·제목·
발행일·실제 검색 결과 URL을 확인한 항목만 저장한다. 텔레그램은 발견 경로이며 연결된 증권사
원문과 공시를 사실 판단에서 우선한다. 컨센서스 변화가 없어도 3단계는 한 번 수행하되, 시세·
시가총액·PRI 변화만으로는 유료 분석을 다시 열지 않는다(ADR 13).

### 7.1 입력

상한은 `LLM_INPUT_TOKEN_BUDGET` — 값은 §7.3 가드레일을 보라(여기에 숫자를 적지 마라 · T82).
아래 토막 수치는 **실측 근사치**이고, `analyze()`가 실제로 강제하는 것은 그 상수뿐이다.

> ⚠ 2026-08-23까지 이 제목은 "총 5,000토큰 이내"였는데 **아무 데서도 검사되지 않았고**
> 실제 입력은 발췌 없이도 10,300토큰이었다 — 문서와 현실이 2배 어긋난 채였다(T97).

```
[시스템 프롬프트 — cache_control: ephemeral] ~5,600토큰
  분석 프레임 · 출력 JSON 스키마 · 한국 시장 맥락 · 판단 기준
  ★ 종목마다 바뀌는 내용을 절대 넣지 말 것 (캐시가 통째로 깨진다)

[유저 메시지] ~4,000토큰
  0) 데이터 기준일  이 날짜 이후의 사건은 입력에 없다고 모델에게 명시 (T101)
  1) 기본정보    종목명·코드·업종·주요제품·시총·상장일
  2) 8분기 표    매출/YoY/QoQ · 영업이익/YoY · OPM/YoY%p · EPS · TTM 매출·OPM · FCF
  2-1) 절대 증감   대상 분기의 매출·영업이익 YoY/QoQ 원 단위 차액(Python 계산)
                 정확한 비교 분기가 없으면 None. 가까운 분기로 대체하지 않는다.
 2-2) 잠정→확정  같은 분기의 잠정치와 DART 확정치 차이. 부호 전환 구간은 증감률 없이
                 절대 차이만 제공한다. 분석 payload에는 preliminary/final 단계를 기록한다.
  3) 판정 결과   게이트 통과 여부 + A/B/C/D 축별 점수와 근거 수치
                 + base_effect_warning + sector_caveat
  4) 컨센서스    매출/영업이익/EPS 추정치와 서프라이즈 % (없으면 "커버리지 없음" 명시)
                 시점 이력 중 `snapshot_at` 최신 행만 사용한다. PostgREST 첫 행은 순서 계약이
                 아니므로 replay 입력으로 쓰지 않는다.
 4-1) 3단계 최종 정기보고서 공시일 기준 snapshot과 실제 5번째 KOSPI 거래일 snapshot의
                 연간·향후 분기 컨센서스 변경값 + 공시 뒤 최근 10달력일 증권사 리포트 웹검색.
                 지정 텔레그램 2곳 우선, 발행일·직접 URL을 검증한 항목만 사용한다.
  5) 주가        현재가·실적발표 반응·전망 괴리·12M 이익/멀티플 분해·내재 성장률 갭·
                 자기 역사/피어 성장단가·중기 상대수익·단기 과열·PRI 분해
                 + 네이버 기업실적분석의 올해 연간 (E) PER·내년도 연간 (E) PER
                 + **분기말 종가 추이**(등락률을 우리가 계산해 준다 — 모델에게
                 산수를 시키면 틀린 값이 본문에 인용된다 · T101)
 6) 공시 발췌   매출·수주 / 원재료·설비 / 주요제품 / 주요계약·연구개발 4개 절
                 길이 상한은 §7.3 가드레일을 보라 (여기에 숫자를 적지 마라 — T82)
                 맨 앞에 [출처: YYYY년 N분기 정기보고서] 라벨을 붙인다 (T99)
 6-1) 최근 공시  공시명 + 접수일 (발췌가 '내용'이면 이건 '무엇이 언제 나왔는가'다).
                 트리거의 expected_date를 잡는 기준이 된다 (T101)
 7) 업종 비교   동일 KRX 업종 상위 5개사의 시총·최신 평가 분기 매출·영업이익·OPM,
                 네이버/FnGuide 올해 예상 PER·ROE와 내년도 예상 PER·ROE
```

3단계에는 직전 4개 분기 정기보고서의 최신 정정본에서 제한 발췌와 접수번호 기반 DART
직접 링크를 추가한다. 이 1차 출처의 당시 주장과 이번 분기의 매출·영업이익·OPM을 대조하며,
숫자로 가시화되지 않으면 `판정불가`로 남긴다. 지정 텔레그램 2곳과 공개 웹검색은 최신
리포트·인터뷰 발견에 쓰고, 모든 리포트와 내러티브 판단에는 화면에 보이는 출처를 남긴다.

> **공시 원문 전체를 넣지 마라.** 숫자는 이미 우리가 정확히 갖고 있다. LLM에게 숫자를 다시 읽히면 비용과 오류가 함께 늘어난다. LLM의 역할은 **"이 숫자 패턴이 무엇을 의미하고, 다음 1~4개 분기에 무엇이 숫자로 확인되어야 하는가"**다.

분기 입력은 DB의 단순 최신 8개가 아니라 **요청 분기를 끝점으로 하는 최근 8개**다.
요청 분기 행이 없으면 분석을 중단한다. 과거 replay에 요청일 이후 분기가 섞이면 모델이
당시 알 수 없던 실적을 보고도 정상 응답을 만들어 미래정보 누수가 드러나지 않는다(T112).
절대 증감액은 원 단위로 계산한 뒤 표시만 억원으로 반올림하며, LLM은 표시된 원값끼리
다시 빼지 않는다(T110).

canary 실험 요청의 과거·현재 사실 숫자는 `[[F001:+595.1억원]]`처럼 인라인 참조를 붙인다.
모델은 전체 표식을 그대로 복사하거나 `[[F001]]`만 반환하며, 저장 전 프로그램이 입력의
정확한 표시값으로 복원한다. 입력에 없는 참조와 값이 바뀐 전체 표식은 실패다. 참조 없이
직접 쓴 숫자는 기존 동일 단위 grounding gate에서 입력과 정확히 같거나 허용된 표시 반올림인지
검사하며, 단위 환산과 새 계산은 계속 실패다. 미래 시나리오 조건과 risk watch
metric의 임계값은 투자 판단이므로 이 참조 계약에서 제외한다(ADR 10). 참조 계약이 없던
과거 request snapshot은 재현성을 위해 그대로 평가하고 소급 변환하지 않는다(T111).
OPM YoY·QoQ 변화처럼 서술에 필요한 계산값은 모델이 새로 계산하지 않도록 Python이 결정론적으로
입력에 제공한다. 첫 실제 Anthropic 검증에서 발견된 미근거 `+4.2%p`도 이 경계로 옮겼다.
세 차례 canary가 모두 quality=false였으므로 참조 계약은 운영 `analyze()` 기본 요청에 적용하지
않는다. 운영은 기존 직접 숫자 입력+동일 단위 grounding gate를 유지하고, 참조 구현은 canary에서만
명시적으로 활성화한다. 운영 응답의 사실 필드에 입력으로 검증되지 않는 숫자가 있으면 그 숫자
토큰만 `[검증 불가 수치 삭제]`로 치환하고 정성 해석은 보존한다. 삭제 목록은 `_heimdallr` 메타와
화면에 남긴다. 같은 응답을 재결제해도 숫자 순응이 개선된다는 보장이 없기 때문이다(ADR 12).

LLM의 **현재가**는 PRI·52주 위치와 같은 시점 계약을 가진 최신 `price_snapshots` 한 값을
canonical source로 쓴다. `quarter_prices`는 과거 분기말 종가만 제공하고, 현재 달력분기 행은
snapshot의 `close`·`snap_date`로 대체한다. `quarter_prices.trade_date`가 snapshot보다 더
최신이면 어느 값을 맞다고 추측하지 않고 분석을 차단한다(T115). 이는 DB·대시보드 표시를
바꾸는 규칙이 아니라 LLM 입력의 DATA→VALIDATION 경계다.

### 7.2 출력 스키마 (Provider 강제 Structured JSON)

```jsonc
{
  "one_line_thesis": "왜 지금 이 종목을 봐야 하는지 한 문장",
  "why_now": "2~3문장",
  "growth_engine": {
    "drivers": ["가격 인상"|"물량 증가"|"신규 고객"|"신제품"|"지역 확장"|"CAPA 확대"],
    "structural_or_temporary": "structural" | "temporary",
    "evidence": "실적으로 확인되고 있는 근거 (숫자 포함)"
  },
  "acceleration_quality": {
    "is_genuine": true,
    "base_effect_assessment": "전년동기 기저가 정상인지에 대한 판단",
    "sustainability_quarters": 3          // 가속이 이어질 것으로 보는 분기 수
  },
  "triggers": {
    "within_3m": [{"event": "...", "verifiable_metric": "...", "expected_date": "2026-11"}],
    "within_6m": [ ... ]
  },
  "price_position": {
    "verdict": "매력적" | "적정" | "부담" | "과열",
    "reason": "...",
    "priced_in": ["이미 반영된 것 2개"],
    "not_priced_in": ["아직 반영 안 된 것 2개"]
  },
  "scenarios": {
    "bull": {"probability": 0.25, "condition": "...", "implication": "..."},
    "base": {"probability": 0.55, "condition": "...", "implication": "..."},
    "bear": {"probability": 0.20, "condition": "...", "implication": "..."}
  },
  "risks": [
    {"risk": "...", "likelihood": "높음|중간|낮음", "impact": "큼|중간|작음", "watch_metric": "..."}
  ],
  "broker_reports": [
    {"publisher": "증권사", "title": "리포트명", "published_at": "YYYY-MM-DD",
     "channel": "발견 경로", "url": "실제 검색 결과 URL", "key_point": "분석을 바꾼 논점"}
  ],
  "narrative_verification": [
    {"claim": "지난 4개 분기 당시 경영진 주장", "source_title": "원문", "source_date": "YYYY-MM-DD",
     "url": "검증된 직접 URL", "verdict": "실현|진행중|미실현|판정불가", "evidence": "이번 분기 실적 대조"}
  ],
  "next_data_to_watch": ["다음 분기에 반드시 확인할 지표 3개"],
  "how_i_could_be_wrong": "이 판단이 틀릴 수 있는 이유"
}
```

> 사용자의 15단 분석 프레임 중 **정량 부분(분기 실적·경쟁사 비교·밸류에이션)은 DB에서 이미 계산되어 대시보드에 그대로 표시**되고, LLM은 정성 해석(투자 아이디어·트리거·주가 위치·시나리오·리스크)만 담당한다. 비용과 신뢰도를 동시에 잡는 방법이다.

**Provider 경계(ADR 9)** — Canonical 스키마와 화면 payload는 Provider와 무관하다.
OpenAI는 Responses API Structured Outputs, Anthropic은 tool use로 같은 계약을 만든다.
현재 운영 기본값은 Anthropic이며, OpenAI는 동일 replay와 승인된 canary 뒤 Primary로
전환한다. 모델명·단가가 없으면 호출 전에 차단하고 Provider 실패를 조용히 폴백하지 않는다.

### 7.3 가드레일

```
MONTHLY_COST_CEILING_USD = 27     # 2026-08-26 개정 (24 → 27 · 발송등급 88종목 완주)
DAILY_ANALYSIS_LIMIT     = 120    # 2026-08-26 개정 (80 → 120 · 88종목 당일 완주)
max_tokens               = 16384  # 2026-08-24 개정 (12288 → 16384 · 출력 중앙 4,989)
EXCERPT_BUDGET_CHARS = 2400       # 수집기 예산
EXCERPT_MAX_CHARS = 2600          # 2026-08-24 개정 (2000 → 2600 · T100)
LLM_INPUT_TOKEN_BUDGET = 16000    # 2026-08-24 개정 (14000 → 16000 · 실측 최대 13,768)
```

**2026-08-24 개정 근거 (실측)** — 수집기 2,400자 / 분석기 2,000자로 **두 값이 어긋나
있어** 저장된 발췌 453건 중 **428건(94%)이 평균 432자씩 버려지고 있었다.** 잘려나간
것은 언제나 마지막 절 `주요계약 및 연구개발활동` — 수주계약·국책과제가 적힌,
발췌를 도입한 이유 그 자체인 절이다. 두 값을 `constants.py` 한 곳에서 유도하고
`tests/test_excerpt_budget.py`가 `분석기 상한 > 수집기 예산` 부등식을 지킨다.

**2026-08-17 개정 근거 (실측)** — 세 값을 함께 고쳤다. `src/config/constants.py`가
유일한 출처이고 `tests/test_cost_guard.py`가 이 문서와 대조한다.

- **실링 8 → 12**: 분석 범위를 게이트 통과 **전부**(238종목)로 넓혔다(A′+B).
  실측 단가 캐시히트 $0.0315 · 미스 $0.0363 → 분기 $7.51.
  실링 $8이면 94%로 빠듯해 텔레그램 재질의가 겹치면 월중에 막힌다. $12면 63%다.
  ※ 전체 1,112종목은 $35(292%)이고 탈락 782종목 해석의 효용이 낮아 **보류**했다.
- **일 상한 20 → 80**: 20이면 배치가 며칠로 쪼개져 **매일 첫 건이 캐시 미스**가 된다.
  실제 병목은 시간이다 — 호출당 36~56초라 `--max-seconds`가 먼저 걸린다(T73).
- **max_tokens 8192 → 12288**: 실측 78건 중 **2건(3%)이 상한에 닿아 잘렸다**.
  잘린 건은 저장하지 않지만 **비용은 발생한다**($0.0857씩 · 전체의 6% 낭비).
  출력 중앙값이 2,928토큰(상한의 36%)이라 상한을 올려도 평균 비용은 거의 안 오른다 —
  모델은 필요한 만큼만 쓴다.

- `stop_reason == "max_tokens"`면 **명시적으로 실패 처리**한다. 잘린 JSON을 저장하면 대시보드가 나중에 500을 낸다.
- 성공 응답의 미근거 사실 숫자는 토큰만 제거하고 정성 해석을 보존한다. 구조·잘림 실패는
  `(단계, 근거 hash)`를 기록하며 같은 근거로 자동 재호출하지 않는다. 새 잠정·확정·컨센서스
  근거가 들어오면 hash 또는 단계가 달라져 다시 열리고, 수동 복구는 별도로 실행할 수 있다.
- Provider의 strict structured output 뒤에도 Canonical schema를 전 깊이 재검사한다. 중첩 타입·
  required·enum·추가 필드뿐 아니라 정확한 `placeholder` filler도 저장하지 않는다(T125).
- 월 실링 도달 시 큐로 이월하고 텔레그램으로 통지한다.
- `check_budget()`은 `cost_log where env='prod'`만 집계한다.
- **가격 상수**: Sonnet 5 입력 $2 / 출력 $10 / 캐시읽기 $0.20 per MTok (2026-08-13 확인). **날짜 기준 가격 전환 로직을 넣지 마라** — HermesCall이 2026-09-01 $3/$15 전환을 넣어 두었으나 Anthropic 공식 확인 결과 인상은 시행되지 않았다.

### 7.4 Provider offline replay 평가

Provider 전환은 같은 `AnalysisInput`·시스템 프롬프트·JSON Schema로 생성된 **저장 결과**를
`src.analysis.eval_run`에서 비교한 뒤에만 검토한다. 평가기는 외부 API·DB·LLM judge를
호출하지 않는다. synthetic fixture는 평가기 회귀 검증용일 뿐 Provider 우열의 근거가 아니다.

| 축 | 배점 | 실패 예시 |
|---|---:|---|
| 재귀 스키마 | 25 | 중첩 객체가 문자열로 반환됨(T103) |
| 사실 숫자 근거 | 25 | 입력에 없는 과거 실적·주가·PER 숫자 |
| 핵심 근거 커버리지 | 20 | replay가 지정한 매출·OPM·흑전·수주 근거 누락 |
| 트리거 시점 | 15 | 기준일보다 과거이거나 3/6개월 창 밖 |
| 검증 가능성 | 15 | 숫자·공시·운영지표 없이 “개선 기대”만 씀 |

```
LLM_EVAL_MIN_SCORE = 80
LLM_EVAL_MIN_EVIDENCE_COVERAGE = 0.75
LLM_EVAL_MIN_DIMENSION_EVIDENCE_COVERAGE = 0.50
LLM_CANARY_MAX_COST_USD = 0.15
LLM_CANARY_MAX_OUTPUT_TOKENS = 9100
```

총점이 높아도 **스키마 오류, 입력에 없는 사실 숫자, 과거/범위 밖 트리거는 하드 실패**다.
핵심 근거는 단순 전체 언급률뿐 아니라 `실적 개선 원인 · 지속성 · 주가 미반영 · catalyst ·
risk` 다섯 투자판단 영역별로 측정한다. 근거가 엉뚱한 출력 필드에 있어도 세지 않으며,
한 영역이라도 50% 미만이면 전체 평균이 높아도 품질 통과가 아니다. 실제 사례집은 최소
4건으로 `★/○ × 컨센서스 유/무` 네 셀, 턴어라운드/비턴어라운드 가속화, 3개 이상 업종을
모두 포함하기 전에는 대표성을 확보했다고 선언하지 않는다.
같은 사실 숫자 검사는 offline 평가에만 머물지 않고 운영 `analyze()`와 canary의 **저장 전
VALIDATION gate**로도 강제한다. `one_line_thesis`·실적 원인/효과·성장 근거·주가 설명처럼
과거/현재 사실을 말하는 필드의 숫자는 실제 request에 같은 단위로 있어야 한다. 공시의
`백만원`을 모델이 `억원`으로 환산한 값도 새 숫자다. 반면 Bull/Base/Bear 조건과 risk
watch metric의 미래 임계값은 INVESTMENT JUDGMENT이므로 이 사실 숫자 gate에서 제외한다(T114).
위반 결과는 비용이 이미 발생했더라도 DB에 저장하지 않으며, canary는 usage·비용·raw payload와
실패 이유를 보존한다.
저장 gate에서 실패했더라도 유료 응답의 raw payload가 보존됐다면 offline replay 평가 대상이다.
이때 `execution_status=failed`를 결과에 남기고, 정정 평가 점수가 높아도 `canary_eligible=false`와
`comparison_ready=false`를 유지한다. 평가기의 오탐 수정은 과거 raw payload를 바꾸지 않는다.
비용이 기록되지 않은 후보는 비용 통과를 `False`가 아니라 `None`으로 남긴다. 모든 replay에
동일한 Provider가 정확히 한 번씩 있어야 평균 비교가 가능하며, 동점이면 승자를 만들지 않는다.
각 실측 후보는 호출 순간의 Canonical `request_snapshot`(system prompt·user message·schema·
출력 상한·reasoning·web 설정), 그 SHA-256, `AnalysisInput` SHA-256을 함께 저장한다. 평가기는
최신 builder로 요청을 다시 만들지 않고 **저장 snapshot의 message와 schema만** 사용한다.
snapshot 누락·변조·input hash 불일치는 점수를 참고용으로만 남기고 `canary_eligible=false`,
`comparison_ready=false`로 처리한다. Provider 비교에서는 모델 ID만 제외한 요청 계약 hash가
같아야 한다(T111).
승인 전 canary 계획은 1종목·웹 검색 OFF·외부 저장 OFF·최대 **$0.15**다. 이는 실행 승인이
아니며 모델명과 공식 단가가 확정되지 않으면 기존 가드가 호출 전에 차단한다.
승인 계획은 request snapshot·input hash뿐 아니라 **모델 단가·입출력 상한·비용 하드캡**을
포함한 `plan_sha256`으로 고정한다. 실제 `call`은 승인된 hash와 현재 계획이 같을 때만
token-count를 호출한다. prompt/schema/단가/상한이 바뀌면 외부 호출 0회로 차단한다(T113).
plan v2는 Provider도 hash에 포함하고 SDK 자동 재시도를 0으로 고정한다. 입력 16,000토큰이
전부 가장 비싼 cache-write 단가로 계산돼도 출력 9,100토큰을 합친 최악비용은 Terra
**$0.1492**, Sonnet 5 **$0.131**다. 이 계산은 생성 후 평가가 아니라 생성 전에 요청을
차단한다(T106).
품질 원인 분리 canary는 운영 `LLM_EFFORT`를 바꾸지 않고 plan에 별도 effort를 고정할 수 있다.
effort도 request snapshot과 `plan_sha256`에 포함되어 승인 뒤 바뀌면 호출 전에 차단된다.

2026-08-29 실제 4-case canary에서 OpenAI 평균은 **84.64**, Anthropic은 **46.07**이었으나
양쪽 모두 품질 통과 **0/4**다. Anthropic 1건은 canary 출력 상한에서 잘렸고 나머지는 입력에
없는 계산·반올림·단위 환산 숫자로 저장 차단됐다. HJ의 과거 OpenAI snapshot은 현재 요청
계약과도 달라 `comparison_ready=false`이며, 이 수치로 Provider 승자나 Primary 전환을
선언하지 않는다.
같은 단위의 금액과 100% 이상 큰 성장률은 한 자리 소수를 정수로 정상 `ROUND_HALF_UP`
표시한 경우만 허용한다. 100% 미만 비율·OPM·%p는 0.1 차이가 판정을 바꿀 수 있어 정확한
입력 표기를 요구하며, 단위 환산과 새 계산은 계속 금지한다(T123).
출력 직전 숫자 자체감사 문단만 추가하는 접근은 2026-08-29 롯데정밀화학 동일 replay에서
unsupported 6→8, 점수 65.00→63.57로 악화돼 폐기했다(T124). 프롬프트 지시를 반복하는 것을
숫자 정확성 해결책으로 간주하지 않으며, 저장 gate를 계속 강제한다.
canary 실험 요청은 사실 숫자를 인라인 참조로 바꾸고 모델이 전체 표식을 그대로 복사하거나 축약
참조를 반환하게 한다(ADR 10). 프로그램이 참조를 원문 숫자로 복원한 뒤 같은 저장 gate를
다시 적용하므로, 참조 계약은 기존 검증을 대체하지 않고 그 앞에 놓인다. 2026-08-30 첫 실제
롯데정밀화학 검증은 정확한 전체 표식 68회와 미근거 계산값 `+4.2%p` 1개를 확인했다. 후자는
결정론 입력으로 옮겼다. low-effort v2는 숫자 오류 0건이나 filler 11곳으로 26.43점, medium은
filler가 사라졌지만 참조값 3개 변조·unsupported 5건으로 63.57점이었다. 3회 모두 실패했으므로
운영 승격·4종목 확대·Provider 전환을 하지 않는다.

---

## 8. 텔레그램 (@Heinmdallr_bot — Heimdallr 전용)

### 8.1 절대 규칙

**`setWebhook`을 호출하지 마라.** 텔레그램은 봇당 웹훅 1개만 허용하고, 새로 등록하면 이전 것이 에러 없이 덮어써진다.

Heimdallr 전용 봇 ID는 `8933940541`이다. HermesCall 공유 봇 ID `8605695587`으로는 `getUpdates`를 금지한다. 수신은 Windows의 `HeimdallrTelegramListener` 1분 작업 한 곳만 담당한다. GitHub Actions `telegram_listen` 잡은 실행하지 않는다. 로컬 Kairos 수집기는 Supabase 큐만 읽는다. 인증된 개인 채팅의 기업명·코드 또는 산업명 단독 입력에는 짧은 실적 리포트 대신 접수 상태·예상 시간만 회신한다. `/status`는 분석을 시작하지 않고 최근 작업 상태와 실패 원인을 조회한다.

텔레그램 `web_app` 메뉴는 작은 내부 창을 강제하므로 사용하지 않는다. 일반 HTTPS 대시보드 버튼을 개인 채팅 상단 고정 메시지로 만들고, 메뉴 버튼은 기본형으로 되돌린다. 수신기 시작 때 현재 고정 메시지를 확인해 같은 URL이면 재발송하지 않는다.

단, `/api/telegram/lookup` 엔드포인트는 미리 만들어 둔다 — 나중에 HermesCall 웹훅에서 폴백 체이닝(watchlist에서 못 찾으면 Heimdallr로 넘김)을 붙일 때 HermesCall 쪽 5줄만 고치면 되고, 안 쓰더라도 대시보드 자체 검색에 재사용된다.

### 8.2 발송 rate limit

같은 채팅방 기준 대략 초당 1건이 한도다. 반드시 구현할 것:
- 연속 발송 사이 **1초 간격**
- 429 응답의 `retry_after`를 존중하는 백오프 (3회 재시도)
- 발송 실패해도 파이프라인은 계속 진행 (DB에 이미 저장되어 대시보드로 확인 가능)
- 메시지 4,096자 제한 — 초과 시 상위 N개로 자르고 "외 M종목" 표기

### 8.3 ⚡ 즉시 알림 (★ / ○ 만)

> 아래 수치는 **레이아웃 설명용 가상 예시**다.

```
🛡️★ 실적 가속 · 스코어 82 · 주가반영 31 (미반영)

📌 리노공업 (058470 · KOSDAQ)
   반도체 검사 소켓 · 시총 2.4조

📊 2026 2Q (잠정)
   매출     892억  YoY +34.2%  (전분기 +18.1% → 가속 ▲16.1%p)
   영업이익 341억  YoY +58.7%
   OPM      38.2%  YoY +5.9%p  · TTM OPM +2.4%p
   EPS      2,180원 YoY +61.3%

✅ 게이트 통과 · 기저효과 경고 없음 (TTM 매출 사상 최고)
🎯 A 가속 28/35 · B 수익성 27/32 · C 서프 12/15 · (D 확정치 대기)
   raw 67/82 → 정규화 82점
📈 컨센 대비  매출 +6.2% / 영업이익 +14.8% (추정기관 4)

📉 주가반영도 31/100
   3M 상대수익률 +2.1%p · 52주 위치 58% · PER 3년밴드 41%
   → 실적 가속 대비 주가가 아직 따라오지 않음

💡 HBM 테스트 소켓 물량이 본격 반영된 첫 분기.
   가동률 상승에 따른 영업레버리지가 OPM +5.9%p로 확인됨.
   가속 지속 전망: 3개 분기

🔔 3개월 내 트리거
   · 3Q 가이던스 (10월 말) — 매출 950억 상회 여부
   · 주요 고객사 HBM4 양산 일정 확정
⚠️ 리스크: 고객 집중도 (상위 2사 비중 추정 60%+) · 발생가능성 중간 / 영향 큼

🔗 https://heimdallr-call.vercel.app/stock/058470
```

### 8.4 📊 일일 요약 (17:30 KST)

```
🛡️📊 2026-08-13 발굴 요약

실적 공시 87건 · 게이트 통과 12 · ★2 ○3 △1

등급  종목            기업점수 반영도  매출YoY   OPM YoY
 ★   리노공업          82     31    +34.2%   +5.9%p
 ★   에스티아이         78     28    +51.0%   +4.2%p
 ○   HPSP             74     44    +28.4%   +3.1%p  ⚠컨센없음
 △   ○○테크          80     72    +42.1%   +6.0%p  (선반영)

🔗 https://heimdallr-call.vercel.app
```

### 8.5 🔄 승격 알림 (주 1회, 월요일)

△(기업 고점수·선반영) 종목의 PRI가 하락해 ○/★로 승격되면 알린다. **조정 시 담을 종목**을
놓치지 않기 위한 장치다.

### 8.6 📈 5·20일선 + MACD 상향 접근 알림 (평일 17:30 KST)

LLM 없이 결정론적으로 다음 조건을 모두 만족한 종목만 **매수 관찰** 알림으로 보낸다.

1. 출처·기준일이 명시된 세부산업의 향후 3년 CAGR이 **15% 이상**이고, 같은 투자 섹터의 매출·영업이익 YoY 중앙값도 2개 분기 연속 양수·상승하며 분기당 표본이 5종목 이상이어야 한다. CAGR 미측정 산업은 0%로 채우지 않고 제외한다.
2. 기업의 매출·영업이익 YoY가 각각 최근 2개 분기 연속 상승하고 현재 영업이익이 양수이며, 최근 분기 OPM이 직전 분기보다 상승해야 한다. 부호 전환 구간은 영업이익 YoY를 만들 수 없으므로 초기 흑전을 이 조건의 우회로로 쓰지 않는다.
3. 최신 평가 분기 최초 실적 공시일을 확인할 수 있어야 하며, 현재가가 최근 52주 또는 공시 이후 고점 대비 **20% 이상 조정**된 뒤 반등하거나 10거래일 좁은 범위에서 횡보해야 한다.
4. 일간 5일선이 상승하며 20일선 아래 2% 이내에서 간격이 좁아지거나 당일 상향 교차한다. **필수 조건**이다.
5. 일간 MACD(12·26·9)가 Signal 아래에서 반등하며 `MACD−Signal`이 종가 대비 -0.30~0%로 좁아지거나 당일 상향 교차한다. **필수 조건**이다.
6. 네이버 투자자별 매매동향(2026-10부터 모바일 `api/stock/{code}/trend` — PC 페이지 개편으로 표가 사라졌다, T225)에서 동일 주체인 **외국인 또는 기관**이 최근 3거래일 모두 순매수해야 한다. 외국인·기관이 날짜별로 번갈아 매수한 경우는 연속 수급으로 보지 않는다.
7. RSI(14)가 45 미만이고 직전 거래일 및 5거래일 전보다 상승했으면 **강력 신호 보강**으로 표시한다. RSI는 발송 필수가 아니며 일봉 기준일이 KST 오늘보다 5일 초과 오래됐으면 제외한다.

알림은 이모지·소제목·줄바꿈으로 산업의 올해/내년 공개 성장률·3년 CAGR·성장 스토리·이벤트와 출처, 기업의 2분기 성장 가속·OPM·수급, 현재가·5/20일선·MACD/Signal·RSI, 네이버 다음 분기 매출·영업이익 전망, 6개월 트리거를 구분한다. 대시보드 해당 종목·네이버증권·Heimdallr Call 링크를 모두 제공한다. 공개되지 않은 연도별 성장률·수요 원인·수주·고객사는 추정하지 않는다.
교차 직전과 당일을 구분하고 매수 확정 신호가 아님을 명시한다.
같은 종목·평가 분기·`technical_setup`은 한 번만 보내 반복 알림을 막는다.
JARVIS 병행 운영(§8.8) 동안 이 알림은 `TECHNICAL_TELEGRAM_ENABLED`로 끌 수 있다 — 끄면 같은 중복키로 `notifications`에 기록만 남긴다. 한국 종목의 진입 판정은 §8.8 `entry_checks`로 통일한다.
하루 발송 상한은 재실행을 포함한 KST 하루 합계 2건이며, 조건별 탈락·조회 실패를 기록한다. 일일 요약 텔레그램에도 가격→5·20일선→MACD→3일 수급 통과, RSI 보강 및 발송 건수(실패 시 오류)를 표시한다. 엄격한 AND 조건으로 후보가 0건인 날은 정상 완료이며 연결 장애로 오인하지 않는다.

### 8.7 📑 Kairos 기업·산업 심층 분석

Telegram 리서치 채널·게시물·첨부·재배포 링크는 분석 소스에서 제외한다(2026-10-07 사용자 결정). 검색·인증을 요구하지 않고 과거 체크포인트·sources의 Telegram 자료도 분석 근거로 사용하지 않는다. 같은 보고서가 필요하면 공시·IR·증권사 등 원 발행기관에서 직접 확보한다.

산업 요청의 표준 이름은 JARVIS 노션 L1 18개(AI·반도체·전력인프라·바이오·화장품_미용기기·엔터·우주항공방산·조선·2차 전지·자율주행차·Robot·IT·헬스케어·소비재·여행·금융·건설·양자컴퓨터)다. 기존 이름(2차전지·배터리·로봇·로봇기계·우주방산·화장품·미용기기·네트워크·OLED·음식료·의류)은 입력 별칭으로 받고 L1 이름으로 접수하며, `AI 반도체`·`ETF`는 특수 라벨로 그대로 둔다(JARVIS PRD 부록 A.4).

인증된 개인 채팅에서 기업명·6자리 종목코드 또는 산업명을 단독 입력한다. 기업은 유니버스에서 하나로 식별하고, 산업은 KRX 업종·투자 섹터·Notion/Drive 산업 카탈로그의 완전 또는 정규화 일치로 식별한다. Telegram update ID를 키로 `request_kind(company|industry)`와 `target_name`을 `kairos_requests`에 기록한다. 정확한 기업명이 산업명과 겹치면 기업을 우선하고, 산업명은 부분 일치로 추정하지 않는다. 전달·수정·그룹·봇 경유 메시지, 문장형 질문과 애매한 대상은 심층 분석을 시작하지 않는다. 기존 짧은 리포트 회신과 별도이며, 로컬 Windows 수집기가 DB 요청을 확인한 뒤 기존 Codex 작업에 `$kairos`를 한 번 전달한다.

Kairos는 Google Drive 자료, Notion 모니터링·직전 완성본, 공시·IR, 증권사 기업/산업 리포트, 신뢰 가능한 웹 원문을 조사하고 지정 Notion 위치에 작성한다. 기업은 `1. 기업 투자 분석 → 기업명 (코드·시장) → 날짜별 분석`, 산업은 `2. 산업 투자 분석 → 산업명 → 날짜별 분석` 구조를 쓴다. 기업 보고서는 [1_1. 기업 투자 분석 양식](https://app.notion.com/p/3d39c770aa6180b3b438d1fabe9db676), 산업 보고서는 [2_2. 산업 투자 분석 양식](https://app.notion.com/p/3e79c770aa6180e69466da9dd3d4abff)의 실행 시점 전체 본문과 순서를 기준으로 한다. 반복 분석에서 모든 대상에 필요한 일반 항목이 새로 확인되면 기존 항목과 과거 보고서를 보존한 채 해당 기본 양식과 Kairos 검증 규칙에 함께 추가하고, 일회성 대상 특화 항목은 해당 보고서에만 추가한다. 첫 화면에는 짧은 투자 판단과 핵심 수치 표를 둔다. 본문은 장문 서술 대신 결론·수치·성장 영향·다음 확인을 표와 짧은 항목으로 제시한다. 중요한 판단·위험은 의미에 맞는 색상·굵기·밑줄로 강조한다. 투자 판단, 시장 규모·성장률, 실적·가이던스·컨센서스, 계약·고객, 주가·밸류에이션, 촉매·위험·정책과 모든 핵심 표·그래프에는 독자가 실제 확인한 원문을 바로 열 수 있는 직접 링크를 같은 문장·행 또는 바로 아래 `📎 원문`에 둔다. 검색 결과·기관 홈페이지·재배포 목록은 원문 링크로 인정하지 않고 공시 본문·IR/PDF·공식 통계표·보고서의 해당 문서로 연결한다. 링크가 막히거나 회원 전용이면 열람 범위와 대체 공개 원문을 표시하고, 읽지 못한 자료를 근거로 쓰지 않는다. 분석과 관련성이 있으나 네이버 블로그·뉴스 등의 본문을 열지 못했거나 이미지·영상·문맥 부족으로 판단할 수 없는 자료는 누락하지 않고 `⚠️ 직접 확인 필요` 표에 자료 유형·제목/작성자·게시일시·확인 필요 사유·예상 관련성·직접 링크를 남긴다. 해당 내용은 사실·근거로 사용하지 않는다. 분석일 기준 최근 3개월 내 성장에 큰 영향을 준 뉴스·공시·이벤트는 날짜, 확정/전망, 영향, 원문 링크를 표시한다. 기업 보고서는 분기 실적·수주·수출·제품·현금흐름, 산업 보고서는 시장 규모·사이클·기술·수급·Peer·선행지표의 비교 가능한 숫자를 표와 그래프로 보여 준다. 그래프에는 기간·단위·출처·해석을 붙이고 원자료가 없으면 추정 그래프를 만들지 않는다. Peer Group 표와 보고서 본문에 실제로 언급하는 모든 상장사는 정식명·티커·시장으로 식별하고 종목명에 네이버증권 종목 상세 직접 링크를 건다. 국내 종목은 검증된 6자리 코드로 `https://finance.naver.com/item/main.naver?code={code}`를 만들고, 해외 종목은 네이버증권의 실제 종목 페이지를 확인했을 때만 연결한다. 전체 언급 종목은 중복을 제거한 `종목 바로가기` 표에도 모으며, 코드가 모호하면 링크를 추측하지 않고 확인 필요로 표시한다. 기업에는 네이버 증권·StockEasy 직접 링크와 공개 근거로 답한 주담 질문 5개 이상을 포함한다. 네이버 블로그 등 공개 투자자 자료는 정확한 원문 링크·작성일·검증 상태를 표시하고 관점·반대논거에 활용하되 핵심 수치는 1차 자료로 재검증한다. 작업 중 Telegram 접수 메시지를 최근자료 선별→산업 조사→기업 검증(기업 요청)→웹 보완→직전 분석 비교→Notion 작성→저장 검증 단계로 갱신한다. 저장 위치·양식·출처·완료 상태와 핵심 원문 링크의 실제 열림을 재조회한 후에만 원래 개인 채팅으로 Notion 링크와 바로 열기 버튼을 보낸다. PDF를 만들지 않는다. 작업은 `pending → working → sending → sent`를 기본으로 하고 산업 폴더 확인이 필요하면 `working → awaiting_input → working`을 거쳐 같은 ID를 재개한다. 거절은 `rejected`, 실패는 `failed`와 사용자용 원인을 기록한다. 중복 update ID는 재처리하지 않는다. 전송 결과가 불확실하면 `uncertain`으로 두고 자동 재전송하지 않는다. `pending` 깨우기는 claim이 없으면 5분 후 다시 시도한다. 로컬 컴퓨터와 Codex 앱이 꺼져 있으면 요청은 DB의 `pending`으로 보존된다.

조사는 산업부터 시작하여 시장 정의·규모·성장률·현재 사이클·핵심 기술과 트렌드·수급·가격 결정·경쟁 구조·시장이 기대하는 시점을 숫자·도식·표로 설명한다. 기업 요청은 이어서 기업의 위치·실적·현금흐름·현재 가격 판단으로 연결한다. 산업 요청은 국내외 Peer, 투자 가능한 가치사슬 단계, 강세/기준/약세 시나리오와 반증 조건을 제시한다. [지정 산업분석 루트](https://drive.google.com/drive/folders/1JchyHt19WRQacnLIDO1daQd3HLvfb15s)에서 해당 산업 폴더의 전체 하위 폴더에서 **분석일 기준 최근 달력상 3개월 이내 발행 자료 전체**를 선택한다. 숫자 순서 접두어·공백·밑줄·하이픈만 제거한 정규화 이름이 요청 산업명과 다르면, 추정 선택하지 않고 Telegram 확인 메시지의 `예/아니오` 답장을 받는다. 답장 전에는 `awaiting_input`으로 멈추며, `예`는 같은 ID를 재개하고 `아니오`는 거절 원인을 회신한다. 산업 분석 후 해당 산업의 분석 대상 기업은 [지정 기업분석 루트](https://drive.google.com/drive/folders/17Kwbq5u7jiFb7jH14ddV0tI8zfyGcCsk)에서 기업별로 찾고 **최근 3개월 이내 발행 자료만** 사용한다. 같은 규칙은 기업 직접 요청에도 적용한다. Notion 참고 루트는 [1. 기업 투자 분석](https://app.notion.com/p/3d29c770aa6180469edceca9fb363529), [2. 산업 투자 분석](https://app.notion.com/p/3e69c770aa61808aa0e8e136d62dc59a), [2_1. 산업 & 종목](https://app.notion.com/p/36a9c770aa61809c95e5c1117f9779b5), [2. Invest_WiKi](https://app.notion.com/p/3999c770aa6180ecb514e74eb998e127)이다. SnowBall Heritage 노션 페이지(https://app.notion.com/p/3d29c770aa61804783f2db8f1c9ddf4a)는 SnowBall 앱 개발 요청 메모라 투자 분석 근거로 조회하지 않는다(2026-10-06 사용자 결정). 투자 논지·훼손조건·확신도는 JARVIS `GET /api/public/stock-context?entity=KR:005930`(헤더 `X-Jarvis-Token`)으로 읽는다. 기업 요청은 기업 루트의 동일 기업과 산업 루트의 관련 산업을, 산업 요청은 산업 루트의 동일 산업과 보고서에서 실제 비교·추천하는 기업을 기업 루트에서 찾아 본문을 읽는다. 본문에 명시된 분석일·발행일이 최근 3개월인 자료만 현재 판단에 반영하고, 그보다 오래된 직전 완성본은 변화 비교용 역사 기준으로만 사용하여 최신 원문으로 재검증한다. 단순 수정일로 자료일을 대체하지 않고, 작성 중·실패·이번 실행 페이지는 이전 분석으로 선택하지 않는다. 검색 실패를 최초 분석으로 처리하지 않으며, 관련 페이지가 없으면 관련 최신 Notion 자료 미확인을 기록한다. 결과 저장 부모는 참고 조회 루트 역할도 하지만 새 결과는 기존 대상별/날짜별 계층에 저장하며, 현재 페이지나 기존 Notion 주장을 독립 외부 근거로 자기 인용하지 않는다. 웹 조사는 발행·갱신일이 최근 3개월인 원문을 우선하며, 구조적 배경에 불가피한 구자료는 기준일과 한계를 표시한다.  채널 접근이 막히면 반복 우회하지 않고 실패 범위를 기록한 뒤 다른 공개 원문으로 분석을 끝낸다. 채널 접근 실패만으로 `working` 유지·Notion 게시 보류·Telegram 링크 발송 보류를 하지 않는다.


중요한 PDF·장문 근거는 `페이지 | 절·표 | 짧은 근거 문구 | 원문 위치 | 색상 표시 근거` 계약으로 저장한다. 실제 해당 페이지로 이동하는 것이 확인된 뷰어에만 페이지 fragment를 사용한다. Drive·Notion 등 페이지 직접 이동이 미지원이면 원문 링크와 페이지 번호에 더해 원본을 덮어쓰지 않은 색상 강조 PDF 사본과 해당 페이지 이미지를 보고서에 첨부한다. 강조 사본은 정확한 문구 검색 성공 시에만 만들고 원본·사본 SHA-256을 장부에 남긴다. 웹·Notion 원문은 수정하지 않으며 정확한 블록/게시물 링크와 짧은 색상 발췌로 대응한다.

사용량 제한 중단 시 `working`과 요청 ID별 로컬 장부를 보존한다. `claim` 후 기존 Codex 작업의 반복 확인을 활성화하고, 미완료 `working`에 한해 사용량을 조회한다. 사용 가능량이 돌아오면 저장한 원고·출처·Notion 페이지 상태에서 재개한다. `working`이 없으면 확인을 일시 중지해 유휴 사용량을 쓰지 않는다. 페이지 생성과 Telegram 발송은 저장/전달 상태를 대조해 중복하지 않는다. 요청이 없으면 분석·Notion 작성·알림을 하지 않는다.

Notion 보고서의 표 머리글·지표·단위·그래프 제목·축·범례·설명은 한국어로 작성한다. 본문 시작 부분에 목차 블록을 넣지 않는다. 상세 분석을 유지하면서 문장 마침표 뒤에는 다음 문장을 새 줄·블록으로 시작하고, 표 셀의 두 문장은 `<br>`로 구분한다. 기업 주가 절은 네이버 증권의 일봉 기준일·종가와 과거 상승·하락의 주요 구간을 수치·그래프·날짜별 확인 사건으로 설명하되 인과관계를 단정하지 않는다. Heimdallr `/stock/{code}`·네이버 증권·StockEasy 직접 링크를 제공한다. 저장 후 대상별 부모·직전 원본 링크·목차 생략·한글 표/그래프·이미지 표시·출처를 재조회하고, 기업 보고서는 가격과 세 직접 링크도 확인한다.

### 8.7 G. JARVIS 분석 버튼·미국 종목·Drive 자동 준비·별도 발표자료 (D59)

사용자가 JARVIS 추천의 산업·기업 버튼으로 요청한 분석도 Kairos의 인증된 실행 대상이다.
Vault heimdallr_jarvis_token으로 검증한 3개 RPC를 사용하며 source=jarvis/음수 ID/chat_id=user_id=0을 기록한다.
기업은 30일 이내이며 이후 실적 발표가 없을 때, 산업은 매핑 폴더의 30일 완료본을 재사용한다.
동일 대상의 열린 작업을 먼저 반환하고 열린 JARVIS 6건 상한을 원자적으로 적용한다.
JARVIS 작업의 진행·완료·실패는 DB에 기록하며 Heimdallr Telegram 알림·awaiting_input을 금지한다.
이 범위의 실행·폴더 규칙은 위 §8.7의 Telegram-only/확인 규칙보다 우선한다.

미국은 SEC 명부의 정확한 티커/정식명과 검증된 한국어 별칭으로 식별하며 market=US/ticker를 사용한다.
국내 code FK는 비운다. SEC 공시·IR·실적 발표를 사용하고 해외 네이버 링크는 실제 확인한 경우만 제공한다.
Notion 기업 제목은 기업명 (TICKER·NASDAQ|NYSE)이며 미국 티커에 국내 대시보드 링크를 만들지 않는다.

config/industry_folders.yaml 명시 매핑과 정규화는 Telegram에도 우선 적용한다.
의료기기/OLED/네트워크/의류 세부분류는 명시적 기업 업종·섹터 근거만 사용한다.
미매핑 산업은 최대 번호 다음 산업·날짜 폴더를 자동 생성하고 YAML·실행 장부에 남긴다.
claim 직후 Google Drive for Desktop의 실제 G 드라이브에서 최근 3개월 기업 자료를 확인한다.
없으면 국내 최근 4기간 정기보고서 PDF/4분기 공시 IR, 미국 4건 10-K/10-Q와 4분기 8-K Item 2.02 EX-99를 수집한다.
DART 웹/SEC는 초당 1회 이하로 받으며 다운로드 실패·IR 부재는 장부와 분석 한계로 표시하고 진행한다.
산업 공통 자료를 자동 수집하지 않고 실제 읽은 원문 PDF만 산업 날짜 폴더에 보존한다.

JARVIS Codex 분석이 sent로 전환되면 같은 트랜잭션의 트리거가 mode=analysis를 자동 접수한다. Telegram 직접 요청은 Codex 분석만 한다.
기업 분석 sent 이후 별도 🎤 RPC가 mode=deck을 접수한다. 같은 요청의 analysis가 pending/working이면 deck claim을 보류한다.
동시에 1건만 Claude Code 구독 로그인으로 기존 kairos-deck 스킬을 화면 없이 실행한다.
analysis 90분/deck 120분 제한, 사용량 한도는 명시 reset 시각 또는 30분 뒤 재시도·실패 횟수 미소모, 성공 JSON/이번 요청의 최신 결과 파일을 검증한다.
Claude 인증 오류와 실행 실패 직후 로그인 소실도 같은 30분 재시도·상한을 적용한다. 실행 전 로그인 없음은 claim하지 않아 attempts를 소비하지 않는다. 로그인 장애는 로컬 SQLite·worker 상태에만 기록하며 Telegram 재로그인 안내는 발송하지 않는다(2026-10-23 사용자 요청). 기존 발송 날짜는 이력으로 보존한다. 구독 `CLAUDE_CODE_OAUTH_TOKEN`만 자식 환경에 추가 허용하고 API 키·외부 provider는 계속 차단한다. auth status가 OAuth 존재만으로 loggedIn을 표시할 수 있으므로 실패 후 실제 인증된 실행 전까지 장애 기록을 보존한다.
심층 분석 자체의 PDF 금지는 유지하고 별도 발표자료에만 PPTX/PDF/분석노트 생성·Notion 첨부를 허용한다.
설치·RPC·Notion 재조회 증빙·실제 요청 검증 정본은 telegram_bridge/JARVIS.md, ADR 30이다.


### 이벤트 기반 Codex 접수 전환 점검 (2026-10-11, M절)

로컬 collector에서 pending/working 실제 작업이 있을 때만 사용량·공유 app-server 연결을 읽기 전용 점검한다. 빈 큐는 계정·서버·모델 조회0, 작업 중 점검10분 간격이다. 독립 app-server는 사용량 조회에만 사용하고 현재 데스크톱 대화의 동시 실행 판정으로 사용하지 않는다. 공유 소켓 Windows10050 장애로 전환 검증이 미완료이며 기존 heartbeat ACTIVE를 보존한다. 실제 기존 대화 호출·claim·Notion/Drive 도구 보존·한도 회복 재개 확인 전에는 자동 turn/start와 heartbeat 중단을 하지 않는다. 정본 JARVIS M절.

### 2_1·Invest_WiKi 조회와 내용 날짜 (2026-10-06, I절)

- `2_1. 산업 & 종목`은 대상 L1 산업 데이터베이스 전체와 하위 페이지(예: 1l. 자율주행차)를 끝까지 조회한다. 모든 산업 데이터베이스에서 제목에 정식 기업명·티커·핵심 제품이 들어간 글도 찾아 실제 본문을 읽는다. 목록과 검색의 페이지네이션을 끝까지 사용하고 조회 범위·접근 실패를 기록한다.
- `2. Invest_WiKi`는 `제목`·`관련 산업`·`수혜 기업`·`핵심 내용`·`Insight` 속성에 정식 대상명·티커·핵심 제품·산업 별칭이 들어간 글을 조회하고 본문까지 읽는다. 일부 속성만 검색한 결과를 전체 조회로 기록하지 않는다.
- 내용 날짜는 유효한 `날짜` 속성 → 제목 속 `YYYY-MM-DD`·`YYYYMMDD`·`YYMMDD` 날짜(위 달력·세기 검증) → 생성일 순으로 판단한다. 제목 날짜 후보가 모호하면 임의 선택하지 않고 확인 필요로 남긴다. 마지막 수정일은 사용하지 않는다. `반도체 동향_210322`는 2021-03-22 자료이고 2026-07-10 일괄 수정일은 자료일이 아니다.
- 분석일(Asia/Seoul) 기준 최근 달력상 3개월 경계일부터 분석일까지의 내용만 현재 판단에 사용한다. `[산업] …` 허브는 페이지 날짜로 전체 본문을 최근 자료로 취급하지 않고 본문 항목별 날짜를 확인해 최근 3개월 항목만 사용한다. 날짜 없는 항목은 현재 판단 근거로 사용하지 않고 확인 필요로 남긴다. 오래된 내용은 역사·변화 비교로만 표시한다.
- 사용한 글마다 `제목 | Notion 직접 링크 | 내용 날짜 | 날짜 판단 기준(날짜 속성/제목/생성일/허브 항목) | 사용한 주장·수치 | 1차 출처 재검증`을 `telegram_bridge/state/checkpoints/<로컬 ID>.md`에 남긴다. 현재 자료·역사 비교·미열람/제외를 구분한다. Claude 심층 분석은 이 장부와 sources를 이어받는다. 핵심 수치는 공시·IR·공공 원문으로 재검증한다.

Claude 심층 분석은 Codex Notion과 실제 로컬 ID의 체크포인트·sources, Drive·웹을 읽어 같은 기업/산업 부모 아래 🧠 Notion과 Drive MD를 저장한다. 산업 top_pick은 확인된 기업명·시장·코드로 반환한다. deck은 최신 성공 analysis_md·Claude Notion을 이어받고, 없거나 failed면 스킬이 분석부터 수행한다. 상태·재사용 RPC는 claude를 추가하고 deck을 mode=deck으로 한정한다. 운영 과거 sent를 소급 접수하거나 시험 Notion 페이지를 만들지 않는다. SQL 정본은 docs/migrations/kairos_claude.sql이다.



### 8.7 J절: 대화를 열지 않는 자동 접수 (2026-10-07)

- 큐 poll/status는 기존 SQLite 읽기 전용 조회다. 수신기의 전체 기업·산업 명부는 정상 조회 완료본을 1시간 캐시하고 만료 후 갱신한다. DB HTTP 402 egress 제한은 안전한 고정 코드 SUPABASE_EGRESS_QUOTA로 기록하며 복구 전 접수·업데이트 확인을 진행하지 않는다.
- 전용 대화: `Kairos 자동 분석 전용` (`01a11689-cd7f-7fb0-bc8d-af71da3a7d4b`). 과거 대화는 참고용으로 보존하고 trigger를 새 대화로 변경했다.
- 앱 heartbeat `kairos-intake`: ACTIVE, Asia/Seoul 07:00–23:00 매 정각(60분 간격). 과거 사용량 회복용 `kairos`는 PAUSED다.
- configure-trigger의 `--mode heartbeat`는 수집기의 queue 발송·확인 후 재개 queue도 차단한다. 예약 턴만 접수·재개하여 중복 실행을 방지한다.
- poll 한 번 → 빈 큐면 추가 도구 없이 종료. 작업이 있으면 모든 사용량 창 잔여 10% 이상 및 ordinaryUsageAllowed를 확인한다. working 우선, 없으면 가장 오래된 pending 한 건을 claim한다. 사용량 부족은 같은 상태·장부로 다음 실행까지 기다린다.
- 실제 요청은 WORKFLOW와 Kairos 스킬에 따라 Notion 저장·재조회·deliver/fail까지 처리한다. source=jarvis는 Heimdallr 메시지 없이 sent→H절 analysis→JARVIS 알림으로 연결한다. Telegram 리서치는 제외한다.
- PC·앱·로그인·네트워크 유지가 필요하다. 사용자가 전용 대화를 직접 열 필요는 없다. 유휴 heartbeat도 사용량이 발생할 수 있어 1회 실측 20,000 토큰 초과이면 30분으로 조정한다.
- 선택 J3의 파일 status 변경 실험은 하지 않고 앱 API로 등록한 intake를 ACTIVE 유지한다. 앱 내부 SQLite는 수정하지 않는다.

### 8.7 K. Telegram 선택형 Claude·기업/산업 PPT (2026-10-09)

자동 실행에서는 Agent 도구를 차단하고 후처리·저장·재조회 완료를 기다린다. 작업 폴더 result.json을 먼저 저장한 후 최종 JSON을 반환한다. 종료 코드 0의 중간 보고는 sent의 근거가 아니며 RESULT_MISSING은 같은 요청의 검증된 세션으로 명시 복구한다.

기업·산업 Notion의 사용자 추가 작성·검수 기준은 `telegram_bridge/analysis_presentation_policy.md`다. Codex·Claude 공통 필수 읽기이며 실제 양식과 원본 분석 지침을 보존한다. 발표형 완결 문장·숫자/날짜/원문 요약 박스·색상 강조·PER/F.PER 병기·동일 섹터 Peer·6개월 촉매·고객/밸류체인·네이버 주가 MA5/10/20/MACD/RSI·사업/산업 이미지와 `(확보 필요)` 표를 저장 후 확인한다.

Telegram 기업·산업 Codex 분석 완료 메시지에 Notion 링크와 `🧠 Claude 심층 분석 요청` callback 버튼을 제공한다.
실제 원 요청 소유자·허용 개인채팅·Heimdallr 봇·원 완료 message_id·source=telegram·sent를 대조한 클릭만 mode=analysis를 접수한다.
Claude 완료 뒤 `🎤 PPT 발표자료 만들기` 버튼을 제공하며 같은 요청의 성공 Claude MD·Notion이 있을 때만 mode=deck을 접수한다.
버튼을 누르지 않으면 후속 생성하지 않는다. JARVIS 기존 자동 analysis 트리거와 무발송 계약은 유지한다.
기존 kairos_deck_requests의 (request_id,mode) 유일 인덱스와 단일 working worker를 재사용한다.
재클릭/동시 클릭은 열린/완료 작업을 재사용하고 failed만 명시적 재요청할 수 있다. DB 실패 때 callback update를 소비하지 않는다.
후속 Telegram 접수/실제 시작/완료/실패 알림은 명시 클릭 작업만 로컬 내구 장부로 추적한다. 접수와 시작은 별도 채팅 메시지이며 작업·단계별 한 번만 발송한다. 실제 claim 후 시작을 알리며, 알림 실패가 분석을 중단하지 않는다. 발송 전 예약, 결과 불확실 시 자동 재전송 금지.
자료·지침은 JARVIS kairos-deck의 analysis-spec 및 Codex Notion·동일 로컬 ID 장부/sources·최근3개월 Drive/Notion·공식 웹을 그대로 사용한다. Telegram 리서치 제외.
기업은 기존 20장 양식을 보존하고 산업은 같은 디자인에 presentation_workflow.md의 20장 산업 구성을 적용한다.
실제 PPTX와 PDF 미리보기를 source Notion의 같은 기업/산업 부모에 첨부한다. 새 대상 페이지를 임의 생성하지 않는다.
저장 스크립트는 source/parent/root를 조회해 유형별 지정 루트와 대조하고 첨부 뒤 전체 페이지 자식 블록을 페이징 재조회한다.
요청 ID·기준시각·원문/부모·블록·PPTX/PDF 해시 증빙을 보존하고 실행기는 실제 Drive 파일과 재조회 해시까지 확인한 뒤 sent로 기록한다.
기존 예약 listener/worker가 다음 실행부터 수정 코드를 사용한다. 기존 sent 자동 backfill·시험 운영 분석/Notion 페이지는 만들지 않는다.

### 8.8 🧭 JARVIS 진입 필수 조건 `entry_checks` · 🔵 K1 실적 돌파 (2026-10-01)

JARVIS는 국내 🟢 진입을 M1∧M2∧M3∧M4∧M5로 판정하고, **M1·M2·M5를 이 테이블에서 anon SELECT로 읽는다**(JARVIS PRD §7.3·§7.4, INTEGRATION_TASKS B). 임계값은 `constants.py`의 `ENTRY_*`·`K1_*`이며 JARVIS `rules.yaml > entry_core`·`breakout_watch.K1_kr`와 **같은 값**이다(테스트가 같은 PC의 JARVIS 저장소와 대조한다 · T216). 선별에 LLM을 쓰지 않는다(ADR 3).

| 조건 | 정의 (모두 충족) | 원천 |
|---|---|---|
| **M1 재무** | **① 증가·가속**: 최근 2개 분기 매출·영업이익 YoY > 0 · 최근 분기 영업이익 흑자(부호 전환 구간은 탈락) · 매출·영업이익 YoY(t) > YoY(t−1) · TTM 매출·영업이익 > 4분기 전 TTM · 네이버 올해(E) 매출·영업이익 > 전년 확정(컨센서스가 있을 때만) · `base_effect_warning=false` **또는 ② 영업이익 턴어라운드**(ADR 38): 최근 분기 영업이익 흑자 ∧ 전년 동기 영업이익 ≤ 0(라벨 '흑전') ∧ 매출 YoY > 0. `m1_detail.earnings_path` = `growth_accel` \| `turnaround` | `quarterly_fundamentals` · `consensus_snapshots`(연간) · `screen_results` |
| **M1 가격** | (발표 후 고점 대비 ≤ −10% **또는** 52주(250거래일) 종가 고점 대비 ≤ −15% → `PB`) **또는** (20거래일 종가 범위 ≤ 12% **그리고** \|20일 수익률\| ≤ 5% → `SW`), **그리고** PRI < 50 | 네이버 **확정** 일봉 · `screen_results.pri` |
| **M2** | MACD(12,26,9) < Signal · 히스토그램 2일 연속 개선 · ((Signal−MACD)/종가 ≤ 0.30% **또는** 추정 교차 ≤ 3봉). 당일 교차는 `cross_today=true`로 통과, 교차 다음 날부터는 탈락(추격 방지) | 네이버 확정 일봉 |
| **M5** | 외국인 2일 연속 순매수 **또는** 기관 2일 연속 **또는** 외국인+기관 합산 2일 연속. 같은 주체 경로를 합산보다 우선하고 `path`·`streak_days`를 기록 | KIS `inquire-investor`(시세 조회) · 장애 시 네이버 폴백(`source`) |

- **계산 순서(비용)**: ① 전 종목 DB만으로 M1 재무 + PRI<50 → ② 통과 종목만 KIS 수급 → ③ 통과 종목만 확정 일봉으로 M1 가격·M2·무효화선. M5 탈락 종목도 ③을 본다 — JARVIS 🟡(M1∧M2 + M3·M4·M5 중 2개)는 M5 없이도 성립하기 때문이다(ADR 24). ①에서 탈락한 행은 `m2_detail`·`m5_detail`이 null이다.
- **통과·탈락 모두 저장**한다(탈락 사유 분석용). `*_pass`는 True/False/**None(판정 불가)**을 구분한다. 일봉 기준일이 `check_date`와 다르면(거래정지·지연) 가격 조건은 None이다.
- **확정 종가만 쓴다.** `check_date`는 KOSPI 지수 확정 일봉의 마지막 날이고, 16:00 KST 전 오늘 봉은 버린다. `price_snapshots.close`는 수집 시각에 따라 장중가일 수 있어 쓰지 않는다(T217).
- **무효화선**: `PB` → 최근 10거래일 저가 최저(`low_10d`), `SW` → 20거래일 저가 최저(`low_20d`).
- **실행**: `daily_digest`(17:37/18:17/19:07)에서 일일 요약 **앞**에 `python -m src.notify.entry_checks_run --save --send`. 같은 `check_date`는 upsert(멱등).
- **🔵 K1(진입 아님)**: 잠정실적 공시로 ★·○ · 기저효과 경고 없음인 종목의 D0(공시 후 첫 정규장)에서 (시가 ≥ 전일종가×1.03 **또는** 종가수익률 ≥ +5%) **그리고** 거래량 ≥ 직전 20일 평균×2.5 **그리고** 종가위치 ≥ 0.7이면 `notifications.kind='earnings_breakout'`(payload: d0·d0_low·근거)으로 1회 기록한다. DART 접수는 날짜만 있으므로 폴링이 당일 09:00 전에 감지한 공시만 당일을 D0로 인정한다(T218).
- **텔레그램 스위치**: `TECHNICAL_TELEGRAM_ENABLED`(기본 True). JARVIS 병행 2주 후 False로 바꾸면 `technical_setup`·`earnings_breakout`은 같은 중복키로 **DB 기록만** 남기고 발송하지 않는다. ⚡ 실적 알림·📊 일일 요약은 그대로다.
- **연계 계약**: `krx_universe.industry_l1`(JARVIS 노션 L1 코드 배열, `universe_daily`가 갱신 · API 실패 시 부록 A.5 정적표), anon SELECT 대상 10개 테이블(`python -m src.db.check_anon`), DDL은 `docs/migrations/entry_checks.sql`.

---

## 9. 대시보드 (Next.js 14 App Router + Supabase anon + Tailwind + Recharts)

| 경로 | 내용 | 우선순위 |
|---|---|---|
| `/stock/[code]` | **종목 상세 — 시스템의 핵심 화면** (§9.1) | 1 |
| `/` | 성장 가속 / 매출 YoY 둔화+영익 YoY 가속 / 턴어라운드 / 기타 / 전 종목 분류, 반도체 4단계 밸류체인, 현재 투자 우선순위와 다중 정렬 | 2 |
| `/watchlist` | 발굴 목록에서 선택한 관심 종목. 브라우저에 영구 저장 | 3 |
| `/matrix` | **2축 산점도** (X=투자 매력도(기업·산업), Y=주가반영도). 사분면 색상 구분, 점 클릭 시 상세 | 3 |
| `/season` | 시즌 진행률 + 발표 캘린더 + 미발표 종목 | 5 |
| `/outcome` | **결과 추적** — 등급별 D+20/D+40/D+60 초과수익 분포, 축별 IC | 6 |
| `/settings` | 임계값 · 월별 LLM 비용 · 다음 달 예측 | 7 |

### 9.1 `/stock/[code]` 구성

2026-10-04 가독성·품질 보강: 주가 위치(네이버 연간 PER·ROE와 검증된 해석)는 RSI 아래에 배치하고 LLM 본문에서 중복하지 않는다. LLM은 사업/고객·산업 사이클·계절성/일회성·마진/현금흐름·수주 전환·가격 기대·동일 섹터 가치·다음분기 근거·촉매/리스크·판단 철회 지표를 기존 Canonical 항목에 담고 줄바꿈과 절제된 이모지로 표시한다. 큐 completed라도 저장 payload가 invalid/미저장이면 완료로 표시하거나 재요청을 막지 않는다. 검증된 새 성공은 과거 invalid 표식을 상속하지 않는다. 서버 접수 제한은 실제 큐에 없는 deferred로 위장하지 않는다. PRI는 버전과 발표 당시 스냅샷을 보존하고 매일 확정 D+60 성과로 재검토하되, 서로 다른 두 분기에 각각 충분한 표본 및 시간순 검증을 확보하기 전 임의 가중치 변경을 하지 않는다.

Fear & Greed × 나스닥100 비교는 기존 60거래일을 지난 12개월로 대체한다. ^NDX는 1년 실제 일봉을 수집하며 심리지수 없는 날에도 나스닥 선은 유지하고 해당 심리 선은 끊는다. CNN 재배포 자료는 출처와 최신 관측일을 밝히며 공식 실시간 데이터로 표시하지 않는다. CNN UTC 날짜 라벨을 뉴욕 시간으로 다시 변환하여 하루 앞당기지 않는다. 원천 실패·미래·잘못된 날짜·비유한 수치는 검증/보간하지 않고 결측으로 남긴다. VIX 및 시장 카드의 기존 기간은 유지한다.

1. **헤더** — 종목명·코드·업종·시총 / **한국시간 당일 16:00에 확정된 네이버 종가**·등락·거래일(16시 전에는 전 거래일, 실패 시 마지막 저장일 명시) / 52주 위치 게이지 / 3·6·12M 수익률 (지수 대비 병기)
2. **판정 카드** — 등급(★○△·) / **투자 매력도 7축 스택 바** / 실적 원점수 A·B·C·D 감사값 /
   **주가반영도 5개 핵심 요인 분해 바와 발표~현재 반응·3개년 평균 대비 F.PER·PEG·이익 전망·MACD/RSI 가격 과열 근거** / 분기 내 백분위 /
   경고 배지(기저효과·업종주의·컨센없음). 투자 매력도와 PRI는 확정 종가 기준일과
   `screen_results.computed_at`을 함께 보이며, upsert 재계산 때 `computed_at`을 명시적으로 갱신한다.
3. **분기 실적 추이 (10분기 + 다음 분기 컨센서스) + 실제 일간 종가** — 녹색 매출 막대와 굵은 흰색 GPM, 황금색 영업이익 막대와 흰색 OPM을 표시한 뒤 매출·영업이익 YoY → 수주잔고·신규수주 순서로 표시한다. GPM은 OpenDART 전체 재무제표의 매출총이익 누적치를 분기 단독치로 분해한 뒤 같은 분기 매출로 나눈 값만 쓰며, 원자료가 없으면 0% 선을 만들지 않고 측정 불가를 밝힌다. 다음 분기 네이버 컨센서스는 `(E)`와 점선·윤곽 막대로 구분하고 전년 동분기 실적과 대조해 YoY를 계산하며 성장률의 원자료·추정기관·스냅샷일을 붙인다. 예상점을 추가해도 10개 실제 분기의 첫 점을 버리지 않는다. 발표 분기의 영업이익 성장률 판단과 다음 분기 전망은 별개 카드로 표시한다. 두 YoY는 실제 %를 한 좌표에 놓고 모든 분기의 두 원값을 바로 아래에 병기한다. 결측을 선으로 잇지 않으며 흑전·적전은 상태 라벨로 표시한다. 정기보고서 수주잔고·신규수주는 단위·분기·공시 범위를 검증한 경우만 각각 막대로 표시하며 종목당 최근 10개 정기보고서를 깊이별로 점진 백필한다. DART의 `수주총액/기납품액/수주잔고 → 수량/금액` 2단 머리글은 ROWSPAN·COLSPAN을 펼쳐 금액 열만 읽고, 명시적 `당기수주/신규수주`의 누적 원자료를 보존하고, 같은 연도·범위·통화·결산월의 직전 누적액을 차감한 분기 단독액만 신규수주 막대로 표시한다. Q1과 직접 당분기 공시는 그대로 쓰며 비교 원문 없음·음수 차액·기간 불명은 결측과 이유를 표시한다. 분기 직접값과 보고기간 누적 합계를 함께 제시하면 분기 직접값을 우선 보존하고, 명시된 분기 행들의 합과 원문 누계가 일치한 경우에만 검증 누계를 별도로 저장한다. 다음 분기 누적 차감에도 같은 범위·통화·회계연도·연속 기간의 검증 누계만 사용한다. 누계 불일치는 정상 분기 직접값을 삭제하는 이유가 아니며, 분기 말 잔고들을 합산해 반기·연간 잔고로 만들지 않는다. 여러 연결회사 표를 임의 합산하지 않는다. 수주잔고 QoQ는 공시 범위가 같고 바로 전 분기 값이 양수인 연속 두 분기만 노란 선으로 계산하며 범위 변경·누락 분기는 잇지 않는다. 같은 분기 `단일판매·공급계약` 공시액 합계는 회사 전체 신규수주가 아닌 공개 계약 하한 참고치라고 밝힌다. 재무·컨센서스가 없는 진행 분기의 수시공시도 계약 전용 분기점을 만들어 숨기지 않는다. 수주잔고 아래 계약 상세과 계약 막대는 현재 확정 종가 기준일 이전 최근 6개월 중 **최근 정기보고서의 실제 실적 기간 종료일 이후부터 기준일까지의 공시(발표일 전 계약 포함·현재 분기로 제한하지 않음)**만 표시한다. OpenDART 계약은 접수번호·공시일·계약명·계약/해지금액·최근 매출 대비·상대방·기간과 원문을 보이며, 최근 보고서 이후 계약을 별도 배지·건수·합계로 표시하고 해지는 빨간 상태로 보이되 신규 계약액 그래프에 더하지 않는다. 기재 제한은 0이 아니라 비공개 상태로 둔다. DART에서 구조화하지 못한 계약·공급 이벤트는 LLM 웹검색에서 직접 URL이 확인된 최근 공개 원문을 날짜별 보완 목록으로 분리한다. 주가는 네이버 일봉을 그대로 쓰며 과거 각 분기의 잠정·확정 발표일을 점선과 라벨로 모두 표시한다. 종가·MACD·RSI는 세 차트를 붙여 같은 날짜축 `syncId`와 세로 커서를 공유하고, 설명은 세 그래프 아래로 내려 한 화면에서 같은 시기의 상관관계를 읽는다. MACD·Signal의 의미와 현재 교차 방향, RSI(14)의 의미와 45선 추세를 실제 최신값으로 설명한다. 주가 원인은 수치 변화와 매크로·기업 펀더멘털 사건을 출처 기반 스토리로 함께 보인다.
   - **수주기업 선분류·조사 장부 (`/orders`)** — 시총 하한 이상 전 기업을 수주 확인·비수주 명시·확인 필요로 분류한다. 전체 수주표·명시 비공개·공급계약을 근거로 하되 단순 기재 생략과 수치 결측은 확정 근거가 아니다. 기업별 최신 보고기간과 같은 범위·통화에서 잔고·분기 신규·QoQ 확보 여부와 원문·미확보 이유·KIND IR 조사 상태를 표시한다. 부분 범위를 포함한 확보 수임을 명시하고 과거 완전 자료를 최신으로 세지 않는다. 정기 수집 뒤 canonical 계산으로 장부를 갱신하며 종목코드 인덱스 묶음 조회와 range 페이징을 함께 사용한다.
   수주 전용 분기축은 재무 수집 유무와 독립적으로 정기보고서 분기를 합친다. 비12월 결산사는 실제 제목의 보고기간 종료일과 인접한 사업보고서의 결산월로 검증한 회계기간을 별도 저장·표시하며 달력 분기 재무와 합치지 않는다. 결산월 변경 전후 QoQ는 연결하지 않는다. 신규 상장사의 목록 기대 수에는 아직 발표 가능 시점이 지나지 않은 분기를 포함하지 않으며, 정정 접수 건수 대신 서로 다른 실제 보고기간 10개를 발견한다. 계약 정정 총액은 신규 증가분이 아니므로 상세 표·직링크에만 보존하고 신규계약 합계·막대에는 재합산하지 않는다. `[첨부정정]` 공시는 본문 수집 및 최근 정기보고서 기준일에서 제외하되 최신 공시 링크에는 보존한다. `[기재정정]`은 본문 변경이므로 포함하며, `[첨부추가]`는 최초 본문 접수번호에 붙기도 하므로 제외하지 않는다.
   OpenDART 본문 상태 014에도 공식 웹 뷰어에 해당 보고서가 존재할 수 있다. 이때만 동일 접수번호·기본 문서 ID·절 제목·목차 위치·인코딩을 검증하여 절 원문을 복구한다. 전체 보고서 수집으로 표기하지 않고 각 절 직접 URL과 수집 경로를 보존한다. 전수 백필은 전체 미발견 기업 목록을 먼저 조회하고 고정 기업 분할 작업으로 중복 없이 수집하며, 잔여 DB 건수 및 실패 원문을 확인하기 전에는 작업 성공을 전체 완료로 해석하지 않는다.
   분기별 특징 표는 실제 표시 분기의 매출/GPM·영업이익/OPM·YoY·연속분기 마진 변화를 표시한다. 완전한 연도의 매출 피크 분기를 비교하되 짧은 표본으로 계절성을 단정하지 않는다. 성장 원인은 같은 분기 저장 분석이 있을 때만 해석으로 표시하고 없으면 원문 확인 필요로 남긴다. 다음 분기 전망에는 컨센서스 기준일·추정기관·예상액·네이버 원자료 링크를 붙인다. 수주 차트는 수주 원문/계약 카드에 한 번만 표시한다.
   과거 GPM은 최신 게이트 분기만이 아니라 표시 대상 실제 10분기의 기존 확정 재무에 보충한다. `src.finance.detail --gpm-history`는 기존 수치/확인 표식을 건너뛰고 연결·별도 범위 및 누적 분해를 유지하며 다른 재무 필드를 덮어쓰지 않는다. API 원문 미확보는 확인 완료로 표시하지 않는다. 공시 예약은 소량 점진 보충, `gpm_history.yml` 수동 전수는 기업 고정 4분할·시간 예산·연속 오류 중단을 사용한다. 작업 성공과 전 기업 잔여 0은 다른 판정이다.
   수주 원문은 병합된 합계/소계, `상세표` 참조, 표 안의 명시 통화별 배율과 현재 문장형 잔고도 읽는다. `공시 수주지표 목록.series`로 사업부·종속회사·통화를 각각 보존하고 범위·통화별 그래프를 표시한다. 외화는 원문 통화의 백만 단위로 표시하고 임의 환율로 원화 잔고에 섞지 않는다. 회사 표제가 없는 복수 표는 식별되는 품목 범위를 표시하며, 기준일 문구를 범위명으로 쓰지 않는다. 명시 합계 없는 한 표의 모든 독립 항목이 확인될 때만 표 범위 합산을 허용한다. 일부 항목이 비공개이면 공개 항목 각각을 표시하고 회사 합계를 만들지 않는다. 수주총액은 신규수주로 정의된 원문 각주가 있을 때만 당기 수주로 읽으며, 최소구매물량의 확정 계약과 예상 시나리오는 구분한다. 조회 장애는 재시도 후 결측 대신 부가 데이터 경고로 표시한다. 공식 IR의 명시 분기·행 단위·사업범위 수주표도 별도 근거로 저장하고 실제 PDF 원문·페이지·해시를 보존한다. 그림/벡터 표는 직접 렌더링 대조한 해시 검증 장부만 허용한다. DART 재수집은 IR 근거를 보존한다. 표의 명시 기준일이 분기말과 다르면 분기 차트에서 제외한다. 단독 신규수주·원문액·잔고 QoQ·출처를 같은 표에 병기한다.
4. **분기 히스토리 표** — 최근 10개 분기를 누락 없이 분기 · 매출/YoY/QoQ · 영업이익/YoY/QoQ · OPM · FCF · 잠정/확정 구분으로 표시
5. **밸류에이션** — 네이버 기업실적분석의 **올해 PER(예상)·내년 F.PER(예상)·올해/내년 ROE·FCF**를 계산 없이 같은 기준일·연도축으로 표시한다. **PEG만** 네이버 내년 F.PER ÷ 네이버 올해→내년 EPS 성장률(%)로 자체 계산한다. 네이버 최근 확정 3개년 PER 평균과 내년 F.PER를 명시적으로 비교하고, 네이버에 값이 없으면 다른 원천으로 채우지 않는다. 별도 `컨센서스 대비` 상세 카드는 표시하지 않는다.
6. **LLM 분석** — 자동 분석은 성장 가속 ★·○에 적용하고, 모든 종목은 버튼으로 단건 요청할 수 있다. `(1단계) 잠정실적` → `(2단계) 정기보고서` →
   `(3단계) LLM 추가 분석` 배지 / 분석 기준일·진행 상태 / 리포트 발행일·직접 링크·핵심 논점 /
   핵심 내용 / 주요 고객과 글로벌 상·하류 밸류체인 / 기준일 직전 3개월 글로벌 기업향 확인 수주·협업(날짜·원문, 없으면 확인 범위) / 트리거 / 시나리오 / 리스크 / 가치-가격 비교 / 지난 4개 분기 경영진 발언·실적발표 주장과 이번 분기 숫자의 출처 링크 기반 내러티브 검증.
   - 버튼 요청은 `접수·대기 → 입력/원문/LLM 분석·검증 → 저장 완료`의 **단계 기준 진행률**, 접수 시각, worker 처리 시작 시각을 10초 간격으로 갱신한다. 모델 내부 토큰 생성률로 오인하지 않도록 화면에 구분하고, 페이지를 다시 열어도 활성 요청을 자동 추적한다.
   - **판매 제품·사업 매출 비중**은 평가 분기의 1분기보고서·반기보고서·3분기보고서·사업보고서와 누적 기간, DART 접수번호를 함께 표시한다. 값 셀의 `%`뿐 아니라 표 머리글의 `비중(%)` 계약도 읽되 금액으로 역산하지 않는다. 수집 대기·절 미포함·발췌 잘림·비중 열 미기재를 구분한다.
   - **수주 확인 포인트** — 평가 분기와 같은 DART 발췌에 `수주잔고`·`수주총액`·`신규 수주`가 실제로 있을 때만 원문 문맥을 별도 표시한다. LLM 확인 포인트 한 건만으로는 **QoQ·증가 판정을 만들지 않으며**, 비공개와 발췌 잘림을 배지로 밝힌다. 상세 그래프의 QoQ는 별도로 백필한 다분기 구조화 값 중 같은 범위의 연속 분기에 한해서만 계산한다. 새 원문 파서 적용 여부를 발췌 안에 기록하여 기존 짧은 발췌도 예약 수집기가 한 번씩 재검사하고, 완료된 접수번호는 반복 호출하지 않는다.
   - 전 종목 최신 정기보고서는 별도 점진 수집 작업으로 채운다. 수치가 없더라도 `비공개·기재 생략`, `해당 없음`, `수주 언급·단일 수치 미확인`, `원문 수집 대기`를 구분해 화면에서 숨기지 않는다.
7. **업종 비교 표** — 같은 평가 분기의 **동일 투자 섹터 기업 전체**를 비교군으로 삼고 투자 매력도 상위 8개와 현재 종목을 표시한다. 제품 유사도 열은 표시하지 않는다. 최신 평가 분기 매출 YoY·영업이익 YoY를 추가하고 흑전·적전은 상태 라벨로 표시한다. 시총·매출·영업이익·OPM·올해/내년 ROE·올해/내년 예상 PER와 표시 종목 중앙값을 보이며 자체 PER을 계산해 채우지 않는다. 가로 스크롤에서도 종목명 열은 고정한다.
8. **종목별 결과 추적 제거** — 종목 상세의 별도 카드와 조회를 제거한다. 전체 `/outcome` 및 성과 저장은 유지한다.
9. **원문 링크** — 네이버 증권 · StockEasy 종목 상세 · 접수번호 기반 DART 공시 원문. 화면 마지막의 별도 공시 카드는 목록을 반복하지 않고 가장 최근 공시 1건만 표시한다. 내부 LLM 발췌 전문은 화면에 중복 노출하지 않는다.

### 9.2 방어 코드 (HermesCall에서 실제로 터진 것)

1. **`analyses.payload`는 부분적으로만 채워질 수 있다.** `payload && payload.scenarios.bull`처럼 상위 객체만 확인하고 하위 필드를 읽으면 페이지 전체가 500이 난다. **필드 단위로 확인할 것.**
2. **새 컬럼 미적용 기간을 견딜 것.** DDL은 REST로 실행 불가라 SQL Editor 적용 전까지 공백이 생기는데, 그 사이 쓰기는 PGRST204, 조회는 42703으로 **각각 파이프라인과 페이지를 죽인다.** 누락 컬럼을 감지해 제외하고 재조회하는 루프 패턴을 쓸 것(PostgREST는 누락 컬럼을 한 번에 하나씩만 알려주므로 루프가 필요하다).
3. **PostgREST max-rows 1,000.** 1,300종목 조회는 반드시 `range()` 페이징. `.limit(5000)`을 줘도 1,000행만 온다.
4. **Vercel Deployment Protection**이 기본 켜져 있으면 외부 접근이 401로 막힌다.

---

### 9.3 실적 시즌 투자 전략과 사후 검증

- `/outcome`의 표시명은 **결과추적 & 투자전략**이며 내비게이션에서 2축 매트릭스 바로 뒤에 둔다. 매년 **4·5월 첫째 주(1Q), 7·8월 첫째 주(2Q), 10·11월 첫째 주(3Q), 1·2월 첫째 주(전년4Q)**에 연8회 발표 전 추천을 수립한다. 첫째 주는 KST1~7일이며 각 월 최초 성공 실행에서 고정한다. 비12월 결산은 해당 회계분기와 다를 수 있다.
- 직전 분기 실적 가속 게이트·★/○·기저효과 False·낮은 PRI, 저장된 같은 분기 유효 분석, 최근 3개월 DART 공시, 목표 분기 최신 컨센서스, 직전 시즌 섹터별 성과와 수립 당시 매크로를 함께 보인다. 컨센서스 미보유 기업도 제외하지 않는다. 전략은 규칙 기반이며 추가 유료 LLM 생성 없이 만든다.
- 원본 수립일·규칙 버전·후보·분기 실적·기대 실적·매크로·이전 피드백을 고정한다. 신규 시즌 최초 성공 실행일에 생성하고 이전 월초로 소급하지 않는다. 과거 시즌은 재구성하지 않는다. 전략 장부는 `dashboard/lib/season-strategies.json`으로 버전 관리한다(ADR 28).
- 사후 검증은 **수립 다음 첫 시장 거래일 종가**를 기준으로 같은 날짜의 종목·소속 시장 지수 수익률을 D+20/40/60에 대조한다. 종목 거래정지·일봉 부족으로 지수 거래일을 당겨 잡지 않는다. 후보 성과의 중앙값/승률/측정수와 최근 가격 추이, 실제 목표 분기 매출·영익·마진·기대차를 표시한다. 실매매/포트폴리오 수익률이 아닌 고정 후보 관찰 성과임을 밝힌다.
- 다음 시즌 수립 전에 알려진 D+60만 피드백에 사용한다. 서로 다른 두 시즌에 각각 최소 표본을 확보한 섹터의 부진은 다음 전략 우선순위를 낮추고 근거 재확인 대상으로 표시한다. 부족한 표본은 잠정 관찰로 유지하며 원래 후보나 스크리너/PRI 점수를 사후 수정하지 않는다. 임계값은 `constants.py`로 통일한다.
- `season_strategy.yml`은 주말 포함 매일 19:10 KST에 장부를 갱신·커밋해 배포에 연결한다. 수집 실패 시 기존 확정 수익률은 보존하고 오류와 실제 검증일을 표시한다. Actions 및 배포 지연은 날짜로 드러낸다.
- 추천 근거는 목표 분기 컨센서스 YoY와 직전 실적 YoY를 비교한 가속 예상, 같은 분기·원천의 최소7일 간격 영업이익 전망 상향, 향후6개월의 날짜/확인 지표가 있는 저장 분석 촉매, 지수 거래일에 맞춘 외국인·기관 최근3거래일 연속 순매수로 나눈다. 없는 원자료는 미확인, 실제 비충족은 False다. 4개 신호가 모두 충족하면 우선 검토, 일부 공백/비충족이면 조건부 추천으로 표시하고 각 종목의 섹터·본업·투자 아이디어·성장 동력·철회 조건·직접 근거를 함께 보인다.
- 네이버 PC 기업실적분석 표가 없어졌으면 네이버 종목분석의 `cF1002.aspx?frq=1` 실제 분기 표를 기간/단위/열로 검증해 읽는다. `(A)` 실제·연간 표는 예상 분기로 바꾸지 않는다. 현재 조회 실패·미확보는 최신 저장 기준일과 함께 표시한다.
- 모든 본문 기본색은 흰색이며 회색 글자를 사용하지 않는다. 키워드/숫자는 황금색·연노랑·연녹색·분홍·하늘색 등 의미별 색으로 강조한다. 긴 설명은 문장별 줄바꿈과 이모지로 분리한다. 모든 표 항목은 페이지/가로/표 내부 스크롤에서도 표시되며 정렬 제어를 유지한다.
- 새 보강판은 이전 공개 원본을 덮어쓰지 않는다. 같은 실적 분기의 월별 전략은 각각 검증하되 피드백의 '서로 다른 두 시즌'으로 세지 않으며 `(실적분기,code)` 중복 표본을 늘리지 않는다.

## 10. 자동화 · 운영

16시 일일 지표 실행이 완료되지 않았으면 한국 거래일 19:45 예비 예약으로 재시도한다. 오늘의 완료 표식이 있거나 실행 예산 안에 자정을 넘길 수 있으면 생략한다. 미국 지수는 미국 거래소의 휴장일 관측 행을 제외하고 같은 완료 거래일인지 검증한다.
KIND 상장명부 원천이 403을 반환하면 운영 DB에 양 시장의 대상 종목이 있는 경우 마지막 저장 명부로 시세·선별을 계속한다. 이때 명부 갱신은 완료로 기록하지 않아 예비 실행에서도 다시 확인한다.

현재 예약은 한국 평일 16시 `universe_daily`(한국 공휴일 제외), 실적 시즌 2시간 `disclosure_poll`이다. 로컬 `HeimdallrProAnalysisRunner`가 1분마다 Python으로 승인 큐를 확인하며 빈 큐에는 모델을 호출하지 않는다. 기존 `kairos-intake`와 Windows DashboardAnalysis/KairosDeckRunner는 사용자 승인 후 중지한다. 이전 LLM/전략/매크로 별도 예약은 비활성이다. 정확한 운영 적용 여부는 세션 실측과 `adr50_schedules.sql`을 따른다.

공시 수집은 시즌에 KST 짝수 시 정각에 시작하고, GitHub가 같은 슬롯 20분에 예비로 호출한다. 비시즌에는 한국 거래일 16시 슬롯만 실행한다. 최초로 승인된 슬롯에 완료 표식을 기록한다. 필수 공시·정량 선별·최근 7일 동일 분기 ★·○ 알림을 완료한 뒤 계약·발췌·과거 GPM을 보충한다. 별도 재무 또는 통화가 바뀐 수치를 기존 비교계열에 섞지 않는다.

### 이전 예약 기록 (ADR50으로 대체)

| 워크플로우 | 스케줄 (UTC) | 내용 |
|---|---|---|
| `universe_daily.yml` | `0 21 * * *` (06:00 KST) | KIND+네이버+corpCode 갱신, 시세·지수 및 전 유니버스 네이버 컨센서스/PER 수집, 정밀 재무 보충, PRI·점수 재계산 → 5거래일 창이 닫힌 ★·○의 최근 10일 리포트 웹검색·3단계 LLM |
| `disclosure_poll.yml` | 매일 `*/30 0-14 * * *` + 야간 `17 15,18,21 * * *` | DART 폴링 → 새 잠정/정기보고서 재무·발췌 → ★·○ 1·2단계 LLM → 스크리닝 → ⚡알림 |
| `llm_batch.yml` | 자동 스케줄 없음 | 명시적 장애 복구용 수동 배치. ★·○만 처리 |
| `dashboard_analysis.yml` | `*/5 * * * *` | 종목 상세 버튼 요청을 최대 3건씩 처리하는 원격 백업. 비용 한도 소진 요청은 보존 후 자동 재개 |
| `order_disclosure.yml` | `37 17 * * 1-5` (평일 02:37 KST) | 하루 100종목씩 전 종목 최근 10개 정기보고서 목록을 먼저 발견하고, 수주잔고·신규수주 원문을 분기 깊이별·30분 시간 예산으로 점진 수집 |
| `daily_digest.yml` | `37 8, 17 9, 7 10 * * 1-5` (17:37·18:17·19:07 KST) | 조건 충족 종목을 하루 최대 2개 추천하고 일일 요약 발송. 예약 지연에 대비해 3회 실행하며 KST 일일 상한·종목/분기 중복키로 재발송 차단 |
| `quarterly_backfill.yml` | `0 20 1,15 * *` + 수동 | 최근 45일 미반영 정기보고서 증분 백필 → 1차 게이트 → 정밀 재무(게이트 통과분) → D축 포함 `score_final` 재계산. 전체 연도는 수동 복구 옵션 |
| `outcome_update.yml` | `0 22 * * 1-5` (07:00 KST) | D+1/5/20/40/60 수익률 갱신 |
| `promotion_check.yml` | `0 22 * * 1` (월요일) | △→○/★ 승격 확인 및 알림 |

### 10.0 변경 자동 반영 (2026-09-05)

- 공시를 매일 주간 30분·야간 3시간 간격으로 확인한다. 계절 변수 수동 전환은 필요 없다.
  최근 7일을 재조회하며 성공한 잠정공시는 접수번호로 중복 처리를 막고, 확정치를 잠정치로 되돌리지 않는다.
- 같은 날의 정정공시도 감지 시각·접수번호로 구분한다. 같은 분기 원문은 최신 접수번호를 선택하고,
  정정에 따른 정밀 재무도 다시 수집한다. 누락된 신규 확정 종목의 정밀 재무는 폴링 및 매일 배치가 보충한다.
- 자동 LLM은 성장 가속 중 ★·○만 분석한다. 잠정→정기보고서→5거래일 뒤 최근 10일 리포트
  웹검색의 세 이벤트만 연다. 3단계는 컨센서스 변화가 없어도 딱 한 번 수행하며, 매일 변하는
  시세·시가총액·PRI에는 호출하지 않는다.
  레거시 메타 보강이나 수집 시각만으로 과거 분석을 다시 열지 않는다. 실패한 `(단계, 근거 hash)`도
  자동 재시도하지 않는다. 월·일 비용 제한은 최후 방어선으로 유지한다.
- 열린 대시보드는 `constants.py`의 화면 갱신 간격에 따라 서버 데이터를 다시 읽되, 클릭·입력·스크롤
  직후에는 전체 서버 갱신을 보류한다. 숨긴 탭에서 돌아오거나 네트워크가 복구되면 즉시 확인하고,
  일시적 연결 실패에는 현재 화면 상태를 보존한 재시도 UI를 보이며, 재시도 버튼은 오류 경계만
  초기화하지 않고 전체 문서를 다시 요청해 서버 DB 연결까지 새로 만든다. DB 조회는 no-store를 유지하며,
  연결·pool·timeout 오류만 짧게 재시도하고 영구적인 인증·스키마 오류는 그대로 올린다. 시세·컨센서스·
  발표 후 수익률·분기 실적 중 하나가 끝까지 실패해도 핵심 발굴 목록은 유지하고 해당 값만 미수집으로
  밝힌다. 표는 전수 데이터를 정렬·필터에 보존하되 초기 120행부터 120행씩 점진 렌더한다.
  서버→브라우저 전송은 고정 순서 tuple 계약으로 반복 필드명을 제거하고 브라우저에서 원래 행으로
  복원한다. 종목 수·필터·정렬·결측 의미는 압축 전과 같아야 한다. 상단 탭은 브라우저 유휴 시간과 포인터 진입 때 RSC 경로를 사전 로드해 전환 대기를 줄이되, 서버 데이터의 `no-store` 계약은 유지한다.
- 발굴 목록의 기본 정렬은 미국 시장 국면 → IMF·공식 경기지표의 글로벌 섹터 틸트 → KOSPI/KOSDAQ 당일 상대강세 → 섹터 최근 5일 흐름 → 초기 흑전·낮은 PRI → 투자 매력도·PRI·F.PER·F.ROE·영업이익 YoY 순으로 사전식 비교한다. 점수와 PRI를 한 숫자로 합치지 않는다. 먼저 누른 머리글의 우선순위·방향을 고정하고 새 열을 다음 동률 해소 규칙으로 붙인다. 각 열은 기본 → 오름차순 → 내림차순 → 기본 순서로 순환하며, 기본 복귀 시 그 열만 제거하고 다른 열의 우선순위·방향은 보존한다. 개별 ×와 전체 기본 추천 순서 복원을 제공한다. 표 바로 위에는 종목명/코드·성장 유형·등급·섹터·시총·영업이익 컨센 상회/하회·분기 필터를 둔다. 섹터 순위는 게이트 통과 3종목 이상만 대상으로
  ★/○ 비율·미반영 비율·최근 5일 흐름·점수·이익 양(+) 비율을 사전식으로 비교하며 하나의 점수로 합치지 않는다.
  미국·글로벌 영역은 시장 온도·전망 변수·자동 계산 흐름·공식 발표 요약표·적합 섹터·초기 성장 기준 순으로 시각 구분한다. `추천 정렬`은 이 영역 안에서 반복하지 않고 종목 목록 표 바로 위에만 큰 황금색 굵은 글씨로 표시한다.
  2026-10-03 표시 개편: `미국·글로벌 매크로 · 한국 증시 흐름` 제목은 한 줄로 두며 이 영역의 실적 기준일 배지는 제거한다. 시장 온도는 미국장·변동성/심리·한국장·종합 판단을 이모지와 독립 문단으로 표시한다. 앞으로 볼 변수는 지난밤을 포함한 최근 7개 한국 날짜의 공식 발표를 발표일·원문·검증된 수치·조건부 시장 영향으로 분리한다. BLS RSS/Atom·BEA 최근 발표·연준 정책 발표를 배치에서 조회하며 주간 외 자료와 미래 발표를 제외한다. 확인 실패는 출처 링크와 함께 밝힌다. Fear & Greed 비교 차트는 별도로 수집한 **나스닥100(^NDX)** 60거래일을 쓰며 기존 나스닥 종합(^IXIC)으로 대체하지 않는다. 나스닥 종합 카드 및 시장 국면 기준은 유지한다. 새 발표/출처 실패 상태가 같은 날 바뀌어도 스냅샷을 갱신한다.
  매일 06:45 KST 사전 예열 후 07:00 KST 갱신 목표(07:15·07:30·08:00·08:30·09:00 재시도), 평일 16:10·16:25·16:40 KST 한국장 재확인의 별도 배치에서 미국 마지막 **완료된** 거래일의 S&P 500·나스닥·다우·필라델피아 반도체·CBOE VIX와 한국시간 16:00 이후 당일을 포함한 한국 마지막 완료 거래일의 KOSPI·KOSDAQ 60거래일, Fear & Greed 60일, 미 연준의 최신 FOMC 성명을 수집·검증해 스냅샷을 갱신한다. 미국과 한국의 휴장일이 다르므로 두 시장 날짜를 억지로 같게 만들지 않고 각 시장 내부 일치만 검증한다. 한국 거래일이 바뀌면 미국 거래일이 같아도 스냅샷을 다시 저장한다. VIX·심리 지수는 임계선과 간단한 의미를 표시한다. Fear & Greed와 나스닥 종가는 같은 날짜의 이중축 그래프에 겹치고, 수준이 아니라 일간 변화의 Pearson 상관계수와 인과관계가 아니라는 설명을 함께 표시한다. TradingView S&P 500 히트맵으로 섹터 확산을 함께 본다. 현재일부터 92일 안의 BLS·BEA·FOMC 공식 일정을 날짜·확인 변수·대응 방안으로 표시하며, 중요 일정은 최대 3개의 황금 별표로 제한한다. 사전 예열이 성공해도 07시 이후 첫 실행에서 기준 시각을 다시 기록한다. 미국 AI·데이터센터
  투자와 연결된 반도체·전력 공급망은 시장 국면에 따라 우선순위를 조정하되 구조화 실적에서 ★/○가 확인된 섹터만 승격한다. 종가 출처는 Yahoo Finance와 TradingView, 통화정책은 미 연준, 물가·고용 참고 링크는 BLS로 구분하고 시장 기준일·갱신 시각을 표시한다. 일정 제목은 BLS·BEA·연준의 공식 문서를 새 탭으로 직접 열고, 옆의 **한국어 핵심 설명**은 외부 번역 프록시에 의존하지 않는 대시보드 내부 페이지로 연다.
  뉴스 빈도는 점수화하지 않는다. 외부 사이트 호출은 페이지 렌더 경로에서 분리한다. GitHub 예약 실행·배포 지연 때문에 정확히 07:00 표시를 보장할 수 없으며, 갱신 실패 시 이전 날짜를 숨기지 않고 최근 완료 미국 거래일과 갱신일을 함께 검사해 경고한다.
- Windows 작업 `HeimdallrDashboardAnalysis`는 PC가 켜져 있고 사용자 세션이 실행 중일 때 1분마다 대시보드 LLM 큐를 한 건씩 처리한다. PC가 꺼져도 GitHub worker가 백업하지만 예약은 실제로 수 시간 지연될 수 있다. 로컬 작업은 동시에 중복 실행하지 않으며 Provider가 밝힌 사용량 재개 UTC 전에는 호출하지 않는다.
- 결과 추적의 다음 분기 전망은 네이버 종목별 다음 분기 매출·영업이익 컨센서스를 전년 동분기와 이번 분기 실적에 대조해 섹터 중앙값·QoQ·가속 예상 비율로 표시한다. 영업이익 부호 전환은 성장률로 만들지 않고, 섹터 표본 5개 미만 또는 컨센서스 공백일 때만 직전 추세의 조건부 범위를 보인다.
- 투자 섹터는 매일 유니버스 갱신 직후, 스크리닝 전에 저장한다. 반도체는 정확히
  `반도체 IDM / 반도체 DSP / 반도체 OSAT / 반도체 소재 / 반도체 부품 / 반도체 장비`
  여섯 밸류체인으로 나눈다. 소재·부품·장비는 주요제품 증거로 전공정 `전` 또는
  후공정 `후`를 작은 표식으로 병기하며, OSAT는 정의상 `후`로 표시한다.
  IDM은 양 공정을 함께 할 수 있고 DSP는 설계 단계이므로 공정 표식을 추정하지 않는다.
  저장된 과거 섹터가 전자부품이어도 주요 제품이 반도체 제품임을 명시하면 반도체 부품을 우선한다. 전자부품은 반도체와 무관한 제품이 본업일 때만 유지한다.
- 발굴 목록의 `종목 정보`에서 각 종목의 기존 섹터를 드롭다운으로 선택하거나 `＋ 직접 입력…`의 인라인 입력으로 새 이름을 저장·취소할 수 있으며 종목별 사용자 수정을 브라우저에 저장한다. 선택은 즉시 저장하고 직접 입력은 확인 버튼 또는 Enter로 명시적으로 저장하며, 원래 분류 복원을 제공한다. 반도체 공정 표식 `전`·`후`는 별도 줄이나 셀 끝이 아니라 섹터명 바로 오른쪽에 붙이고 섹터 열은 가장 긴 표준 섹터명과 편집 제어가 보이는 최소 폭으로 둔다. 별도의 섹터 선택·추가·종목별 수정 패널은 두지 않는다. 이 수정은 즉시 필터·정렬·표시에 반영하되 인증 없는 공개 화면에서 서버 공통 분류를 바꾸지 않는다. 운영 공통 분류 변경은 제품 근거를 검증한 수집·분류 배치로 수행한다. 표준 섹터는 `AI`·`화장품_미용기기`·`여행`·`양자컴퓨터`를 포함하며, 과거 `2차전지`·`방산우주/방산·우주`·`식음료`·`기계로봇/기계·로봇` 저장값은 각각 `배터리`·`우주방산`·`음식료`·`로봇기계`로 자동 변환한다.
- 2026-10-03 섹터 편집 표시 개편: 위 연필 버튼은 제거한다. 드롭다운의 `＋ 직접 입력…`으로 인라인 입력·저장·취소에 접근하며 종목별 선택/사용자 저장/원복 기능은 유지한다.
- 결과 추적은 100행마다 저장한다. 발표 당시 판정을 보존하고, 일시적인 조회 실패로 기존 수익률을 지우지 않는다.
- GitHub Actions는 예약 시각보다 늦게 시작될 수 있다. 공시 원천 공개 → 다음 수집 실행 → DB 저장 → 화면 갱신 순서이며,
  변경 발생 순간의 실시간 푸시를 보장하지 않는다. 시세·컨센서스는 매일 06:00 KST 예약 배치에서 갱신한다.

### 10.1 비용 — repo를 public으로 둘 것
- Private repo는 GitHub Actions 무료 **2,000분/월**인데, 시즌 폴링만으로 38회/일 × 2분 × 20영업일 = **1,520분/월**이라 위험하게 근접한다.
- **Public repo는 Actions 무제한 무료.** 시크릿은 GitHub Secrets에 있고 Supabase anon key는 원래 공개 전제 + RLS로 방어되므로 코드 공개가 문제되지 않는다.
- `SEASON_MODE` 리포지토리 변수로 폴링 빈도를 전환한다.
- **잡 안에서 `sleep` 루프를 쓰지 마라.** sleep도 과금된다. 짧은 잡을 여러 번 띄우는 편이 싸다. 잡당 timeout 15분.

### 10.2 시즌 정의

| 분기 | 잠정실적 집중 | 정기보고서 마감 |
|---|---|---|
| 1Q | 4월 중순 ~ 5월 중순 | 5월 15일 |
| 2Q | 7월 중순 ~ 8월 중순 | 8월 14일 |
| 3Q | 10월 중순 ~ 11월 중순 | 11월 14일 |
| 4Q/연간 | 1월 말 ~ 2월 말 | 3월 31일 (사업보고서) |

실제 고부하는 연 4회 × 5주 ≈ **20주**. 나머지 32주는 저빈도.

---

## 11. 비용 설계

현재: 기존 ChatGPT Pro 구독 범위로만 분석하며 OpenAI/Anthropic/Batch API 비용과 추가 크레딧 자동 구매는 0으로 제한한다. 아래 예산은 실청구액이 아니라 비교 가정이다.

| 항목 | 하루 4시간 PC | 24시간 PC |
|---|---:|---:|
| Supabase $25 × 1,400원 가정 | 35,000원/월 | 35,000원/월 |
| PC 100W × 30일 × 300원/kWh | 3,600원/월 | 21,600원/월 |
| 기존 Pro 제외 합계 | 38,600원/월 | 56,600원/월 |
| Pro $200 전액 배분 가정 합계 | 318,600원/월 | 336,600원/월 |

호스팅·Actions 무료 범위, 세금·환율·프로젝트 compute·스토리지·전송량 초과는 별도 확인한다. 실제 Pro 요금제로 대체해야 하며 구독 사용량과 처리 기간은 보장하지 않는다. 권장: 클라우드 16시 지표 작업 + 18시 이후 PC 분석, 과거 분기는 낮은 우선순위로 보충한다.

### 이전 API 비용 기록 (ADR50으로 비활성)

| 항목 | 단가 | 수량 | 분기 비용 |
|---|---|---|---|
| LLM 분석 (Sonnet 5) | 실측 단가를 `cost_log`로 추적 | ★·○의 실제 정보변화 이벤트만 | 월 $27 하드실링 |
| 3단계 서버 웹검색 | $0.01/회 | 종목당 최대 3회, 3단계에서만 | 실제 usage를 위 실링에 합산 |
| 잠정실적 Haiku 폴백 | $0.012/건 | 60건 | $0.72 |
| 일일 요약 생성 | $0.01/일 | 30일 | $0.30 |
| **분기 합계** | | | `잠정 대상 + 정기보고서 대상 + 최근 리포트 최종갱신 대상`의 실호출 합계 |

| 인프라 | 비용 |
|---|---|
| Supabase Free (조직당 활성 프로젝트 2개 — HermesCall이 1개 사용 중) | $0 |
| Vercel Hobby | $0 |
| GitHub Actions (public repo) | $0 |
| DART OpenAPI · KIND · 네이버 | $0 |

**가드레일**: 월 하드실링과 일일 배치 상한은 `src/config/constants.py`가 단일 출처다.
하드실링은 사고의 최대 손실을 제한할 뿐 목표 지출이 아니다. 정상 운영 비용은 동일 근거
재시도 금지, ★·○ 한정, 3단계 종목당 1회·검색 최대 3회 제한으로 먼저 줄인다.

**LLM 단가 검산 (Sonnet 5, 2026-08-13 확인 단가)**
```
입력   4,500 tok × $2 /1M = $0.0090
캐시   2,500 tok × $0.2/1M = $0.0005
출력   3,200 tok × $10/1M = $0.0320
                    합계   = $0.0415 ≈ $0.042
```

---

## 12. 함정 목록 — 조용히 틀리는 것들 (`docs/traps.md`로 분리)

> 아래는 전부 **에러 없이 품질만 나빠지는** 종류다. 테스트 통과는 증거가 아니다.

### T1. DART 정기보고서 누적치 — **이 프로젝트의 급소**
- 1분기보고서(11013): `thstrm_amount` = **3개월 단독**
- **반기보고서(11012): 6개월 누적** → `Q2 = 반기 − Q1`
- 3분기보고서(11014): 3개월 단독 + 9개월 누적 둘 다 제공
- **사업보고서(11011): 12개월 누적** → `Q4 = 연간 − 3Q누적`
- `thstrm_amount`(당기)와 `thstrm_add_amount`(당기누적)를 **반드시 구분**하라.
- → `src/finance/quarterize.py`로 분리하고 **테스트를 먼저 쓸 것.**

### T2. 연결(CFS)/별도(OFS) 혼용
종목별로 하나를 고정하고 `fs_div`에 기록. 분기마다 기준이 바뀌면 성장률이 조작된 것처럼 보인다.

### T3. 재작성(restated) 전년동기
분할·합병·중단영업·회계기준 변경 시 전년동기가 재작성된다. **공시에 실린 전년동기 값을 우선**하고, DB 저장값과 다르면 `restated=true`로 화면에 밝힌다.

### T4. 잠정 ≠ 확정
잠정실적 공정공시 수치와 45일 뒤 확정치가 다를 수 있다. `is_estimate` 필수, `delta_from_preliminary`에 변동 기록. **차이 자체가 유용한 신호다.**

### T5. KIND 상장법인목록은 `html.parser`로 파싱
`lxml`은 코스닥 1,839행 중 **1,282행에서 예외도 경고도 없이 잘라낸다**(HermesCall 2026-08-09 실측 — 코스닥 557곳 30%가 사라짐). 원문 `<tr>` 개수와 대조해 유실을 감지하고 즉시 실패시킬 것. 다른 collector는 lxml이 정상이니 **이 소스만 예외다.**

### T6. KIND 응답의 종목코드 중복
같은 코드가 두 번 실려 오는 행이 있다(실측 36건). code 기준 중복 제거하지 않으면 PK 제약(23505)에 걸려 **캐시 저장이 통째로 실패**하고 매번 라이브 수집으로 되돌아간다(경고만 찍히고 분석은 계속돼 눈에 잘 안 띈다).

### T7. PostgREST max-rows 1,000
`.limit(5000)`을 줘도 1,000행만 온다. 시총 내림차순으로 읽으면 **잘려나가는 건 하위 소형주** — 이 시스템이 발굴하려는 바로 그 구간이다. 반드시 `range()` 페이징.

### T8. 네이버 시총 페이징은 엄격한 내림차순이 아니다
실측으로 순서가 흔들리는 지점이 3곳 발견됐다. "하한 미만을 처음 본 순간"이 아니라 **그 페이지의 마지막 항목까지 하한 미만일 때**만 멈춘다.

### T9. 시크릿에 개행이 섞인다
`os.environ`을 직접 읽지 말고 반드시 `src/utils/env.py`의 `require_env`/`optional_env`(내부에서 `.strip()`). HermesCall에서 값에 개행이 섞여 `httpcore.LocalProtocolError`가 나고 anthropic SDK가 이를 `APIConnectionError`로 감싸 **모든 LLM 호출이 6일간 조용히 실패**한 사고가 있었다.

### T10. 미선언 의존성
새 서드파티 임포트는 반드시 `pyproject.toml`에 선언. 로컬 venv에 수동 설치돼 있으면 로컬 테스트는 전부 통과하고 **GitHub Actions의 깨끗한 `pip install -e .` 환경에서만** 죽는다(HermesCall에서 3회 재발). `lxml`은 임포트가 아니라 **실제 파싱 순간**에만 죽어서 더 악질이었다.
검증: `python -m venv /tmp/x && /tmp/x/bin/pip install -e .` 후 실제 경로 1회 실행.

### T11. 단위를 못 읽으면 추측해서 곱하지 말 것
잠정실적 공시 원문 표는 원/백만원/억원이 섞인다. 단위 파싱 실패 시 **그 항목만 건너뛰고** 그 사실을 화면에 밝힌다. (DART API는 원 단위 정수라 이 문제가 없다 — L2' 파서에만 해당)

### T12. 부호가 바뀌는 구간의 성장률
적자→흑자, 흑자→적자에서 % 계산은 무의미하다. 분모가 0 또는 음수면 `None`을 반환하고 `status_label`을 쓴다.

### T13. 텔레그램 웹훅
`setWebhook` 호출 금지(§8.1). 봇당 1개만 허용되고 덮어쓰기가 조용하다.

### T14. 4Q의 특수성
한국 기업 4Q는 일회성 비용(재고평가손·성과급·손상차손)이 집중되어 OPM이 구조적으로 낮고, 사업보고서 차감으로 산출되므로 **잔차에 모든 회계 조정이 몰린다.** 4Q 스코어에는 신뢰도 플래그를 붙이고, 4Q QoQ 관련 판정은 하지 않는다.

### T15. KIS API — 토큰 재발급 제한과 초당 유량
접근토큰을 매 실행마다 새로 받으면 **발급 자체가 막힌다.** 파일/DB에 캐시하고 만료 전까지 재사용할 것. 유량은 실전계좌 초당 20건이라 1,300종목 순회 시 **토큰버킷 스로틀러가 없으면 중간에 `EGW00201`로 죽는다.** 그리고 **응답 필드명을 추정으로 박지 말 것** — 실제 호출 1회로 확정한 뒤 코드에 넣는다.

### T16. `.env`의 SUPABASE_URL/KEY는 HermesCall 것일 수 있다
프로젝트 폴더의 `.env.txt`에 이미 Supabase 값이 들어 있으나, **Heimdallr는 신규 Supabase 프로젝트를 쓴다**(설계 결정). 값을 그대로 쓰면 HermesCall DB에 Heimdallr 테이블이 생성되어 §2에서 분리하기로 한 이유가 통째로 무너진다. **P0에서 신규 프로젝트 값으로 교체했는지 반드시 확인할 것** — `SUPABASE_URL`의 프로젝트 ref가 HermesCall과 다른지 눈으로 대조한다.

---

## 13. Phase 계획 · 검증 게이트

> **한 세션 = 한 Phase.** 넘길 때마다 `/clear`. 컨텍스트가 커지면 앞에서 정한 규칙(예: "html.parser를 쓸 것")이 뒤에서 조용히 무시된다.

| Phase | 산출물 | 검증 게이트 — 통과 못 하면 다음 Phase 금지 |
|---|---|---|
| **P0** 스캐폴딩 | repo, pyproject, env.py, schema.sql, CLAUDE.md, docs/ | Supabase SQL Editor 적용 후 `python -m src.db.init` 성공 |
| **P1** 유니버스 | `src/universe/` | 시총 1,000억↑ 종목 수가 KIND 원문 `<tr>` 대조와 일치, corp_code 매칭률 ≥ 98%, 업종 제외 리스트 적용 결과 출력 |
| **P2** 분기 재무 ★ | `src/collectors/dart_financials.py`, `src/finance/quarterize.py` | **삼성전자(005930)·리노공업(058470)·에스티아이(039440) × 8분기 매출·영업이익이 DART 원문과 100% 일치.** 특히 **2Q·4Q 집중 확인** |
| **P2.5** 파생지표 | TTM · 2년 스택 · 성장률 · 상태라벨 | 손계산 3건 대조. 부호 전환 케이스 포함 |
| **P3** 스크리너 | `src/screener/gate.py`, `score.py`, `pri.py`, `matrix.py` | 순수 함수 단위 테스트 전부 통과 + 손계산 3건 + **정규화 규칙 검증(컨센 유/무 동일 종목 비교)** |
| **P4** 공시 감지 | `src/collectors/dart_disclosure.py`, `provisional_parser.py` | 과거 30일 replay — 검출률·파서 성공률·**오탐 < 5%** |
| **P5** 컨센서스 | `src/collectors/consensus.py` | 시총 구간별 샘플 50종목 파싱률 + `n_estimates` 분포 보고 |
| **P6** 시세·PRI | `src/collectors/kis_prices.py`, `src/screener/pri.py` | KIS 토큰 캐시 동작 + 초당 20건 스로틀 확인, **응답 필드명 실측 확정**, 지수 대비 상대수익률 3종목 수동 검산 |
| **P7** LLM | `src/analysis/`, `src/utils/cost_guard.py` | 실호출 1회 — 비용 $0.05 이하, JSON 전 필드 채움, 확률 합 ≈1.0, `env='prod'` 기록 |
| **P8** 텔레그램 | `src/notify/telegram.py` | 실발송 1건 + 동일 payload 재호출 시 차단 확인 |
| **P9** 대시보드 | `dashboard/` | 브라우저에서 `/stock/[code]` 렌더 + 8분기 차트 + 2축 산점도 확인 |
| **P10** 자동화 | `.github/workflows/` | 6개 워크플로우 수동 dispatch 각 1회 성공 |
| **P11** 결과추적 | `outcome_tracking` 배선 | 과거 분기 1개로 backfill 후 등급별 초과수익 분포 출력 |

### 13.1 지금 시점의 현실적 일정

오늘이 2026-08-13이므로 **2Q 잠정실적 시즌(7월 중순~8월 중순)이 마무리 중**이다.
- **8월 말까지 P0~P4** → 방금 지나간 2Q 데이터로 **실전 replay 검증** 가능
- **9월 P5~P9** → 대시보드까지
- **10월 초 P10~P11** → 3Q 시즌(10월 중순~11월 중순)을 **첫 실전 무대**로

### 13.2 세션 운영 규칙

**CLAUDE.md는 200줄 이내로 유지한다.** HermesCall의 CLAUDE.md는 1,440줄/138KB(한글 기준 약 5~7만 토큰)까지 비대해져 세션마다 그만큼을 소모한다. 내용 자체는 값지지만 파일 하나에 다 넣은 구조가 문제다.

```
CLAUDE.md                     ← 200줄 이내. 영구 규칙 + 최근 3세션 요약
docs/PRD.md                   ← 이 문서
docs/traps.md                 ← §12 함정 목록 (새 모듈 만들기 전 필독)
docs/decisions/NNN-*.md       ← 되돌리면 안 되는 설계 결정
docs/sessions/YYYY-MM-DD.md   ← 세션별 상세 기록
```

**세션 종료 프로토콜**
1. `docs/sessions/`에 상세 기록 (한 일 / 실측 수치 / 막힌 것 / 다음 세션이 알아야 할 것)
2. 새로 발견한 함정은 `docs/traps.md`에 추가 — **"무엇이 어떻게 조용히 틀리는가"를 반드시 포함**
3. `CLAUDE.md`에는 3줄 이내 요약만. 250줄 초과 시 가장 오래된 항목 삭제
4. 되돌리면 안 되는 결정은 `docs/decisions/`에 ADR로

**"완료" 선언 시 반드시 되물을 것**
> "실제로 돌려서 확인한 수치를 보여줘. 테스트가 통과했다는 말 말고, 실제 데이터로 뭐가 나왔는지."

HermesCall에서 가장 값비쌌던 실수들(lxml 30% 유실, 단위 혼용, PostgREST 1,000행 절단)은 **전부 에러 없이 조용히 품질만 나빠지는 종류**였다.

---

## 14. 리스크

| 리스크 | 가능성 | 영향 | 대응 |
|---|---|---|---|
| 누적치 분해 오류로 Q2/Q4 전면 왜곡 | 높음 | **매우 큼** | P2 검증 게이트. 3사 × 8분기 수동 대조 전에는 다음 Phase 금지 |
| 기저효과를 가속으로 오인 | 높음 | 큼 | 2년 스택 + TTM 최고 + 분기 최고 3중 확인, `base_effect_warning` |
| FnGuide/네이버 구조 변경 → 컨센서스 소실 | 높음 | 중간 | C축은 "없으면 정규화" 설계라 **시스템이 죽지 않는다.** 실패는 정상 케이스 |
| 텔레그램 웹훅 충돌로 HermesCall 봇 사망 | 중간 | 큼 | 발송 전용. `setWebhook` 금지를 CLAUDE.md에 명시 |
| 잠정실적 양식 다양성 → 파서 실패 | 중간 | 작음 | Haiku 폴백 → 45일 뒤 확정치로 자동 보정 |
| 게이트 통과 종목 과다(피크일 30+) | 중간 | 중간 | ★○만 알림, 상위 15 컷, 나머지는 대시보드 |
| **실적 가속이 이미 주가에 반영됨** | **높음** | **큼** | **PRI 별도 축 + 2축 매트릭스 + △등급 분리** ← v2 핵심 대응 |
| 스코어 가중치가 자의적 | 확실 | 중간 | `raw_*` 전량 저장 + `outcome_tracking` → 시즌 2회 후 IC 기반 조정 |
| Supabase 500MB 초과 | 낮음 | 중간 | 1,300종목 × 12분기 ≈ 15MB. 공시 원문은 **저장하지 않고 DART 링크만** |
| Supabase 1주 무활동 pause | 낮음 | 중간 | 매일 크론이 돌아 해당 없음 |

---

## 부록 A. 상수 테이블

> **전부 한 파일(`src/config/constants.py`)에 모은다.** HermesCall은 딥분석 문턱이 3곳(triage.py · workflow yml · costActions.ts)에 흩어져 있어 조용히 어긋난 적이 있다.

```python
# 유니버스
MARKET_CAP_FLOOR_KRW      = 100_000_000_000   # 1,000억원
MIN_QUARTERS_HISTORY      = 5                 # 신규 상장 판정

# 게이트
G4_OPM_DELTA_MIN_PP       = 0.0    # OPM YoY 상승 — 크기가 아니라 방향만 본다

# 스코어 배점
SCORE_WEIGHTS = {"A": 35, "B": 32, "C": 15, "D": 18}
A_WEIGHTS = {"a1": 10, "a2": 15, "a3": 4, "a4": 6}
B_WEIGHTS = {"b1": 14, "b2": 7,  "b3": 6, "b4": 5}
C_WEIGHTS = {"c1": 9,  "c2": 6}
D_WEIGHTS = {"d1": 6,  "d2": 4,  "d3": 4, "d4": 4}

# 스코어 구간 경계
A1_DELTA_MAX_PP           = 20.0    # 매출 YoY 델타 만점 기준
A2_DELTA_MAX_PP           = 40.0    # 영업이익 YoY 델타 만점 기준
B1_OPM_TIERS_PP           = (1.0, 3.0, 5.0)
B2_TTM_OPM_TIERS_PP       = (0.5, 2.0)
C1_SURPRISE_TIERS_PCT     = (3.0, 10.0, 20.0)
C2_SURPRISE_TIERS_PCT     = (2.0, 5.0, 10.0)
D2_DILUTION_TIERS_PCT     = (2.0, 5.0)
D4_LIQUIDITY_TIERS_KRW    = (500_000_000, 1_000_000_000)

# 컨센서스
MIN_ESTIMATES             = 2       # 추정기관 1개는 컨센서스가 아니다

# PRI 4.0 — 주가 영향 핵심 5개 요인
PRI_NEW_WEIGHTS = {"earnings_reaction": 20, "expectation_gap": 20,
                   "earnings_vs_multiple": 20, "valuation_burden": 20,
                   "momentum_overheat": 20}
PRI_CORE_MIN_DENOMINATOR = 60
PRI_MIN_CONFIDENCE = 80

# 매트릭스 임계
SCORE_HIGH                = 75
SCORE_MID                 = 60
PRI_LOW                   = 40
PRI_HIGH                  = 65

# 알림
FLASH_DAILY_MAX           = 15
NOTIFY_GRADES             = ("★", "○")

# 비용
MONTHLY_COST_CEILING_USD  = 27
DAILY_ANALYSIS_LIMIT      = 120
EXCERPT_BUDGET_CHARS = 2400
EXCERPT_MAX_CHARS = 2600
LLM_INPUT_TOKEN_BUDGET = 16000
SONNET_INPUT_PER_MTOK     = 2.0     # 날짜 분기 로직 금지
SONNET_OUTPUT_PER_MTOK    = 10.0
SONNET_CACHE_READ_PER_MTOK = 0.20
HAIKU_INPUT_PER_MTOK      = 1.0
HAIKU_OUTPUT_PER_MTOK     = 5.0

# KIS Open API
KIS_BASE_URL              = "https://openapi.koreainvestment.com:9443"
KIS_RATE_LIMIT_PER_SEC    = 18      # 실전 20건, 안전 마진 2건
KIS_TOKEN_CACHE_PATH      = ".cache/kis_token.json"
KIS_TR_PRICE              = "FHKST01010100"
KIS_TR_DAILY_CHART        = "FHKST03010100"
KIS_ALLOWED_PATHS         = (       # 주문 API 호출 금지 — 화이트리스트
    "/oauth2/tokenP",
    "/uapi/domestic-stock/v1/quotations/inquire-price",
    "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice",
)
```

---

## 부록 B. 업종 예외 처리 (게이트 G3)

### B.1 제외 (분석 대상 아님)

| 구분 | 이유 |
|---|---|
| 은행 · 보험 · 증권 · 여신금융 · 저축은행 | 매출액 개념이 다르고 영업이익률이 무의미 |
| 지주회사 (순수지주) | 연결 매출이 자회사 합산이라 가속 판정 왜곡 |
| 부동산 임대·공급업 · 리츠 | 분기 실적 개념 부적합 |
| 스팩(SPAC) | 실적 없음 |

> KRX 업종 코드 기반으로 판정하되, 회사명에 "홀딩스"·"지주"가 포함되면서 매출총이익률이 비정상적으로 높은 경우를 지주회사 보조 판정으로 쓴다. **판정 결과를 `krx_universe.exclude_reason`에 기록해 나중에 검증 가능하게 할 것.**

### B.2 주의 표시 (제외하지 않되 `sector_caveat = true`)

| 구분 | 주의 사항 |
|---|---|
| 건설 · 조선 · 플랜트 | 진행기준 매출이라 분기 변동이 크다. 같은 분기 수주 원문은 확인 포인트로 표시하되, 수주잔고 QoQ는 비교 분기 원문이 없어 만들지 않는다. |
| 바이오 · 제약(신약개발) | 매출이 미미하거나 마일스톤 일시 인식이라 가속 판정이 왜곡 |
| 게임 | 신작 출시 분기에만 급증하는 단발 패턴 |
| 조선기자재 · 방산 | 수주 인식 시점 편중 |

`sector_caveat`가 붙으면 등급은 유지하되 알림 본문과 대시보드에 주의 문구를 표시한다.

---

### 종목 상세 해석 보강 (2026-10-04 · §7 / §9.1)

- 산업 내 위치는 실적 백분위를 대리 지표로 쓰지 않는다. 제품 범위 한정 독점·글로벌/국내 점유율·확인된 글로벌 고객 공급망을 공시 원문과 연결하고 근거 부족은 분모 제외한다(ADR 27).
- 산업 위상·점유율·공시 근거와 한계 설명은 기존 투자 매력도 `산업 내 위치` 행 안에 통합한다. 별도의 위상 카드나 점수 항목을 추가하지 않는다.
- 클릭형 Anthropic 분석은 중첩 strict grammar 초과를 피하기 위해 Adapter 전송 형식만 작은 `cells` 목록과 필수 `confidence` 열거값으로 단순화한다. 각 셀의 경로·인덱스·문자열·숫자·불리언 타입을 직접 강제하며 JSON을 문자열 안에 넣지 않는다. 미사용 셀 필드의 0/false는 전송 자리표시자로만 무시하며 보고서 값으로 채우지 않는다. 목록의 누락·중복·인덱스 공백·관련 배열 길이 불일치는 복원 실패다. 복원 후 기존 Canonical 필수 항목·열거값·타입·수치 검증을 통과해야 저장한다. 빈 신뢰도는 원문에 명시된 모순 없는 신뢰도 문구가 있을 때만 정규화한다. 실패도 usage를 보존하며 모델/Provider 자동 대체나 비용 한도 상향을 하지 않는다. 무료 토큰 계수는 grammar 컴파일 성공의 증거가 아니며 웹검색을 하지 않은 실행은 검색했다고 표시하지 않는다.
- 최근 4개 실제 분기별 매출/GPM·영업이익/OPM·YoY의 원인·경제적 의미·지속성/반증을 분리한다. 원인 미검증은 명시하며 기존 종합 분석을 다른 지표 원인으로 복사하지 않는다.
- 명시적 LLM 클릭은 최신 자료로 새 접수한다. 진행 중 요청은 재사용하고 이전 판단을 강조/변경/수정/신규로 비교한다. 이전 다음 분기 확인 항목은 후속 자동/클릭 분석에 전달하고 미발표 항목을 실패로 단정하지 않는다.
- 잠정/확정 발표 표시는 분리된 색상·범례로 표시한다. 가격/MACD/RSI/수급은 동일 거래일축과 왼쪽 툴팁을 사용한다. 수급 공백은 0이 아니라 결측이다.
- 섹터 비교는 표시 비교군 내 시총 내림차순·기업명만 표시하고 영업이익 YoY 상위 3개는 녹색이다. 흑전/적전의 가짜 성장률은 순위에 넣지 않는다.
- PRI 피드백은 기존 일간 결과 검증을 유지하되 표본 부족 시 자동 기준 변경을 보류한다. 임의 가중치 변경·좋은 수익률에 맞춘 사후 최적화는 하지 않는다.

## 출처

- [코스닥 10곳 중 6곳은 증권사 리포트 '0건' — 헤럴드경제 (2026-06, 에프앤가이드 집계)](https://biz.heraldcorp.com/article/10770445)
- [OPEN DART 공시검색 API 개발가이드](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001)
- [OPEN DART 다중회사 주요계정 API 개발가이드](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019017)
- [OPEN DART 주식의 총수 현황 API 개발가이드](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS002&apiId=2020002)
- [Anthropic 모델 가격표](https://platform.claude.com/docs/en/about-claude/pricing)
- [Supabase Pricing (Free: 활성 프로젝트 2개, 1주 무활동 pause)](https://supabase.com/pricing)
- [The Market Sentiment Trend, Investor Inertia, and Post-Earnings Announcement Drift: Evidence from Korea's Stock Market, *Sustainability* 11(18):5137 (2019)](https://doi.org/10.3390/su11185137)
- [Investor Attention from Internet Search Volume and Underreaction to Earnings Announcements in Korea, *Sustainability* 12(22):9358 (2020)](https://www.mdpi.com/2071-1050/12/22/9358)
- [FnGuide 컨센서스 페이지](https://comp.fnguide.com/SVO2/asp/SVD_Consensus.asp?gicode=A005930)
- 참고 코드: `C:\Claude\dev\HermesCall` — CLAUDE.md, src/screener/quant_filters.py, src/orchestrator/pipeline.py, src/universe/krx_listing.py, src/utils/cost_guard.py, src/db/schema.sql, dashboard/lib/


### 8.7 L. 공통 근거 패키지·미확보 재조사·사용량 자동 재개 (2026-10-11)

telegram_bridge/optimization_policy.md가 실행 정본이다. Codex facts/gaps/thesis/artifacts 패키지, Claude 공백별 검색·분석 시도 증거, 핵심 원문 독립 검증, 전체 양식 보존과 프로그램 게시·PPT 재사용을 적용한다. 산업 자료는 전체 폴더의 최근 달력상 3개월 발행 자료이며 날짜 미확인은 공백으로 넘긴다. 사용량은 실패로 종료하지 않고 체크포인트·같은 ID/세션에서 자동 재개한다. Telegram 주기별 중단/재개 알림은 중복/불확실 재전송을 차단하고 JARVIS는 무발송이다. 프로세스 종료 확인 없는 재실행과 sent 재처리는 금지한다.

### 8.7 N. Codex 파일 전달·자동 Claude·최종 Notion 단일 게시 (2026-10-11)

Telegram에는 Codex 시작·파일 인계 완료, Claude Code 실제 시작·최종 Notion 검수 완료를 각각 새 메시지로 알린다. Codex 완료 알림이 자동 Claude 큐 접수보다 먼저이며 최종 Claude 완료 메시지에만 PPT 작성 버튼을 표시한다. 재실행/불확실 발송을 중복 통지하지 않고 source=jarvis 무발송을 유지한다.

사용자가 2번 방식으로 변경을 승인했다. 새 요청은 Codex 전체 양식 원고/표/차트/원문/템플릿 snapshot을 SHA-256과 함께 보존하고 자동 Claude로 인계한다. Codex 중간 Notion과 Claude 승인 버튼은 생략한다. Claude는 핵심 원문 독립 검증과 모든 gap 검색·분석을 시도하고 최초 판단/검증 판단/변경·유지 근거 비교 표를 남긴다. 최종 지정 Notion 전체 재조회·gap-review·comparison-review·실파일 검증 마커가 있어야 부모 요청을 sent로 기록하고 PPT 버튼을 표시한다. PPT는 이 버튼 클릭 후에만 작성한다. 인계/완료 장애는 같은 ID·체크포인트에서 복구하며 기존 완료 코세스·sent 요청을 재실행하지 않는다. 사용량 부족 알림/재설정 시각 복구, 최근 달력상3개월 발행 자료, Telegram 리서치 제외와 JARVIS 무발송을 유지한다. 정본 `telegram_bridge/optimization_policy.md` N절·ADR48.

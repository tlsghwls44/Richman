# Tech Stack Decision / Architecture Study

기준일: 2026-09-12 · 상태: 권고안 비교, 제품 구현 기술의 최종 채택은 승인 대기

## Open Source 비교

공식 문서의 설계와 코드 구조를 참고했으며 각 엔진을 설치·실행·벤치마크한 결과는 아니다. 코드를 복사하거나 한국시장 체결/회계/라이선스를 대신 해결한다고 가정하지 않는다.

| Dimension | QuantConnect LEAN | NautilusTrader | Freqtrade | Backtrader | VectorBT |
|---|---|---|---|---|---|
| Event model | 데이터 이벤트·algorithm framework | Event-driven·ports/adapters | 주로 candle loop·callbacks | Cerebro event loop | 배열/벡터화 portfolio simulation |
| Strategy contract | Universe/Alpha/Portfolio/Risk/Execution | Strategy lifecycle·event handlers | Strategy callbacks·entry/exit | Strategy next/notify_order | Signals/orders 기반 연구 |
| Data model | 다자산 subscription/security | Typed instrument/tick/bar | 거래소·candle 중심 | Data feed/lines | 정렬된 배열·records |
| Portfolio | Portfolio targets·holdings | Account/position/cache | Wallet·trade model | Broker/value/position·Sizer | Simulation portfolio |
| Risk model | Framework risk stage | Risk/execution 경계 | Protection·strategy rules | 사용자 구현 비중 큼 | 사전/모의 제약 중심 |
| Execution | Brokerage/fill model | OMS·execution engine·adapter | Crypto exchange adapter | Broker/store/order | 모의 fills, 운영 OMS 아님 |
| Backtest/Live parity | 공유 algorithm, 현실 fill 차이 | 공유 event architecture | Backtest/dry/live 차이 검증 필요 | 공유 strategy, broker 지원 별도 | Live parity 제공 엔진으로 채택 안 함 |
| Persistence | Deployment별 state 설계 필요 | Cache/backing store·reconciliation 개념 | SQLAlchemy trade persistence | 내구성 OMS 직접 설계 필요 | Research records 저장, 금융 state recovery 별도 |
| Observability | Logs/statistics/runtime outputs | Logs/events/diagnostics | REST/notifications/logs | Analyzer/Observer/log 확장 | Stats/plots |
| Testing 참고 | Model/unit/regression 구조 | Domain/component/integration | Lookahead/recursive analysis 등 | Feed/broker/strategy fixtures | 배열 계산·metric 회귀 |
| 한국 MVP 적합성 | 폭넓지만 통합·운영 복잡도 | 강한 실행 설계 참고, 학습 비용 | Crypto 전제·KR 기업행위 차이 | 소형 baseline 참고, durable OMS 부족 | 연구 속도 비교용 |
| 권고 | Framework 경계 참고 | UNKNOWN/복구/adapter 참고 | 운영·bias 검사 참고 | Event/fill baseline 참고 | 보조 연구 도구, 주문 권한 없음 |

1차 자료: [LEAN framework](https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/overview), [Nautilus architecture](https://nautilustrader.io/docs/latest/concepts/architecture/), [Nautilus cache](https://nautilustrader.io/docs/latest/concepts/cache/), [Nautilus execution](https://nautilustrader.io/docs/latest/concepts/execution/), [Freqtrade basics](https://www.freqtrade.io/en/stable/bot-basics/), [Freqtrade advanced setup](https://www.freqtrade.io/en/stable/advanced-setup/), [Freqtrade lookahead](https://www.freqtrade.io/en/stable/lookahead-analysis/), [Backtrader Cerebro](https://www.backtrader.com/docu/cerebro/), [Backtrader orders](https://www.backtrader.com/docu/order/), [VectorBT portfolio](https://vectorbt.dev/api/portfolio/base/).

## License 경계

| Project | 기존 확인 기준 | 적용 주의 |
|---|---|---|
| LEAN | Apache-2.0 | 배포·dependency 조건 별도 검토 |
| NautilusTrader | LGPL-3.0 계열 | 링크·수정·배포 조건 검토 |
| Freqtrade | GPL-3.0 계열 | 파생/배포 의무 검토 |
| Backtrader | GPL-3.0 계열 | 코드 복사/배포 전 검토 |
| VectorBT | Apache-2.0 + Commons Clause | 무제한 순수 Apache로 표시 금지 |

근거: [LEAN repo](https://github.com/QuantConnect/Lean), [Nautilus repo](https://github.com/nautechsystems/nautilus_trader), [Freqtrade repo](https://github.com/freqtrade/freqtrade), [Backtrader repo](https://github.com/mementum/backtrader), [VectorBT LICENSE](https://github.com/polakowo/vectorbt/blob/master/LICENSE.md). 채택 버전의 실제 LICENSE를 다시 확인하며 법률 자문이나 포괄적 사용 승인으로 해석하지 않는다.

## 권고 Stack

| 영역 | 권고 | 이유 / 채택 전 확인 |
|---|---|---|
| Backend/core | Python 3.12+, FastAPI, Pydantic | 연구·계약 재사용, 버전 호환성 lock |
| Research | NumPy/pandas, DuckDB/Parquet | 설명 가능한 baseline·대용량 분리 |
| Operational DB | PostgreSQL, Supabase 우선 후보 | 관계·트랜잭션·managed 운영 |
| ORM / Migration | SQLAlchemy + Alembic | 공식 migration 경로 하나 |
| Broker I/O | 명시적 timeout의 HTTP/WS client | 주문 자동 retry 금지 |
| Frontend | Next.js/React/TypeScript | 사용자 제안 stack, 최소 UI |
| Backend quality | ruff, pytest, mypy 또는 pyright | 정적 검사·계약·회귀 |
| Frontend quality | lint, TypeScript, Vitest 등 | 실제 scaffold와 일치시켜 선택 |
| Scheduler | Worker/process manager + DB job state | 거래 calendar·중복 실행 통제 |
| Deploy | Vercel frontend + 저비용 VM worker | 장시간 프로세스 분리 |
| CI | GitHub Actions | feature/PR 검증 정책 |
| AI | 후속 read-only research/report adapter | 금융 권한 부여 없음 |

현재 Accepted ADR은 [Decision index](../decisions/README.md)에서만 판정한다. 위 권고표는 기술 채택·외부 서비스 구매 승인 기록이 아니다. Python/Next/Supabase/Vercel/Alembic의 구체 버전·요금제·계정 연결은 Phase 1 승인을 기다린다.

## 지금 제외

Premature microservices, Kubernetes, Kafka/복잡한 bus, 필수 Redis, GPU/ML, 범용 거래소 엔진, 최적화 Portfolio, AI everywhere를 채택하지 않는다. 단순하고 테스트·관측·복구·설명이 가능한 구성을 우선한다.

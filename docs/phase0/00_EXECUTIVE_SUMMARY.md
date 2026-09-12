# Phase 0 — Executive Summary

기준일: 2026-09-12  
상태: 설계 기준선 / CONDITIONAL_PASS / Phase 1 승인 대기

## 목적과 산출물의 성격

Richman은 한국 주식시장의 Research → Backtest → Out-of-Sample → PAPER → Operational Validation → Live Readiness Audit를 지원하는 개인용 Quant Trading Platform이다. 목표는 검증 가능한 의사결정과 안전한 운영이며 수익 보장이 아니다.

이번 인계본은 기존 대화에 정리된 Phase 0 연구·설계를 GitHub 문서로 정규화한 것이다. 기존 파일을 그대로 복사한 아카이브가 아니며, 저장소 사전 점검 시에는 README.md만 존재했다. 새 대규모 조사, 전략 구현, API 주문 시험, 계정·클라우드 배포는 수행하지 않는다. 외부 자료는 조사 시점 기준이며 실제 도입 전에 해당 Phase의 차단 조건을 재확인한다.

## 권고안

| 영역 | 권고 | 결정 상태 |
|---|---|---|
| 대상 | KOSPI/KOSDAQ 보통주, 초기 체결 venue는 KRX | MVP 설계 제안 |
| 운용 | 현금 long-only, 일봉 연구, 주간 리밸런싱 우선 | 검증할 가설 |
| 서비스 | 공통 Python Core + FastAPI + 별도 장기 실행 Worker + Next.js | 기술 선택은 Phase 1 승인 대상 |
| 저장 | PostgreSQL 운영 상태, Parquet 이력, DuckDB 분석 | 도입·데이터 보관 권한 확인 필요 |
| 전략 | 가격 기반 V0와 PIT 재무 기반 V1을 별도 버전으로 평가 | 수익성 미검증 |
| 운영 | GitHub PR, CI, 프런트엔드 Preview, VM Worker | 단계별 구축 |
| 안전 | LIVE 기본 비활성, PAPER 우선, Risk 우회 금지 | 구속력 있는 정책 |

KOSPI/KOSDAQ는 상장시장 구분이고 KRX/NXT는 거래 venue 구분이다. 동일 개념으로 모델링하지 않는다.

## Phase 0 Gate

전체 판정은 [PHASE_0_REVIEW.md](PHASE_0_REVIEW.md)를 따른다. CONDITIONAL_PASS는 제한된 Phase 1 기반 작업을 제안할 수 있다는 뜻이다. 전략 승인, 데이터 라이선스 승인, PAPER 운영 승인 또는 LIVE readiness를 의미하지 않는다.

핵심 미결 사항:

- 상장폐지·거래정지·기업행위의 과거 이력을 포함하는 합법적 데이터 확보.
- 최초 공시와 정정 공시를 구분하는 point-in-time 재무 데이터.
- KIS 현재 호출 한도, PAPER 지원 범위, 최근 KRX/NXT 공지, WebSocket 전송 보안.
- 데이터의 내부 저장·백테스트·LLM 전달 권한을 각각 확인.
- 유료 인프라·데이터 예산, Private GitHub의 승인 기능, 복구 증거.

## MVP 성공 기준

동일 입력의 재현 가능한 Factor/Ranking/Target, 거래비용과 공개 시점 통제, 주문 중복 방지, UNKNOWN 주문 복구, Broker reconciliation, Risk 차단, 재시작 안전성, Audit trail, 배포 추적성이 기준이다. 구현되지 않은 기능을 테스트 통과로 표시하지 않는다.

## 범위와 다음 단계

이번 변경은 문서·ADR·무비밀 설정 예시뿐이다. Phase 1에서 만들 코드나 동작하지 않는 CI는 포함하지 않는다. [기술 비교](TECH_STACK_DECISION.md), [전체 로드맵](PROJECT_ROADMAP.md), [Phase 1 제한 범위](../phase1/FOUNDATION_SCOPE.md)를 함께 읽는다.

LIVE는 별도 환경, 별도 자격증명, 수동 배포 승인과 별도 주문 활성화 승인이 필요하다. 배포 또는 main merge가 주문을 유발해서는 안 된다.

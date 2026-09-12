# Richman

Personal Autonomous Quant Trading Platform

한국 주식시장을 대상으로 연구·검증·PAPER 운영을 거쳐 자동화 가능한 Quant Trading Platform을 구축한다. 높은 수익률이 아니라 재현성, 설명 가능성, 위험 통제와 복구 가능성이 목표다.

## Current Phase

Phase 0 설계 기준선 정리 / **CONDITIONAL_PASS** / Phase 1 Pending Approval

현재는 문서와 안전한 설정 예시뿐이다. 실행 가능한 Backend, Frontend, Worker, CI, Broker 연동은 아직 없다. [Phase 0 Review](docs/phase0/PHASE_0_REVIEW.md)의 조건부 통과는 구현·투자성과·LIVE readiness 승인이 아니다.

공식 Source of Truth는 [tlsghwls44/Richman](https://github.com/tlsghwls44/Richman)이다. 변경은 feature branch → PR → 검증 → review → main을 따른다. 초기화 PR의 제안과 main에 승인·병합된 기준선을 구분한다.

## Goal / Core Flow

Market Data → Universe → Factor Engine → Ranking → Portfolio → Strategy → Risk → OMS → Execution → Korea Investment Open API

Financial/Macro/Disclosure 데이터, Sector/Regime, Audit, Monitoring과 Reconciliation이 이 흐름을 보완한다. [System Architecture](docs/phase0/SYSTEM_ARCHITECTURE.md)에 상세 경계와 다이어그램이 있다.

## Safety

- LIVE Trading Disabled. PAPER first.
- PAPER와 LIVE credential·계정·상태를 분리한다.
- Strategy는 Broker를 직접 호출하지 않으며 Risk Engine을 우회하지 않는다.
- AI has no direct broker authority.
- 배포·main merge·재시작은 자동 주문을 유발하지 않는다.
- Production/LIVE는 수동 승인, LIVE 주문 enable은 별도 명시적 승인이 필요하다.
- .env.example은 미래 설정 계약 예시이며 현재 런타임 안전장치가 구현됐다는 뜻이 아니다.

## Repository Structure

| 경로 | 실제 내용 |
|---|---|
| docs/phase0/ | 21개 연구·설계 문서와 Phase 0 Review |
| docs/decisions/ | 채택된 정책 ADR 및 미결 기술 선택 목록 |
| docs/phase1/FOUNDATION_SCOPE.md | 다음 Work의 제한 범위·수용 기준 |
| .gitignore | Secret·로컬 데이터·생성 파일 제외 |
| .env.example | 빈 Secret 값·비활성 매매 기본값 |

apps, services, core, migrations, infra, tests, workflows의 빈 폴더를 미리 만들지 않는다. 실제 파일이 필요한 Phase에서만 생성한다.

## Development Lifecycle

Research → Backtest → Out-of-Sample → PAPER → Operational Validation → Live Readiness Audit

Live Readiness Audit 이후에도 자동 LIVE 전환은 없다. 수익성 주장을 하려면 별도의 데이터와 검증 증거가 필요하다.

## Start Here

[Executive Summary](docs/phase0/00_EXECUTIVE_SUMMARY.md) · [Phase 0 Review](docs/phase0/PHASE_0_REVIEW.md) · [ADR Index](docs/decisions/README.md) · [Roadmap](docs/phase0/PROJECT_ROADMAP.md)

현재 install/run 명령은 없다. 다음 구현 범위는 [Recommended Phase 1 Scope](docs/phase1/FOUNDATION_SCOPE.md)이며 별도 승인을 기다린다.

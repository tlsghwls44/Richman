# ADR-007: PAPER before LIVE

Status: Accepted (policy only; implementation pending)  
Recorded: 2026-09-12

## Authority

Master Prompt 및 현재 사용자 LIVE Safety Boundary.

## Context

연구 결과만으로 실제 주문·복구·손실 통제를 검증할 수 없다.

## Decision

Research/Backtest/OOS/PAPER/Operational Validation/Live Readiness Audit 순서를 유지한다. LIVE는 기본 비활성이고 별도 credential, 수동 배포 승인, 별도 사용자 enable이 필요하다.

## Alternatives

main merge→LIVE 즉시 주문, PAPER credential 재사용은 금지한다.

## Consequences

일정·Backtest 성과만으로 LIVE 승인이 나지 않는다. PAPER 기간과 실패 시험도 별도 evidence gate이며 현재 모두 미실행이다.

[Decision index](README.md) · [Phase 0 Review](../phase0/PHASE_0_REVIEW.md)

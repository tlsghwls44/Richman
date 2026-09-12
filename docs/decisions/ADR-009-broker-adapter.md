# ADR-009: Broker Adapter Pattern

Status: Accepted (policy only; implementation pending)  
Recorded: 2026-09-12

## Authority

Master Prompt의 BrokerAdapter 및 Mode 분리 요구.

## Context

Broker별 인증·TR·pagination·응답 형식이 Strategy로 퍼지면 검증과 교체가 어렵다.

## Decision

Broker-specific I/O를 Adapter로 격리하고 공통 Order/Execution/Position domain에 매핑한다. BACKTEST/PAPER/LIVE adapter와 credential을 분리한다. 초기 KIS 통합은 후속 Phase에서만 수행한다.

## Alternatives

Strategy의 직접 KIS endpoint 호출과 Mode별 전략 복제를 금지한다.

## Consequences

Sample 지원이 production 계약을 보장하지 않는다. Adapter가 Risk 우회 권한을 가지지 않으며 timeout/UNKNOWN과 pagination 계약 시험이 필요하다.

[Decision index](README.md) · [Phase 0 Review](../phase0/PHASE_0_REVIEW.md)

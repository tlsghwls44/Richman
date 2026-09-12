# ADR-008: Deterministic Trading Authority Boundary

Status: Accepted (policy only; implementation pending)  
Recorded: 2026-09-12

## Authority

Master Prompt의 AI 직접 주문 및 Risk 우회 금지 요구.

## Context

자유형 LLM 출력·Strategy side effect가 직접 Broker 권한을 가지면 재현성·감사·통제가 깨진다.

## Decision

Approved data/model → Strategy/Portfolio → Risk → OMS → Execution → Broker만 금융 경로로 허용한다. AI는 읽기·설명·보고서를 보조하며 Broker Secret과 주문 도구 권한을 갖지 않는다.

## Alternatives

LLM BUY/SELL 자연어를 주문으로 직결하거나 Strategy에 Broker client를 주입하지 않는다.

## Consequences

Typed contract, permit 재검증, 코드/권한 경계와 critical tests가 필요하다. 정책을 적었다고 runtime enforcement가 구현된 것은 아니다.

[Decision index](README.md) · [Phase 0 Review](../phase0/PHASE_0_REVIEW.md)

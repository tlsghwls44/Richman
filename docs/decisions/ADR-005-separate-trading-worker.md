# ADR-005: Separate Long-running Trading Worker

Status: Accepted (policy only; implementation pending)  
Recorded: 2026-09-12

## Authority

Master Prompt의 장시간 Worker 및 Vercel serverless 실행 금지 요구.

## Context

시장 세션·미확정 주문·reconciliation은 요청 단위 UI/API 수명과 다르다.

## Decision

API와 별도의 장기 실행 Trading Worker를 둔다. 계정별 단일 활성 sender와 재시작 복구 경계를 설계한다. 구체 VM/process manager 도입은 후속 승인 대상이다.

## Alternatives

Vercel serverless 안에서 주문 Worker를 실행하거나 API restart에 주문 수명을 종속시키지 않는다.

## Consequences

프로세스 health와 trading enable을 분리해야 한다. Worker skeleton이나 배포는 이번 PR에 포함하지 않는다.

[Decision index](README.md) · [Phase 0 Review](../phase0/PHASE_0_REVIEW.md)

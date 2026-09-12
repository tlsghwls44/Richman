# ADR-006: Vercel Preview Only

Status: Accepted  
Date: 2026-09-12  
Scope: Phase 1 Foundation

## Authority / Context

사용자는 Vercel Preview 사용을 승인했다. Production deployment는 이번 범위에서 제외했다.

## Decision

Frontend 배포 후보를 Vercel Preview로 채택한다. 실제 Richman Git/project 연결은 USER_ACTION_REQUIRED이며 배포 완료로 표시하지 않는다.

## Alternatives

계정 인증·연결을 우회하거나 기본 production deployment를 강제하지 않는다.

## Consequences

Node 24, apps/web root, Preview 환경·Git SHA가 필요하다. Native preview가 CI와 병렬일 수 있어 CI-gated 정책을 연결 시 확인한다. VERCEL_ENV=production build는 거부한다.

[Phase 1 Acceptance](../phase1/ACCEPTANCE.md) · [Decision index](README.md)

# ADR-003: Next.js / React / TypeScript

Status: Accepted  
Date: 2026-09-12  
Scope: Phase 1 Foundation

## Authority / Context

Next.js/React/TypeScript를 사용자 Phase 1 지시로 채택한다.

## Decision

App Router의 최소 server-rendered 상태 화면, 서버 측 API 조회, npm lock, Node 24를 사용한다. Web/API identity와 DB readiness를 분리한다.

## Alternatives

대규모 Dashboard·SPA 상태 관리·UI component suite는 현재 필요하지 않다.

## Consequences

API 미연결을 Healthy로 표시하지 않는다. 실제 Broker/DB Secret은 client에 주입하지 않고 canary build로 분리를 시험한다.

[Phase 1 Acceptance](../phase1/ACCEPTANCE.md) · [Decision index](README.md)

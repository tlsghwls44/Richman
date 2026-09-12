# ADR-004: PostgreSQL / SQLAlchemy Foundation

Status: Accepted  
Date: 2026-09-12  
Scope: Phase 1 Foundation

## Authority / Context

PostgreSQL/SQLAlchemy를 승인된 Phase 1 기반으로 채택한다. Supabase는 비운영 후보로만 허용됐다.

## Decision

psycopg 기반 engine/session factory와 명시적 readiness SELECT 1을 제공한다. CI는 PostgreSQL 17 disposable DB를 사용한다.

## Alternatives

SQLite를 PostgreSQL integration evidence로 대체하지 않는다. Supabase provider 종속 코드는 추가하지 않는다.

## Consequences

실제 Supabase 프로젝트는 미연결이며 기존 비활성 프로젝트를 변경하지 않았다. DB 미설정/장애는 503, migration은 자동 startup 동작이 아니다.

[Phase 1 Acceptance](../phase1/ACCEPTANCE.md) · [Decision index](README.md)

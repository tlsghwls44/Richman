# ADR-011: Alembic as the Single Migration Path

Status: Accepted  
Date: 2026-09-12  
Scope: Phase 1 Foundation

## Authority / Context

사용자는 Phase 1에서 Alembic을 공식 migration 경로로 승인했다.

## Decision

Alembic 0001_foundation baseline을 두고 현재는 version table만 생성한다. 실제 PostgreSQL에서 upgrade·재실행·check를 검증한다.

## Alternatives

Supabase Dashboard DDL과 별도 migration history를 병행하지 않는다. Trading domain 전체 schema를 미리 만들지 않는다.

## Consequences

DSN은 Secret 설정으로 전달하며 alembic.ini에 저장하지 않는다. APP_ENV=PRODUCTION migration을 거부한다. 실제 대상의 비운영 여부는 별도 확인해야 한다.

[Phase 1 Acceptance](../phase1/ACCEPTANCE.md) · [Decision index](README.md)

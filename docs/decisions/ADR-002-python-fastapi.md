# ADR-002: Python / FastAPI Backend

Status: Accepted  
Date: 2026-09-12  
Scope: Phase 1 Foundation

## Authority / Context

Python 3.12+, FastAPI, Pydantic와 SQLAlchemy를 사용자 Phase 1 지시로 채택한다.

## Decision

services/api의 app factory, core의 typed config·logging·DB 연결을 사용한다. Python 3.12에서 실제 CI를 실행하며 dependency hash lock을 보관한다.

## Alternatives

다른 backend 언어·framework 도입보다 공유 Python 연구 기반과 사용자 승인 stack을 우선한다.

## Consequences

Backend는 health/version만 제공한다. LIVE/enable은 config validation에서 거부하며 Broker Secret을 읽지 않는다.

[Phase 1 Acceptance](../phase1/ACCEPTANCE.md) · [Decision index](README.md)

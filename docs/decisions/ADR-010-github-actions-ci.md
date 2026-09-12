# ADR-010: GitHub Actions CI

Status: Accepted (Phase 1 implementation available on the review branch)  
Recorded: 2026-09-12

## Authority

사용자 Master Prompt 및 현재 CI 기본 방향.

## Context

main을 배포 가능한 상태로 유지하려면 코드와 일치하는 자동 검증이 필요하다.

## Decision

GitHub Actions를 CI의 기본 도구로 채택한다. 현재 Skeleton이 없으므로 workflow는 만들지 않고 Phase 1에서 실제 lint/type/test/build/migration/config gate와 함께 생성한다.

## Alternatives

빈 프로젝트에서 실패하는 workflow, 존재하지 않는 테스트를 PASS로 표시하는 방식은 채택하지 않는다.

## Consequences

Private repo의 protected branch와 승인 기능은 실제 요금제로 확인한다. CI 성공은 LIVE 배포·거래 enable 승인을 대신하지 않는다.

[Decision index](README.md) · [Phase 0 Review](../phase0/PHASE_0_REVIEW.md)

## Phase 1 implementation — 2026-09-12

사용자 승인에 따라 [ci.yml](../../.github/workflows/ci.yml)에 Backend/Frontend 검증을 구현했다. read-only permissions, pinned action SHA, 실제 PostgreSQL integration, package/server smoke, dependency audit와 안전 설정 시험을 포함한다. CI는 배포하거나 매매를 활성화하지 않는다. 실제 결과는 [Acceptance](../phase1/ACCEPTANCE.md)를 따른다.

# ADR-001: GitHub as Source of Truth

Status: Accepted (policy only; implementation pending)  
Recorded: 2026-09-12

## Authority

현재 사용자 지시: tlsghwls44/Richman을 공식 저장소로 사용한다.

## Context

대화에 흩어진 문서와 변경 이력으로는 승인된 기준선을 추적하기 어렵다.

## Decision

Richman을 공식 Source of Truth로 삼는다. feature branch에서 의미 단위 commit을 만들고 PR review 후 main에 반영한다. 이번 작업은 PR 생성까지이며 직접 main 변경·merge·auto-merge를 하지 않는다.

## Alternatives

대화/로컬 파일만 유지하거나 main 직접 변경하는 방식은 승인 추적 정책과 맞지 않는다.

## Consequences

문서의 proposed branch 상태와 main에서 승인된 baseline을 구분해야 한다. GitHub 접근권한이 데이터/클라우드/금융 주문 권한을 의미하지 않는다.

[Decision index](README.md) · [Phase 0 Review](../phase0/PHASE_0_REVIEW.md)

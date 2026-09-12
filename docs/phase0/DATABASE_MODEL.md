# Database Model

기준일: 2026-09-12 · 상태: 논리 모델, migration/DDL 미작성

## 저장 경계

PostgreSQL은 운영 상태·관계·원장·버전 metadata에 사용한다. 대용량 가격과 factor history는 허가된 Parquet/object storage에 저장하고 DuckDB로 분석하는 구성을 권고한다. 예를 들어 2,500종목 × 10 factors × 252일은 연 630만 행이라는 용량 예시다. 실제 KRX 종목 수나 확정 보관량이 아니다.

| 그룹 | 논리 테이블 후보 |
|---|---|
| Market master | instruments, listings, symbol_aliases, market_sessions, instrument_status_history, corporate_actions |
| Data provenance | data_source_policies, datasets, dataset_files, ingestion_runs, validation_results |
| Research | strategy_versions, factor_definitions, research_runs, universe_decisions, ranking_runs |
| Portfolio | target_portfolios, target_positions, rebalance_runs |
| Risk | risk_policies, risk_decisions, reservations, kill_states |
| Orders | order_intents, orders, submission_attempts, order_events, executions |
| Accounting | position_ledger, cash_ledger, corporate_action_ledger, position_snapshots |
| Reconciliation | broker_snapshots, reconciliation_runs, reconciliation_mismatches |
| Operations | worker_leases, job_runs, deployments, approval_records, audit_events |

이는 전체 후보 모델이다. Phase 1에 모든 테이블을 생성하지 않는다.

## 관계와 무결성

```mermaid
erDiagram
  RESEARCH_RUN ||--o{ TARGET_PORTFOLIO : produces
  TARGET_PORTFOLIO ||--o{ ORDER_INTENT : explains
  ORDER_INTENT ||--o{ RISK_DECISION : evaluates
  ORDER_INTENT ||--o{ ORDER : plans
  ORDER ||--o{ SUBMISSION_ATTEMPT : records
  ORDER ||--o{ EXECUTION : receives
  EXECUTION ||--o{ POSITION_LEDGER : changes
  EXECUTION ||--o{ CASH_LEDGER : changes
```

승인은 정확한 payload/account state에 귀속된다. Order가 생겼다는 사실만으로 Risk 승인이나 전송을 의미하지 않는다.

필요 제약:

- 연구 결과는 run + instrument + factor_version 등의 유일성을 가진다.
- Intent는 환경/계정/전략/리밸런싱 slot 범위에서 unique다.
- Broker order/execution의 고유 키는 실제 계정·일자·기관 식별 범위를 포함한다.
- 체결 반영과 현금·Position ledger, reservation 해제를 한 DB 트랜잭션으로 처리한다.
- Append-only event/ledger와 재생 가능한 projection을 분리한다. Snapshot만을 진실의 유일한 원천으로 쓰지 않는다.
- Tenant/account/환경 필터를 쿼리 관례에만 맡기지 않고 권한·제약으로 보강한다.

## Migration 권고

공식 경로는 Alembic 하나로 통일하는 안을 Phase 1 승인 대상으로 둔다. Alembic 채택 시 Supabase Dashboard 수동 DDL과 별도의 Supabase CLI migration 체계를 병행하지 않는다. Provider가 관리하는 auth schema는 임의 소유하지 않는다. [Alembic 공식 tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html).

Expand → Migrate → Contract를 기본으로 하며 파괴적 변경은 Production 자동 실행 금지다. Large rewrite, NOT NULL, type change도 영향 분석 대상이다. 앱 N-1과 schema 호환성을 테스트하고 장애 시 자동 destructive downgrade를 하지 않는다.

API, Worker, migrator, backup role을 분리한다. Browser는 주문 테이블에 직접 쓰지 않는다. Free-tier DB 크기에 맞추려고 audit/order 증거를 무단 삭제하지 않는다.

## Backup / Recovery

DB backup과 Parquet/object backup은 별도로 검증한다. 보관 권한·암호화·접근 제어·복원 시험·버전 manifest를 포함한다. 과거 DB snapshot 복원은 Broker에서 이미 체결된 사실을 취소하지 않으므로 복원 직후 DISABLED로 시작하여 전체 주문·잔고 reconciliation이 필요하다.

[Cloud](CLOUD_ARCHITECTURE.md), [Security](SECURITY_MODEL.md), [OMS](OMS_DESIGN.md).

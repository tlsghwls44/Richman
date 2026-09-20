# Data Storage Strategy

상태: PROPOSED_POLICY. `STORAGE_STRATEGY=PASS`는 아래 설계 검토에 한정한다. P2-02 PostgreSQL metadata persistence는 구현·수용되었고, P2-03 temporary synthetic content-addressed capture implementation도 수용되었지만 durable raw storage provisioning, source ingestion 또는 restore 시험은 수행하지 않았다. `LICENSE_REVIEW=CONDITIONAL`이므로 실제 공급 데이터 보관 승인이 아니다.

## Layer boundaries

```mermaid
flowchart TD
  S["External source"] --> P["Rights and access gate"]
  P --> R["Immutable raw objects"]
  R --> N["Validated Parquet"]
  N --> D["Pinned research dataset"]
  D --> B["Future factor / backtest"]
  M["Metadata, lineage, rights catalog"] -.-> R
  M -.-> N
  M -.-> D
```

| Layer | 저장 후보 | 역할 / 금지 |
|---|---|---|
| Raw | 초기 암호화 로컬 storage, 필요 시 승인된 object storage | 원 JSON/XML/ZIP bytes와 응답 metadata; secret/auth header 저장 금지 |
| Normalized | Parquet | 타입/단위/ID 검증된 append-only batch; raw 참조 필수 |
| Research | manifest + Parquet snapshot 참조 | cutoff, universe, revision policy를 고정한 dataset |
| Metadata | 초기 versioned manifest; 향후 PostgreSQL | catalog, lineage, run, quality, rights, operational state |
| Cache | 제한된 로컬 파일 | 재생성 가능; source of truth 아님, 계약 만료 시 함께 차단/삭제 |

Parquet는 컬럼형 분석 파일 형식이라는 점에서 후보로 선정한다. 파일 형식이 데이터 권리를 부여하지 않는다. [Apache Parquet](https://parquet.apache.org/docs/overview/). Supabase PostgreSQL에 모든 일별 이력을 넣거나 새로운 table을 만드는 것은 이번 범위 밖이다.

## Proposed layout and partitioning

P2-03의 bounded physical layout은 content identity를 우선한다. 이 temporary synthetic capture 구현의 수용 상태는 `P2_03_TEMPORARY_SYNTHETIC_CAPTURE=PASS`이며, 전체 storage strategy는 여전히 `PROPOSED_POLICY`이다.

- Raw object: `objects/sha256/{sha256[0:2]}/{sha256}-{content_length}`.
- P2-03 current boundary: `TEMPORARY`, `UNENCRYPTED`, `SYNTHETIC_ONLY`, `NON-DURABLE`.
- Normalized: `normalized/{dataset}/{schema_version}/{batch_id}/year=YYYY/month=MM/venue=KRX/*.parquet`.
- Research: `research/{dataset_id}/{dataset_version}/manifest.json`과 pinned object 목록.

Source, resource, fetched date, capture ID, request identity, source revision 및 artifact format은 capture metadata이며 physical object identity나 경로 구성요소가 아니다. 같은 bytes는 source/date와 무관하게 하나의 physical object를 재사용하고, 반복 취득은 별도 capture event로 남긴다. P2-03의 `TemporaryLocalArtifactStore`는 pytest temporary directory의 synthetic fixture만을 위한 **TEMPORARY / UNENCRYPTED / SYNTHETIC-ONLY** 구현이다. licensed provider data 또는 durable local/production storage 승인이 아니다. `DURABLE_RAW_STORAGE=NOT_APPROVED`, `LICENSED_PROVIDER_RAW_STORAGE=NOT_APPROVED`, `ENCRYPTION_AT_REST_IMPLEMENTATION=DEFERRED`이다. 실제 공급 데이터 저장 전 encryption at rest, key management, backend identity, backup, retention/purge 및 processor/region 권리를 다시 승인해야 한다.

Daily cross-section은 월/venue 분할 후 security_id/date 정렬을 우선한다. symbol별 작은 파일을 무수히 만들지 않는다. partition 기준은 측정 후 조정하되 이전 manifest는 기존 object를 계속 가리킨다. 재무는 receipt 단위 raw, 정규화는 공개연도/분기 등 접근 패턴에 맞춰 후속 확정한다. 회사명/티커를 경로의 영구 identity로 쓰지 않는다.

## Logical keys and metadata

Daily row key 후보는 `(source, venue, session_scope, security_id, session_date, price_basis, source_revision)`이다. 공급자 revision이 제공되지 않으면 capture metadata의 `source_revision=None`을 보존한다. 문자열 `UNKNOWN`을 실제 공급자 revision처럼 저장하지 않으며, 별도 content hash를 남긴다. 자체 hash를 공급자가 발급한 revision이라고 부르지 않는다.

| 필드군 | 최소 항목 |
|---|---|
| Provenance | source, service/endpoint, request 범위(credential 제외), provider identifier, source URL |
| Time | fetched_at, as_of, effective_at/interval, published_at + precision, session_date, timezone |
| Version | schema_version, transform_version, source_revision, mapping/calendar/action version |
| Integrity | SHA-256 bytes hash, byte count, row count, parent hashes, validation status |
| Rights | license_id/version, reviewed_at, purpose, permitted storage/processor, valid_until, retention disposition |
| Quality | coverage bounds, missing reason, duplicate/conflict count, quarantine reason |

종목코드는 문자열로 선행0을 보존한다. 통화·수량·가격의 단위와 precision을 명시하고 금액 계산에는 정확한 decimal 정책을 쓴다. 빈 문자열, 0, 미제공, 정지, parser failure를 합치지 않는다. 문자열에서 숫자로 변환하는 실패는 silent coercion 대신 quarantine이다.

## Immutable raw policy and corrections

원 응답 bytes를 변경하지 않는다. 압축을 풀거나 정규화할 때 원 archive와 derived object hash를 연결한다. 동일 요청이 바뀐 응답을 주면 새 object와 관측시각을 추가한다. 최신 pointer는 검색 편의용이며 backtest manifest가 latest를 참조해서는 안 된다.

HTTP ETag, ZIP 파일명, receipt ID는 SHA-256 대체물이 아니다. source 제공 checksum이 있으면 자체 checksum과 함께 보존한다. 전송·복원 후 hash를 재검증한다. 객체 checksum은 내용 동일성을 보여줄 뿐 원천의 정확성이나 공시 당시 존재를 증명하지 않는다.

정규화 규칙이 달라지면 새 transform version으로 새 batch를 만든다. 잘못된 dataset은 사용중지 mark와 이유를 남기고 재작성 dataset을 별도 발행한다. historical 실험의 입력 참조를 몰래 교체하지 않는다.

## Retention is subordinate to license

기본 목표는 연구 재현에 필요한 raw와 manifest를 장기 유지하는 것이지만 **명시적 허용범위 안에서만** 가능하다. 무기한 보관을 일괄 기본값으로 두지 않는다.

KRX 계약 종료 후 이용 제한은 장기 replay와 충돌할 수 있으므로 G01의 서면 확인 전 영구 재사용 가능이라고 판정하지 않는다. [KRX 약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp). 계약상 보관과 이용이 다르면 권리를 구분해 관리한다.

- source별 review/expiry를 관리하고 만료/철회 시 신규 수집과 research 사용을 fail-closed한다.
- 법적/계약상 삭제가 요구되면 raw뿐 아니라 normalized, derived, cache, replica, backup의 범위를 확인한다. immutable 설계가 삭제 의무를 무시할 근거가 아니다.
- 남길 수 있는 manifest/hash/감사기록 범위도 확인한다. tombstone에는 삭제 사유를 남기되 불허 원데이터를 보존하지 않는다.
- 삭제/계약 만료 때문에 재현 불가능해진 run은 `NOT_REPLAYABLE_RIGHTS`로 표시한다. reproducible이라고 계속 홍보하지 않는다.
- cloud processor/리전/외부 제공이 불허면 로컬 사용만 허용하거나 해당 공급자를 배제한다. LLM에 raw를 보내지 않는다.

## Reproducibility: 2026 run replayed in 2027

답은 조건부다. (1) 사용권 유지, (2) 당시 모든 원본/정규화 object 존재, (3) manifest hash 일치, (4) transform/parser와 dependency 환경 고정, (5) calendar/identity/action/PIT version 고정이 필요하다.

Pinned normalized bytes를 다시 읽는 byte-exact input replay와 raw를 재처리하는 semantic replay를 구분한다. 후자는 정렬·timezone·decimal·null·serializer 규칙과 실행환경까지 고정해야 하며 압축 bytes까지 같다는 보장은 별도다. 외부 API에서 다시 다운로드해서 같을 것이라는 방식은 replay가 아니다.

## Backup, cost and security design

초기는 로컬 검증을 우선하되 허용된 암호화 backup 없이는 durability 완료로 판정하지 않는다. 향후 object storage 선택은 데이터 크기, raw 정정 증가량, API quota, GET/PUT, egress, backup 복제 비용으로 산정한다. 무료 tier가 계속 유지되거나 비용이 0이라고 가정하지 않는다.

접근은 최소권한, 개인 연구 계정과 서비스 계정 분리, secret은 별도 설정으로 한다. 원 데이터/credential은 Git에 저장하지 않는다. object keys/log에도 DSN·계정번호·API key가 없어야 한다. 실제 cloud 생성이나 production 접근은 하지 않는다.

후속 시험: checksum round-trip, immutable overwrite 거부, partial batch 재시도, manifest 원자적 publish, 권리 만료 차단, backup restore와 누락 탐지. RPO/RTO는 사용 목적과 비용 승인 후 확정하며 아직 충족했다고 보고하지 않는다.

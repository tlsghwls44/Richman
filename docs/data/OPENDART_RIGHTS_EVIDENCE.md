# OpenDART Rights Evidence

재판정일: 2026-09-15  
기준선: `main@7007cf34e0daade1d765f325a0d38e3b06f4d8dc`  
범위: 개인용 private Quant Research / 반복 Backtest를 위한 OpenDART 데이터 이용권. 법률 자문이 아니라 Phase 2 이전 기술·운영 Gate 판정이다.

## Verdict

```text
OPENDART_LOCAL_STORAGE_RIGHT=PASS
OPENDART_PRIVATE_CLOUD_RIGHT=PASS
OPENDART_LONG_TERM_RETENTION_RIGHT=PASS
OPENDART_BACKUP_RIGHT=PASS
OPENDART_NORMALIZATION_RIGHT=PASS
OPENDART_DERIVED_DATA_RIGHT=PASS
OPENDART_INTERNAL_BACKTEST_RIGHT=PASS
OPENDART_REDISTRIBUTION_RIGHT=CONDITIONAL_PASS
OPENDART_POST_TERMINATION_RIGHT=CONDITIONAL_PASS

OPENDART_ACTIVE_TERM_RIGHTS_GATE=PASS
OPENDART_RIGHTS_GATE=CONDITIONAL_PASS
```

Active membership 및 적법한 API 이용기간에는 Richman이 요구하는 개인 전용 저장·가공·반복 Backtest 권리가 확인됐다. 다만 raw 재배포는 금지되고, 종료 후 raw/backup은 삭제·이용중단 대상이며 normalized/Parquet의 계속 이용도 조건부다. 따라서 전체 Rights Gate를 `PASS`로 과대 승격하지 않는다.

## Evidence register

| Evidence ID | Evidence type | Provider | Scope | Repository handling |
|---|---|---|---|---|
| OD-WR-2026-09-15-01 | OFFICIAL_WRITTEN_RESPONSE | OpenDART/FSS | Active-term private storage, retention, backup, transformation, derived use, internal backtest, redistribution boundary and post-termination handling | 사용자가 받은 공식 회신의 sanitized 의미만 기록. 이름, 이메일, 계정, API key 및 회신 원문은 저장하지 않음 |

사용자가 별도로 확인한 “OpenDART는 개인 연구용 사용 가능”은 목적 범위의 보조 evidence다. 그 문장만으로 cloud, retention, backup 또는 종료 후 권리를 추론하지 않았으며, 위 판정은 OD-WR-2026-09-15-01의 항목별 공식 회신을 근거로 한다.

## Rights matrix

| Use | Verdict | Evidence | Conditions and boundary |
|---|---|---|---|
| API response / raw document local storage | PASS | OFFICIAL_WRITTEN_RESPONSE | 적법한 API 이용, 본인 전용 private environment |
| Private cloud DB/object storage | PASS | OFFICIAL_WRITTEN_RESPONSE | 본인만 접근 가능해야 함. Public bucket, public DB 및 제3자 접근 금지 |
| Raw XML/XBRL long-term retention | PASS | OFFICIAL_WRITTEN_RESPONSE | Active membership / active API use 기간의 개인 연구 목적 |
| Backup / duplicate / disaster-recovery copy | PASS | OFFICIAL_WRITTEN_RESPONSE | 본인 전용 private environment, active-term only |
| XML/XBRL parsing, normalization, Parquet conversion | PASS | OFFICIAL_WRITTEN_RESPONSE | 적법하게 취득한 데이터의 개인 연구용 변환 |
| Point-in-Time normalized financial dataset 생성·보관 | PASS | OFFICIAL_WRITTEN_RESPONSE | Active-term only. 종료 후 raw와 유사한 재현성이 높은 단순 변환 데이터는 별도 허용 없이는 이용중단 |
| Financial ratios / factor 등 derived dataset 생성·보관 | PASS | OFFICIAL_WRITTEN_RESPONSE | 개인 내부 연구. 원천을 사실상 복원시키는 대규모 가공 raw table은 derived result로 간주하지 않음 |
| 반복적인 internal research/backtest | PASS | OFFICIAL_WRITTEN_RESPONSE | Active-term, 개인 비상업 연구, API 이용조건 준수 |
| Raw OpenDART files/data 제3자 재배포 | FAIL | OFFICIAL_WRITTEN_RESPONSE | 판매 여부와 무관하게 제공·공유하지 않음 |
| 직접 도출한 연구 결과 공개 | PASS | OFFICIAL_WRITTEN_RESPONSE | Statistics, charts, financial ratios, factor scores, backtest results, analytical reports. 원천 dataset을 사실상 복원할 수 없어야 함 |
| Redistribution overall | CONDITIONAL_PASS | OFFICIAL_WRITTEN_RESPONSE | Non-reversible research output만 허용; raw 및 reconstructable table은 금지 |
| Post-termination use overall | CONDITIONAL_PASS | OFFICIAL_WRITTEN_RESPONSE | 데이터 유형별 lifecycle 정책을 적용하며 포괄적 계속 이용권이 아님 |

## Rights lifecycle policy

### ACTIVE

```text
raw API response / XML / XBRL = retain allowed
private local or private cloud storage = allowed
backup / duplicate copy = allowed
normalized / Parquet dataset = allowed
derived financial dataset / factors = allowed
personal internal research / backtest = allowed
```

필수 조건:

1. Active membership 및 적법한 API 이용 범위에서 취득한다.
2. 저장소는 본인만 접근할 수 있어야 한다.
3. Public bucket, public DB, raw-data sharing 및 제3자 접근을 금지한다.
4. Dataset lineage에 source, receipt, fetched_at, license state와 active-term evidence ID를 연결한다.

### POST_TERMINATION

| Data class | Policy |
|---|---|
| Raw API response / XML / XBRL | 이용 중단 및 purge |
| Raw backup / duplicate / disaster-recovery copy | 이용 중단 및 purge |
| Normalized / Parquet | raw를 사실상 재현하는 단순 변환은 별도 허용 없이는 이용 중단 및 purge 대상으로 관리 |
| Derived non-reversible factor / research result | 계속 보관하고 개인 연구에 재사용 가능 |
| Public research output | 원천 dataset을 사실상 복원할 수 없는 범위에서만 허용 |

종료 event에는 회원 탈퇴, API 인증키 사용 종료 및 서비스 이용 종료를 포함한다. 종료 감지 시 ingest를 중단하고 lineage 기반으로 raw, backup 및 raw-reconstructable normalized dataset을 식별해 격리·purge한다. Derived 결과라도 원천 레코드를 사실상 복원할 수 있으면 보존 허용 대상으로 자동 분류하지 않는다.

이 정책은 OpenDART/FSS 회신에만 적용한다. KRX의 계약 연속성·종료 정책과 혼합하거나 상호 전용하지 않는다.

## Publication boundary

허용 후보:

- 집계 statistics
- charts
- 직접 계산한 financial ratios
- non-reversible factor scores
- backtest performance results
- analytical reports

금지 또는 별도 확인 대상:

- OpenDART raw response, XML/XBRL 또는 원문 파일
- 원천을 사실상 복원할 수 있는 행 단위 대규모 표
- Raw-equivalent normalized/Parquet dataset
- 인증키 또는 접근 credential

## Gate consequence

```text
OPENDART_ACTIVE_TERM_RIGHTS_GATE=PASS
OPENDART_RIGHTS_GATE=CONDITIONAL_PASS

MULTI_CORRECTION_CHAIN=CONDITIONAL_PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
OPENDART_COMPLEX_CHAIN_GATE=NO_GO
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO

RAW_TEMP_PURGE=NOT_EVIDENCED
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

Rights `NO_GO`는 해제됐지만 Complex Chain과 그 밖의 Market Data Gate 미결은 그대로다. 이번 변경은 데이터 수집·저장 또는 Phase 2 구현 승인이 아니다.

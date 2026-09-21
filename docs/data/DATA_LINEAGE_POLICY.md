# Data Lineage and Research Reproducibility Policy

상태: PROPOSED_POLICY. Bounded foundation은 현재 metadata lineage persistence, raw artifact/capture lineage, append-only validation findings 및 logical quarantine evidence를 구현·수용했다. Normalized batches, research dataset publication, factor/backtest lineage 및 operational replay는 future work로 남는다. [Storage](DATA_STORAGE_STRATEGY.md), [PIT](POINT_IN_TIME_POLICY.md), [Survivorship](SURVIVORSHIP_POLICY.md), [Corporate actions](CORPORATE_ACTION_POLICY.md)를 결합한다.

## Required lineage graph

```mermaid
flowchart TD
  F["Factor result / backtest run"] --> D["Research dataset manifest"]
  D --> N["Normalized batch and transform"]
  N --> R["Raw object hashes"]
  R --> S["Original source and rights record"]
  D --> V["Universe, calendar, actions, PIT versions"]
```

단순 source 이름만 기록하는 것은 lineage가 아니다. 각 결과에서 실제 사용한 object와 cutoff·변환·식별자 mapping까지 따라갈 수 있어야 한다.

| Artifact | 필수 연결 |
|---|---|
| Raw acquisition manifest | 허용된 source endpoint/receipt/request 범위, fetched_at, source revision, bytes hash, license record |
| Normalized batch | parent raw hashes, parser/transform Git SHA, schema version, row count, unit/ID mapping, quality verdict |
| Research dataset | 정확한 normalized object 목록·hash, as_of, public-reconstruction/operational 모드, Universe/calendar/actions/PIT policy version |
| Factor result (향후) | dataset_id/version, security_id, cutoff, factor_name/version, input columns, missing/normalization policy |
| Backtest run (향후) | dataset/universe/factor/strategy/config version, source snapshot manifest, application Git SHA, cost/fill/calendar policy |

하나의 dataset이 여러 source를 쓰면 각 parent의 권리 조건이 전파된다. 가장 느슨한 source 약관을 전체에 적용하지 않는다. 위험이 있는 license ancestor는 모든 downstream dataset의 이용 가능성에 영향을 준다.

## Manifest publication

1. 수집 결과는 staging 상태로 두고 page/row/coverage/integrity와 사용권을 확인한다.
2. 정상/결측/격리 object 목록과 이유를 기록한다. 부분 수집 결과를 전체 기간 snapshot으로 표시하지 않는다.
3. 모든 참조 object가 존재하고 hash가 맞을 때 immutable manifest를 publish한다.
4. 최신 catalog pointer 갱신과 역사 manifest 고정은 분리한다. 재실행은 동일 입력이면 중복 없이 같은 논리 결과를 내야 한다.
5. 정정·parser 수정·identity 수정은 새 version이다. 이전 결과와 차이, 영향받은 run을 찾을 수 있어야 한다.

위는 향후 동작 계약이지 이번에 실행한 ingestion 순서가 아니다.

## Time and provenance proof

원문에 있는 과거 날짜와 오늘 수신한 시각을 동시에 기록한다. 재무 최초본/정정본의 공개 증거, membership 효력 사건, 세션 공지, action terms가 각각 별도 parent가 될 수 있다. 훗날 얻은 더 나은 데이터로 재연구하면 새 run을 만들고 당시 운영 결과를 교체하지 않는다.

hash는 내용 불변성 검사다. 공급자의 공시 시각, 사실 정확성, 법적 보관권을 보증하는 서명이 아니다. 필요한 경우 source revision/기관 receipt/발표 원문을 함께 대조해야 한다.

## Gate evidence manifest

차기 read-only 표본 감사는 case_id, 대상 source/dataset, 요구사항 G01–G08, 조회 범위, 실제 count, 누락/상충, receipt/hash, 확인자·검토일, verdict를 남긴다. 원문을 Git에 첨부할 권한이 없으면 허용된 보관 위치와 비민감 참조만 남긴다. credential/DSN는 기록하지 않는다.

현재 감사의 evidence 수준은 공식 문서·공개 UI 확인이다. 샘플 case 결과나 완전성 통계를 만들어 기입하지 않는다. `NOT_TESTED`를 0 mismatch 또는 PASS로 바꾸지 않는다.

## Future acceptance — not executed

- 임의 factor/run에서 source raw까지 모든 parent 해시를 역추적할 수 있음.
- parent 누락/오염/권리 만료 시 dataset open 또는 연구 실행 차단.
- 같은 pinned dataset으로 다른 해에 같은 입력 rows를 재현; 최신 API 수정은 영향 없음.
- 정정 반영 version은 이전 run을 유지하면서 affected dataset/run 목록을 식별.
- 공개시각보다 빠른 cutoff, 미래 분류/사건/비교열 혼입을 검출.
- backup restore 후 manifest와 object의 전수 checksum 일치.

시험 통과 전 storage 설계 PASS를 운영 재현성 PASS로 확장하지 않는다. 전체 결정은 [Market Data Gate](DATA_SOURCE_DEEP_AUDIT.md#gate-verdict)를 따른다.

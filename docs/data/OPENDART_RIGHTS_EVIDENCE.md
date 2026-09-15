# OpenDART Rights Evidence

검토일: 2026-09-15  
기준선: `main@ef6a5f11392ced1423cf60b2f89a8c7a2903ed7d`  
범위: 개인용 private Quant Research / 반복 Backtest를 위한 OpenDART 데이터 이용권. 법률 자문이 아니라 Phase 2 이전 기술·운영 Gate 판정이다.

## Verdict

```text
OPENDART_LOCAL_STORAGE_RIGHT=PASS
OPENDART_PRIVATE_CLOUD_RIGHT=UNKNOWN
OPENDART_LONG_TERM_RETENTION_RIGHT=UNKNOWN
OPENDART_BACKUP_RIGHT=UNKNOWN
OPENDART_NORMALIZATION_RIGHT=CONDITIONAL_PASS
OPENDART_DERIVED_DATA_RIGHT=CONDITIONAL_PASS
OPENDART_INTERNAL_BACKTEST_RIGHT=CONDITIONAL_PASS
OPENDART_REDISTRIBUTION_RIGHT=UNKNOWN
OPENDART_POST_TERMINATION_RIGHT=UNKNOWN
OPENDART_RIGHTS_GATE=NO_GO
```

`OPENDART_LOCAL_STORAGE_RIGHT=PASS`는 공식 OpenDART가 공시원문 XML 및 XBRL ZIP의 다운로드와 정보 추출·이용을 안내한다는 좁은 범위다. 장기 보관, backup, private cloud 또는 서비스 종료 후 이용을 포함하지 않는다. 지속적 PIT corpus의 핵심 권리가 명시되지 않았으므로 전체 Rights Gate는 `NO_GO`다.

## Evidence standard

| Evidence type | Meaning |
|---|---|
| EXPLICIT_TERMS | 현행 공식 이용약관의 명시 조항 |
| OFFICIAL_SERVICE_GUIDE | OpenDART 공식 소개·이용안내 |
| OFFICIAL_API_DOC | 공식 API 개발가이드 |
| WRITTEN_CONFIRMATION_REQUIRED | 공개 근거만으로 Richman의 구체적 이용 형태를 확정할 수 없음 |
| UNKNOWN | 명시 근거를 찾지 못함 |

금지 조항의 부재는 명시적 허용으로 바꾸지 않는다. KRX의 별도 회신이나 약관을 OpenDART에 전용하지 않는다.

## Rights matrix

| Use | Verdict | Evidence | Finding and operating boundary |
|---|---|---|---|
| API response local storage | PASS | OFFICIAL_SERVICE_GUIDE, OFFICIAL_API_DOC | 원문 XML/XBRL ZIP의 로컬 수령과 추출·이용은 공식 기능이다. 영구 보관은 별도다. |
| Private cloud storage | UNKNOWN | WRITTEN_CONFIRMATION_REQUIRED | 개인 전용 cloud/object storage, 외부 processor 및 region 범위가 명시되지 않았다. |
| Raw XML/XBRL long-term retention | UNKNOWN | WRITTEN_CONFIRMATION_REQUIRED | 다운로드 가능성과 장기 corpus 보존권은 동일하지 않다. |
| Backup / disaster-recovery copy | UNKNOWN | WRITTEN_CONFIRMATION_REQUIRED | 복수 copy와 복구본 보유 범위가 명시되지 않았다. |
| CSV/XML/XBRL → Parquet, schema normalization | CONDITIONAL_PASS | OFFICIAL_SERVICE_GUIDE | 정보 추출·활용은 긍정적으로 안내되지만, 장기 저장되는 정규화 corpus 권리는 storage 확인에 종속된다. |
| Normalized financial dataset storage | UNKNOWN | WRITTEN_CONFIRMATION_REQUIRED | 변환 가능성만으로 장기 DB 보존을 승인하지 않는다. |
| Derived factor creation and storage | CONDITIONAL_PASS | OFFICIAL_SERVICE_GUIDE | 내부 계산은 추출·활용 범위와 양립하지만, 원천 의존 파생물의 장기 보존·배포 범위는 확인이 필요하다. |
| Repeated internal research/backtest | CONDITIONAL_PASS | EXPLICIT_TERMS, OFFICIAL_SERVICE_GUIDE | 개인 이용 신청과 정보 활용 구조는 확인된다. 반복·장기 실행은 retention 및 quota 조건에 종속된다. |
| Personal internal use | PASS | EXPLICIT_TERMS | 약관은 개인 이용 신청 주체를 명시한다. 인증키 공유는 금지한다. |
| Third-party redistribution | UNKNOWN | WRITTEN_CONFIRMATION_REQUIRED | 공시 제출자·첨부물의 권리까지 포괄하는 재배포 허용 근거가 없다. 확인 전 운영상 금지한다. |
| Use after membership withdrawal/service termination | UNKNOWN | WRITTEN_CONFIRMATION_REQUIRED | 약관의 탈퇴·서비스 종료 조항에서 기존 raw/normalized/derived 데이터의 존속 이용권을 찾지 못했다. |

## Official-source findings

- [OpenDART 소개](https://opendart.fss.or.kr/intro/main.do)는 누구나 이용할 수 있고, DART 공시원문을 XML로 내려받아 원하는 정보를 자유롭게 추출·활용할 수 있다고 안내한다.
- [OpenDART 이용약관](https://opendart.fss.or.kr/intro/terms.do)은 개인·법인의 이용 신청, 무료 제공 원칙, 이용량 제한, 인증키 공유 금지, 탈퇴·해지 및 서비스 중단을 정한다.
- 같은 약관의 저작권 조항은 OpenDART API 서비스와 프로그램의 권리 및 관련 법령 적용을 정하지만, 모든 공시원문·첨부물의 private cloud 보관, 장기 backup, 재배포 또는 종료 후 이용을 포괄적으로 허용하지 않는다.
- [공시서류 원본파일 API](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019003)와 [재무제표 원본 XBRL API](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019019)는 receipt별 ZIP 수령 방법의 근거다. 파일 제공 형식은 보존기간·배포권의 근거가 아니다.

## Required operating controls

권리 확인 전에는 다음을 적용한다.

1. 원문/XBRL은 승인된 bounded audit의 임시 디렉터리에만 두고 Git에 저장하지 않는다.
2. Persistent raw lake, private cloud backup, normalized long-term corpus 구축을 시작하지 않는다.
3. 원문·정규화 데이터·원천 의존 파생 dataset을 제3자에게 제공하거나 공개하지 않는다.
4. API key는 개인 secret store 또는 process/session environment로만 주입하고 공유·로그·문서화를 금지한다.
5. written confirmation에는 적용 약관 버전, 답변일, 이용자 유형과 허용 범위를 lineage metadata로 남긴다.

## Written confirmation request — Korean draft

> 안녕하세요. OpenDART를 개인 명의의 비상업적 퀀트 연구 및 개인 투자 연구에 이용하려고 합니다. API로 받은 응답과 공시원문 XML/XBRL을 본인만 접근하는 로컬 PC 및 private cloud/object storage에 저장하고, 장애복구용 backup을 유지하며, Parquet 변환·schema normalization·재무 데이터셋 및 factor 같은 파생 데이터를 만들어 장기간 반복 Backtest에 내부적으로 이용해도 되는지 확인 부탁드립니다. 각 이용 형태의 허용 여부와 보존기간·복제 수 제한이 있다면 알려주시기 바랍니다. 또한 원천/정규화/파생 데이터의 제3자 제공·공개·판매 가능 범위와, 회원 탈퇴·API 이용 종료·서비스 종료 뒤 기존 raw/normalized/derived 데이터의 보관 및 내부 Backtest 재사용 가능 여부도 명확히 확인 부탁드립니다. 인증키와 원문 데이터는 제3자에게 공유하지 않습니다.

## Gate consequence

`OPENDART_RIGHTS_GATE=NO_GO`는 API 호출 기능이나 이미 완료한 bounded sample을 부정하지 않는다. Phase 2의 durable Financial PIT dataset 설계에 필요한 storage/retention/backup/post-termination 권리가 아직 확인되지 않았다는 뜻이다.

```text
RAW_TEMP_PURGE=NOT_EVIDENCED
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

세션 종료로 credential이 활성 상태가 아니라는 점과 raw artifact purge 증거는 별개다. 증거 없이 `RAW_TEMP_PURGE=PASS`로 변경하지 않는다.

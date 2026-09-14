# KRX Access Checklist

재검토일 2026-09-14. 기준 main `c598a3aec13bff87a85e938ad2ca722e0b8bf314`. 공식 Source ID와 sanitized 사용자 증거는 [Rights Gate](MARKET_DATA_RIGHTS_GATE.md#evidence-register)를 따른다.

## Current boundary

```text
KRX_ACCOUNT_READY=PASS
KRX_API_APPLICATION_READY=PASS
KRX_API_ACCESS_APPROVED=PASS
KRX_ACTIVE_TERM_RIGHTS_GATE=PASS
```

사용자가 KRX 계정 접근, Open API 인증키 신청 승인과 발급, 대상 API 접근 승인을 완료했다. 공식 KRX 회신/계정 조건으로 active-term 저장·가공·백업·반복 Backtest와 종료 조건도 확인했다. Work는 로그인·본인인증·신청·회신을 대신 수행하지 않았고 Credential 값을 열람·수집·저장하지 않았다.

## Completed user actions

| Step | Status | Sanitized evidence retained |
|---|---|---|
| KRX 계정 접근 | COMPLETE | 접근 완료 여부만 U01에 기록 |
| Open API 인증키 신청·승인 | COMPLETE | 승인 상태만 U01에 기록 |
| 인증키 발급 | COMPLETE | 발급 여부만 U01에 기록; 키 값 없음 |
| 대상 API 접근 승인 | COMPLETE | 접근 승인 상태만 U01에 기록 |
| 이용 범위 공식 확인 | COMPLETE | 허용·금지·종료 조건을 U02로 요약; 개인식별정보·이메일 주소 없음 |

대상은 [유가증권 종목기본정보 K05](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=PiwgMdTwmsenXhmqqxuj), [코스닥 종목기본정보 K06](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=CifLHplnUFMgpHIMMPXs), [유가증권 일별매매정보 K07](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC), [코스닥 일별매매정보 K08](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=hZjGpkllgCBCWqeTsYFj)다.

## Confirmed scope

| Category | Active contract | Contract termination |
|---|---|---|
| 목적 | 개인 비상업 연구·개인 투자 허용 | 기존 데이터 이용 불가 |
| 자동화 | 승인 API와 공식 한도 내 자동·반복 수집 허용 | ingest 즉시 중단 |
| 저장 | 본인 전용 Local PC·개인 Cloud 허용 | 원천 데이터 삭제 원칙 |
| 보존·백업 | 연속 갱신 중 장기 보존·장애복구 backup 허용 | backup purge, 복원·이용 금지 |
| 가공 | Parquet, normalization, factor 등 derived dataset 생성·보관 허용 | 권리에 종속된 가공·파생 dataset 삭제 |
| Backtest | 장기 연구·반복 실행 허용 | 기존 데이터로 재실행 불가 |
| 배포 | 원본·파생 dataset 제3자 배포·판매·공유 금지 | 동일 |

위 범위는 active contract와 본인 단독 접근 조건에 한정된다. 공식 호출한도, 출처표시, 서비스별 조건을 계속 준수한다. 실제 자동 실주문 권한, 데이터 품질, historical completeness를 의미하지 않는다.

## USER_ACTION_REQUIRED before first data access

신규 계정·키 신청이나 추가 회신은 현재 Gate의 필수 사용자 조치가 아니다. 다만 Sample Audit 또는 Phase 2 데이터 접근을 별도로 승인하기 전에 사용자는 다음 비민감 운영값만 확인해야 한다.

1. 현재 계약/API 승인 상태가 계속 `ACTIVE`인지 확인한다.
2. 실제 expiry date를 로컬의 승인된 license registry/운영 설정에 기록한다. 날짜 자체는 공개 문서에 넣지 않아도 된다.
3. renewal owner와 만료 전 확인 시점을 정한다.
4. 만료·해지 시 ingest/read 차단 및 원천·종속 파생·backup purge 절차가 준비됐는지 확인한다.

Work에 다시 알려줄 값은 `LICENSE_STATUS=ACTIVE`, `EXPIRY_RECORDED=YES`, `RENEWAL_OWNER_ASSIGNED=YES`처럼 상태만 전달한다. API key·secret·password·token·계정 식별정보·인증 header·DSN·전체 계정 화면은 채팅, PR, 로그, Repository에 넣지 않는다.

## Renewal and incident checklist

- 만료 전 공식 절차로 연장을 신청하고 승인 상태와 다음 expiry를 갱신한다.
- 갱신 공백, 거절, 해지, 권리 조건 변경 또는 상태 UNKNOWN이면 수집과 dataset read를 fail closed한다.
- 계약 상태·evidence ID·expiry를 dataset lineage 및 snapshot manifest에 연결한다.
- 종료 시 raw, normalized, adjusted, factor/derived, Backtest dataset과 backup의 purge 대상 목록을 생성하고 결과를 감사 기록으로 남긴다.
- 원천/파생 dataset은 제3자와 공유하지 않으며 공개·협업 저장소에 넣지 않는다.

정책 상세는 [KRX_LICENSE_CONTINUITY_POLICY](MARKET_DATA_RIGHTS_GATE.md#krx_license_continuity_policy)에 있다. 이 문서는 Credential 운영절차나 Phase 2 구현을 생성하지 않는다.

## Secondary sources: no application now

| Source | Priority | Status |
|---|---|---|
| OpenDART | APPLY_LATER | KRX coverage 확인 후 재무 원문 권리·신청 Gate 수행 |
| ECOS | APPLY_LATER | 작성기관·보존 조건 확인 후 신청 |
| KIS | APPLY_LATER | Broker Gate에서 별도 확인; 이번 권리 판정과 분리 |

Sample Audit은 여전히 사용자 별도 승인 전 `NOT_EXECUTED`다. Phase 2 구현과 이 PR의 merge도 별도 사용자 승인 대상이다.

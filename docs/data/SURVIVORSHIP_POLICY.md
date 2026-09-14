# Historical Universe and Survivorship Policy

상태: PROPOSED_POLICY. `HISTORICAL_UNIVERSE=CONDITIONAL`, `SURVIVORSHIP_CONTROL=CONDITIONAL`. [공식 source 근거](DATA_SOURCE_DEEP_AUDIT.md#krx-history-fields-and-automation), [authenticated sample](KRX_SAMPLE_AUDIT_RESULT.md), 실제 전수 검증을 구분한다.

## Identity and interval model

논리 설계이며 DB schema를 만들지 않는다.

| Entity | Identity | 이력 |
|---|---|---|
| Issuer | 내부 issuer_id + 기관 corp mapping | 법인명·합병·분할 |
| Security | 내부 security_id + 표준코드 증거 | 보통주/우선주·권리 변동, 동일 법인 여러 증권 |
| Listing | security_id + venue + listing episode | 상장/폐지/시장 이전 |
| Identifier alias | 기관·코드·security_id | `[valid_from, valid_to)`와 관측/publication 시각 |
| Status | listing + 상태 유형 | 정지/재개, 관리 지정/해제, 기타 위험 상태 |

티커를 영구 primary key로 사용하지 않는다. 회사명 변경이 새 증권이라는 뜻도, 동일 코드가 같은 증권이라는 뜻도 아니다. 이름 유사도만으로 자동 연결하지 않는다. 재상장·신설합병·우선주 전환의 연속성은 사건 증거로 판단한다. KOSPI→KOSDAQ 등 이전은 시장별 listing episode를 종료/개시하고 double membership를 검사한다.

두 시간축을 보존한다: 사건이 실제 효력을 갖는 valid time, 시스템/공중이 그 상태를 알게 된 knowledge time. 미래 폐지일은 이미 확정·공지되기 전 전략의 제외 신호로 사용할 수 없다.

## The 2018-01-01 question

질문에 대한 현재 답: **공식 공급기간상 가능성이 있지만, 전체 종목의 재현을 입증하지 못했다.**

1. 2018-01-01 00:00 Asia/Seoul을 membership cutoff로 명시한다. 가격 snapshot 시점은 별도다.
2. cutoff 이전 유효 master를 확보하고 cutoff까지 효력 발생한 상장·폐지·이전·코드 사건을 반영한다.
3. 비거래일의 가격 행이 없다는 이유로 Universe를 비우지 않는다. 직전 실제 세션은 검증된 KRX calendar로 찾는다.
4. Daily 거래 행의 존재만으로 membership를 정하지 않는다. 장기정지와 무거래도 상장 상태일 수 있다.
5. 현재 목록과의 교집합을 취하지 않는다. 이후 사라진 증권도 당시 구간에 포함한다.
6. 공식 당시 전체 membership/count와 독립 사건명부를 대조한다. 차이는 보통/우선주, 펀드/ETF/ETN, 이전, 정지, 식별자 오류 등으로 모두 설명해야 한다.

KOSPI/KOSDAQ 주식의 historical listed set을 먼저 보존하고, 투자 eligibility는 별도 rule version으로 평가한다. SPAC/REIT/우선주 등을 제외할지는 향후 전략 정책이며 현재 데이터 감사에서 몰래 삭제하지 않는다. KOSPI/KOSDAQ 외 시장은 명시적으로 범위 밖 처리하되 이전 이벤트는 연결한다.

## Status and missing data

- membership 포함과 매수 가능을 분리한다. 거래정지 종목은 historical universe에서 삭제하지 않고 해당 세션 fill 금지다.
- 관리·투자경고·상태의 최초 지정과 해제, 효력일·공지일·적용 대상/시장 모두 보존한다.
- 상태가 불명인 기간은 UNKNOWN. 정상거래로 가정하지 않으며 eligibility는 fail-closed다.
- 누락 OHLCV를 전일 close로 채워 가짜 거래 가능 bar를 만들지 않는다. 평가용 carried price가 필요하면 stale age와 별도 필드를 가진다.
- current market와 historical venue를 혼합하지 않는다. KRX와 NXT/통합가격의 신규 출현이 과거 venue coverage를 만들어내지 않는다.

공개 [KIND 상장폐지현황](https://kind.krx.co.kr/investwarn/delcompany.do?method=searchDelCompanyMain)과 [거래정지](https://kind.krx.co.kr/investwarn/tradinghaltissue.do?method=searchTradingHaltIssueMain)는 교차 증거 후보다. 화면의 기간 선택·Excel 제공은 완전 역사 feed 또는 자동화 이용권 보증이 아니다.

## Delisting and terminal value

delisting_date와 last_trade_date, 사유, 마지막 정상/정리매매 가격, 최종 현금·주식 권리를 구분한다. 상장폐지는 항상 가치 0도, 마지막 close에 전량 매도 가능도 아니다.

- 확인된 현금 인수/청산대금은 지급 조건과 실제 시점으로 처리한다. 미래 금액을 과거 신호에 사용하지 않는다.
- 주식 교환은 successor security와 교환비율·단주 현금·거래중지 구간으로 연결한다.
- 최종 회수액 불명은 `TERMINAL_VALUE_UNKNOWN`. 해당 포지션을 삭제하지 않는다.
- 불명 최종가치의 시나리오(예: 전액 손실 가정)는 명시적 보수 민감도 분석이지 관측 수익률이 아니다. 불명 비중/영향을 공개하고 확정 성과 승인을 보류한다.
- 정리매매 실제 가격을 확보해도 거래량·주문제약을 무시한 강제 체결은 허용하지 않는다.
- 회사행위·배당 현금흐름과 terminal payout을 중복 반영하지 않는다.

## SECTOR_HISTORY policy

분류 제공자·taxonomy version·industry code·effective interval·publication evidence를 저장한다. 시장 소속부를 업종으로 오인하지 않는다. 이전 분류가 없으면 UNKNOWN 또는 sector 연구 비활성화다. 현재 업종을 2018년에 소급하거나 사후 확인된 분할회사 업종을 분할 전 사용하지 않는다. UNKNOWN 비중을 기간별 보고하며 알려진 분류만 남기는 표본선택 편향도 측정한다.

## Authenticated sample evidence — 2026-09-14

Five sampled KOSPI/KOSDAQ snapshots varied by date, and the corrected join `Master.ISU_SRT_CD = Daily.ISU_CD` produced exact master/daily row parity. All 287 securities present on 2018-01-02 but absent on 2026-09-11 were present in the 2018 daily datasets. SBS미디어홀딩스(101060) and 광림(014200) were independently confirmed through official KRX/KIND records as securities that later delisted.

This resolves the narrow question of whether future-delisted securities can appear in a historical sample. It does not measure recall across all delistings or sessions, reconstruct identifier/venue changes, or resolve terminal value. Therefore `KRX_DELISTED_COVERAGE=CONDITIONAL` and `SURVIVORSHIP_CONTROL=CONDITIONAL`.

Zero-volume rows with zero O/H/L and positive close/capitalization are retained as `NO_TRADE_OR_SUSPENSION_CANDIDATE`. They are not deleted as invalid and are not labeled as formal suspensions without an effective-dated status event.

## Future evidence and acceptance — not executed

필수 표본 유형: 이후 폐지된 당시 상장증권, 장기정지, 시장이전, 이름만 변경, 코드변경, 재상장, 합병소멸, 분할, 우선주. 실제 사건명을 검증 없이 fixture로 단정하지 않는다.

2018 기준일과 이후 연도 경계별 전체 집합을 대조하고 각 연도 모든 세션에 identifier interval gap/overlap, membership count 급변, 누락·중복을 검사한다. 폐지 종목 가격 coverage와 terminal 근거를 별도로 통계화한다. 표본 성공만으로 전체 coverage PASS를 주지 않는다.

수용 기준: unexplained identity/membership mismatch 0; 알려진 결측은 사유/차단 정책/영향을 모두 명시. 필수 기간의 설명 불가능 누락 또는 terminal 영향이 남으면 historical backtest용 승인 보류. [Audit G02–G05](DATA_SOURCE_DEEP_AUDIT.md#required-evidence-before-reopening-the-gate) 해소 후 재판정한다.

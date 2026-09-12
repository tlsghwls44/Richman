# Korea Investment Open API Research

기준일: 2026-09-12 · 상태: 기존 공식 자료 조사 기준선, 계정 연동·주문 시험 미수행

## 근거의 범위

공식 Sample의 고정 기준은 [commit b4e6249](https://github.com/koreainvestment/open-trading-api/commit/b4e6249714418aa57833d1cbbbced39cbcc5b125)이다. Sample과 실제 계정별 운영 계약은 다를 수 있다. 아래 값은 구현 시 복사할 확정 명세가 아니라 Phase 10 재검증 목록이다. 최신 production 명세 전체를 검증했다고 주장하지 않는다.

[공식 Portal](https://apiportal.koreainvestment.com/intro)에서 확인된 2026-09-09 KRX 시간외/NXT 관련 공지 제목의 세부 내용·적용일은 기존 조사에서 확보하지 못했다. 과거 시간표를 운영 설정으로 확정하지 않는다.

## 환경·인증

| 항목 | PAPER | LIVE | 정책 |
|---|---|---|---|
| REST base | https://openapivts.koreainvestment.com:29443 | https://openapi.koreainvestment.com:9443 | 다른 자격증명·계정·설정 |
| Sample WebSocket | ws://ops.koreainvestment.com:31000 | ws://ops.koreainvestment.com:21000 | TLS 지원 여부 별도 확인 |
| Token | /oauth2/tokenP | 동일 경로, 다른 환경 | client_credentials, appkey/appsecret |
| WS approval | /oauth2/Approval | 동일 경로, 다른 환경 | appkey/secretkey 필드 확인 |
| Enable | 검증 후 별도 명령 | 기본 Disabled | 배포와 주문 활성화 분리 |

근거: [Sample 설정](https://github.com/koreainvestment/open-trading-api/blob/b4e6249714418aa57833d1cbbbced39cbcc5b125/kis_devlp.yaml), [인증 코드](https://github.com/koreainvestment/open-trading-api/blob/b4e6249714418aa57833d1cbbbced39cbcc5b125/examples_llm/kis_auth.py).

Sample의 1일 토큰 주석만으로 수명을 hard-code하지 않는다. 응답의 만료 정보와 실제 계정 정책을 사용하고 single-flight 갱신·안전한 캐시·clock skew 여유를 둔다. 제휴 OAuth의 다른 토큰 수명과 혼동하지 않는다. Sample의 평문 WS는 보안 미결 사항이다. 자체 proxy의 TLS만으로 proxy→Broker 구간이 보호되지는 않는다.

## REST / WebSocket 계약 후보

국내 REST prefix는 /uapi/domestic-stock/v1 이다.

| 목적 | 경로 또는 채널 | Sample 식별자 | 확인할 제한 |
|---|---|---|---|
| 현재가 | quotations/inquire-price | FHKST01010100 | 시장/venue code, 시각 |
| 일별 이력 | quotations/inquire-daily-itemchartprice | FHKST03010100 | 1회 최대 100건, 전체 과거 범위 별도 |
| 현금 매수 | trading/order-cash | LIVE TTTC0012U / PAPER VTTC0012U | 주문 유형·tick·venue |
| 현금 매도 | trading/order-cash | LIVE TTTC0011U / PAPER VTTC0011U | 가능 수량·세금 |
| 정정/취소 | trading/order-rvsecncl | TTTC0013U / VTTC0013U | 원주문 식별·잔량 |
| 잔고 | trading/inquire-balance | TTTC8434R / VTTC8434R | Sample 페이지 LIVE 50 / PAPER 20 |
| 일별 주문/체결, 최근 3개월 | trading/inquire-daily-ccld | TTTC0081R / VTTC0081R | LIVE 100 / PAPER 15건 |
| 더 오래된 주문/체결 | 동일 조회의 기간별 경로 선택 | CTSC9215R / VTSC9215R | 지원 기간·계정별 검증 |
| 휴장 조회 | quotations/chk-holiday | 코드 CTCA0903R | 주석의 구식 ID와 구분 |
| KRX 실시간 체결가 | WS | H0STCNT0 | 수신 시각·재연결 gap |
| KRX 호가 | WS | H0STASP0 | 구독 범위·한도 |
| 계좌 주문/체결 통보 | WS | H0STCNI0 / H0STCNI9 | 체결 외 접수·취소·거부 포함 |

각 함수의 근거는 [공식 국내주식 Sample 디렉터리](https://github.com/koreainvestment/open-trading-api/tree/b4e6249714418aa57833d1cbbbced39cbcc5b125/examples_llm/domestic_stock) 안의 inquire_price, inquire_daily_itemchartprice, order_cash, order_rvsecncl, inquire_balance, inquire_daily_ccld, chk_holiday, ccnl_krx, asking_price_krx, ccnl_notice이다.

페이지 수는 샘플 기준이다. 다음 페이지를 끝까지 조회하지 못한 잔고는 EMPTY가 아니라 INCOMPLETE이다. 체결 통보의 CNTG_YN 값 2(체결)와 1(통보)을 구분하고 실제 payload를 계약 시험으로 고정한다.

Sample의 가격 조정 flag 0/1과 venue J(KRX), NX(NXT), UN(통합)은 해당 endpoint별 의미를 확인한다. 종목 master·호가·주문 API의 필드를 하나로 일반화하지 않는다.

## Rate Limit / Error / Retry

정확한 현재 초당·분당·일별 한도와 WS 연결/구독 제한은 미확인이다. Sample sleep 0.05/0.5초를 서비스 보장 한도로 해석하지 않는다. 공식 저장소의 EGW00201 등 오류 예제를 참고하되 실제 오류 사전·response schema를 계정별로 확인한다. [공식 저장소](https://github.com/koreainvestment/open-trading-api).

정책:

- 환경·앱·계정·endpoint 기준 예산을 분리하고 취소/복구 조회를 대량 이력보다 우선한다.
- 조회는 제한된 재시도와 backoff/jitter를 사용한다.
- 주문 POST timeout은 UNKNOWN이다. HTTP client의 자동 재전송을 금지한다.
- Broker 조회에서 매칭되지 않았다는 한 번의 결과만으로 재주문하지 않는다.
- 401/403, rate limit, 거부, transport timeout, parsing 실패를 별도 사건으로 분류한다.
- API 오류를 빈 Position/현금/캘린더로 바꾸지 않는다.

## KRX / NXT 및 Calendar

초기 주문 venue는 KRX만을 제안한다. NXT는 종목별 대상·시간·주문 유형·routing 및 KIS PAPER 지원 확인 후 별도 Phase로 검토한다. [NXT 공식 시장 개요](https://nextrade.co.kr/marketOverview/content.do)의 기존 시간 설명만으로 2026-09-09 이후 운영을 확정하지 않는다. Trading session, 휴장, settlement day와 임시 변경을 버전 관리한다.

## Phase 10 진입 전 확인

현재 Portal 명세, Token 실제 만료, endpoint별 TR/필수 필드, PAPER 잔고·정정취소·WS 지원, 호출 한도, 9월 공지, 안전한 WS 전송, 거래/결제 calendar, pagination 완료 판정, 수수료/세금, 외부 수동 주문 식별을 확인한다.

이 문서는 KIS LIVE 주문 실행을 허용하지 않는다. Adapter는 [OMS](OMS_DESIGN.md)와 [Risk](RISK_MODEL.md) 밖에 노출하지 않는다.

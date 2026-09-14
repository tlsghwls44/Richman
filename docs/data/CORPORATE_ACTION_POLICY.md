# Corporate Action and Price Policy

상태: PROPOSED_POLICY. `CORPORATE_ACTION=CONDITIONAL`. [Samsung split sample](KRX_SAMPLE_AUDIT_RESULT.md#samsung-electronics-corporate-action-probe)은 raw-like nominal price evidence를 제공하지만, 공급자 adjustment semantics와 사건별 전체 이력은 미검증이다. 이 문서는 변환·backtest 구현이 아니다.

## RAW_PRICE_POLICY

- 원 응답 bytes와 공급자의 raw/adjusted 표기를 그대로 보존할 권한부터 확인한다.
- `RAW_CONFIRMED`, `ADJUSTED_DOCUMENTED`, `ADJUSTMENT_UNKNOWN`을 구분한다. 이름이 close이거나 거래소 자료라는 이유만으로 무조정 의미를 확정하지 않는다.
- 체결·현금 장부는 당시 거래 가능한 원가격과 실제 주식수 단위에 기반해야 한다. 수정주가로 실제 주문/체결 금액을 계산하지 않는다.
- 거래량·거래대금·시총·주식수는 각각 단위와 조정 여부를 가진다. 가격만 역조정해 놓고 거래량을 같은 단위로 가정하지 않는다.
- KRX/NXT/통합, session 범위, 거래일과 source cutoff를 키에 남긴다. 서로 다른 범위의 OHLC를 한 bar로 합치지 않는다.

## ADJUSTED_PRICE_POLICY

기본 연구 후보는 검증된 raw와 명시적 사건에서 자체 파생하는 split-adjusted series다. 아직 이 경로의 구현이나 데이터 이용권은 승인되지 않았다.

파생 series마다 adjustment_method/version, anchor_date, action_set_hash, as_of, price/volume 처리, dividend 포함 여부를 명시한다. split-only와 dividend-reinvested total return은 다른 데이터셋이다. source가 오늘 과거를 다시 썼다면 새 snapshot이지 이전 snapshot의 정정 overwrite가 아니다.

기본 historical signal에는 cutoff까지 알려지고 해당 series 규칙상 효력 발생한 사건만 적용한다. 미래 split로 현재 기준에 맞춘 전체 역사 series는 별도의 ex-post 연구 label을 가진다. 이를 절대가격·거래량·시총 기반 과거 signal에 무심코 사용하지 않는다.

공급 adjusted series를 채택하려면 사건별 포함범위, 기준일, 배당 재투자/세금 가정, 소급 재작성과 rounding을 확인해야 한다. [KIS 공식 sample](https://github.com/koreainvestment/open-trading-api/blob/main/examples_llm/domestic_stock/inquire_daily_itemchartprice/inquire_daily_itemchartprice.py)의 원/수정 선택 옵션 자체는 이 정의의 증거가 아니다.

## CORPORATE_ACTION_POLICY

공통 사건 필드: action_id, issuer/security/listing, type, announcement/publication evidence, ex_date, record_date, effective_at, payment_date, tradable_from, old/new units, ratio, cash, currency, terms_version, source receipt/hash, correction chain. 모르는 날짜를 다른 날짜로 대신 채우지 않는다.

| 사건 | 필요한 경제적 처리 | 검증/차단 |
|---|---|---|
| Split / reverse split | 구/신 주식수 비율, 단주 현금, 효력·매매재개 | 가격 역비율만 보고 사건 확정 금지 |
| 유상증자 / rights issue | 권리 발생·거래·행사기간, 행사가·납입, dilution | 모든 보유자가 무료 주식을 받았다고 가정 금지; 권리 참여정책 없으면 차단 |
| 무상증자 / bonus | 권리조건·배정비율·신주 거래가능일 | ex-date와 실제 인도/매매일 분리 |
| Dividend | 권리 기준·배당락·세전 현금·지급일 | 주식배당/현금배당 구분; 세금은 버전별 별도 가정 |
| Merger | 교환/현금 대가·승계 증권·소멸일 | 코드 이어붙이기 금지, terminal payout 중복 금지 |
| Spin-off | 존속/신설 지분·분배·상장 대기 | 사후 가격을 배분 당시 알려진 가격으로 사용 금지 |
| Code / name change | alias interval와 identity 근거 | 이름 변경만으로 경제 수익률 생성 금지 |
| 기타 자본변동/감자 | 유상/무상 여부·비율·현금·효력 | split로 일괄 근사 금지 |

사건 원천 우선순위는 공시된 권리 조건과 거래소 효력/매매 공지의 역할을 나눈다. DART 이사회 결의와 KRX 실제 거래 적용일이 다르면 하나를 삭제하지 않는다. 상충 시 최신 공개 정정과 각 기관의 관할 의미로 대조하고 unresolved 상태를 격리한다.

## Double-adjustment boundary

체결/보유 장부는 raw price + 실제 주식/현금 사건으로 구성한다. 별도의 조정 series는 signal 또는 총수익 비교에 사용한다. 총수익 series의 배당을 장부에 다시 더해 성과를 계산하지 않는다. split-adjusted 가격 수익률에 split 주식수 증가를 다시 곱하지 않는다.

가상 conservation fixture: 100주 × 10,000원에서 2:1 split만 발생하면 200주 × 5,000원으로 같은 가치다. 수익률 100% 또는 손실 50%가 나오면 단위/중복조정 오류다. 실제 시장의 ex-date 가격변동을 0으로 강제하는 테스트가 아니라 사건만의 회계 fixture다.

## Calendar dependency

공식 session_id와 open/close/break/auction, timezone, status(정상/특별/휴장), 공지 및 효력 interval을 정의한다. 연말 휴장, 임시휴장, 개장 지연/단축, 예외 시장 사건을 공식 운영공지와 대조한다. 수능일 등 특정 유형의 시간표를 매년 동일하다고 가정하지 않는다.

주가 행이 없으면 휴일이라는 역추론은 금지한다. calendar evidence가 없는 날은 데이터 누락과 휴장을 구분할 수 없으므로 quarantine한다. 최종 실제 calendar와 당시 알려진 예정 calendar를 구분하여 예기치 않은 휴장의 look-ahead를 방지한다. [Calendar 미결](DATA_SOURCE_DECISION_MATRIX.md)은 완료된 거래일 데이터셋이 아니다.

## Authenticated KRX sample semantics — 2026-09-14

The Samsung Electronics 50:1 split probe retained pre-split nominal prices through the zero-volume suspension window and resumed in post-split units on 2018-05-04. Issuer primary disclosures independently confirm the ratio and trading-suspension schedule. This supports `RAW_LIKE_NOMINAL_PRICE_EVIDENCE=OBSERVED_ONE_EVENT`, not `RAW_CONFIRMED_FOR_ALL_HISTORY`.

A zero-volume record with O/H/L zero and positive close, market cap, and listed shares is structurally valid. It must be tagged `NO_TRADE_OR_SUSPENSION_CANDIDATE`; formal suspension and execution eligibility require a separate status event. O/H/L must not be imputed from close.

`KRX_CORPORATE_ACTION_SEMANTICS=CONDITIONAL` remains because reverse splits, reductions, issues, dividends, mergers, spin-offs, identifier changes, retrospective rewrites, and rounding were not sampled.

## Future acceptance — not executed

각 사건 유형의 원문·효력일·전후 raw/adjusted·주식수·현금 표본을 대조한다. 원본 재작성 탐지, 미래 사건 누출, 배당/분할 중복, 단주·정지·재개, 권리 미참여와 현금부족 시나리오를 포함한다. 미지원 사건에 노출된 역사 포지션은 삭제로 숨기지 않고 해당 run의 제한/차단 사유로 보고한다.

`RAW_PRICE_POLICY`, `ADJUSTED_PRICE_POLICY`, `CORPORATE_ACTION_POLICY`의 공급자별 의미가 확인되기 전 해당 소스는 backtest-grade로 승격하지 않는다.

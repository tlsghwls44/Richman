# KIS PAPER read-only connectivity harness

This harness is an operator-reviewed entry point for a future, authenticated KIS PAPER read check. Its commands are explicit: without a command, the CLI does not load credentials, create a transport, or make a network request. `preflight` is offline. `run-read-sequence` is the only command that can make authenticated reads.

The sequence is strictly serial:

```text
PRECHECK → TOKEN → BALANCE → optional BUY_AVAILABILITY → ORDER_HISTORY → STOP
```

Any failure stops the sequence. A failed token request prevents balance; a failed balance prevents later reads; a failed optional availability query prevents order history. The transport owns its existing bounded retry behavior. The harness adds no retry loop.

## Commands

Generate one random lowercase UUIDv4 scope ID:

```powershell
python -m services.kis_paper_readonly.cli generate-scope-id
```

Run an offline preflight with a chosen external JSONL path and every rate-profile input supplied explicitly:

```powershell
python -m services.kis_paper_readonly.cli preflight `
  --paper-account-scope-id <lowercase-uuidv4> `
  --evidence-jsonl C:\private\kis-evidence\run-001.jsonl `
  --rate-profile-source <non-secret-source> `
  --rate-profile-confirmed-date YYYY-MM-DD `
  --rest-min-interval-seconds <seconds> `
  --token-min-interval-seconds <seconds> `
  --read-retry-delay-seconds <seconds> `
  --rate-limit-retry-delay-seconds <seconds> `
  --max-retry-after-seconds <seconds>
```

Run the read sequence with availability explicitly skipped:

```powershell
python -m services.kis_paper_readonly.cli run-read-sequence `
  --paper-account-scope-id <same-lowercase-uuidv4> `
  --history-date-kst YYYY-MM-DD `
  --skip-buy-availability `
  --evidence-jsonl C:\private\kis-evidence\run-001.jsonl `
  --rate-profile-source <non-secret-source> `
  --rate-profile-confirmed-date YYYY-MM-DD `
  --rest-min-interval-seconds <seconds> `
  --token-min-interval-seconds <seconds> `
  --read-retry-delay-seconds <seconds> `
  --rate-limit-retry-delay-seconds <seconds> `
  --max-retry-after-seconds <seconds>
```

To include the availability read, pass `--check-buy-availability`, `--pdno <operator-selected-code>`, and `--query-price-krw <positive-whole-number>`. The query contract pins `ORD_DVSN=00`. The harness does not pick a security or price. The query is read-only and does not create an order.

The history date is required, interpreted in KST, and limited to the provider's supported recent three-month window. A valid empty history response is a successful connectivity result.

## Offline preflight

Preflight checks only local state: `APP_ENV=PAPER`, `TRADING_MODE=PAPER`, both trading guards false, the real read transport enabled, all four PAPER credential values present, a valid explicit rate profile, canonical UUIDv4 scope, exact `GIT_SHA`/checkout HEAD match, clean source status, ignored `.env`, an unused `.jsonl` evidence path outside the repository, and the read-only transport method surface. It creates no HTTP client and makes no network call.

The runtime rate profile has no harness defaults. Operators provide REST minimum interval, token minimum interval, read retry delay, rate-limit retry delay, and maximum accepted `Retry-After`, along with non-secret `rate_profile_source` and `rate_profile_confirmed_date`. Every duration must be finite, positive, and representable by the transport. The maximum accepted `Retry-After` bounds provider-supplied waits; the harness does not prescribe a universal KIS quota.

The scope ID is a random UUIDv4 generated separately from account credentials. Pass the same explicit scope ID for later reads on that paper account. The harness rejects raw account-like input and never derives a scope from the account number.

Local PAPER values belong in the ignored `.env` file under `KIS_PAPER_APP_KEY`, `KIS_PAPER_APP_SECRET`, `KIS_PAPER_ACCOUNT_NUMBER`, and `KIS_PAPER_ACCOUNT_PRODUCT_CODE`. The harness checks presence only and never prints them. Do not commit `.env`.

## Responses and evidence

Balance validation requires `rt_cd="0"`, `output1` as a list of rows with the pinned security and quantity fields when rows are present, and `output2` account totals. Buy-availability validation requires `rt_cd="0"` and a decimal `output.nrcvb_buy_amt`. These field shapes follow the official KIS [balance example](https://github.com/koreainvestment/open-trading-api/tree/main/examples_llm/domestic_stock/inquire_balance) and [buy-availability example](https://github.com/koreainvestment/open-trading-api/tree/main/examples_llm/domestic_stock/inquire_psbl_order). Order-history pages go through the existing all-page continuation and row normalizer. The harness discards normalized rows before writing evidence.

Evidence is a new JSONL file outside the repository. Each line contains only `timestamp_utc`, `operation`, `runtime_git_sha`, `http_status`, `rt_cd`, `msg_cd`, `latency_ms`, `normalized_outcome`, `paper_account_scope_id`, `rate_profile_source`, and `rate_profile_confirmed_date`. It never stores credentials, token, authorization, full account values, product code, request/response payloads, holdings, buying power, or order rows/identifiers.

Before writing or printing, an in-process scan checks the console summary, complete candidate evidence content, and normalized errors against runtime secret values. A detected match stops the sequence, returns code 5, prints only `SECRET_LEAK_SCAN=FAIL`, and writes no evidence file. Operator errors contain only operation, normalized category, HTTP status, safe provider codes, and a safe next action.

## Exit codes and readiness

| Code | Meaning |
| ---: | --- |
| 0 | PASS: local harness sequence completed |
| 2 | PREFLIGHT_BLOCKED |
| 3 | AUTH_FAILED |
| 4 | READ_FAILED |
| 5 | SECRET_LEAK |
| 6 | CONTRACT_MISMATCH |

The harness uses only `KISPaperReadTransport` methods. It does not import the execution service or submission transport and exposes no submission, cancel, or modify CLI options. There is no database persistence or migration for connectivity evidence; Alembic remains at `0012_phase10_kis_paper_adapter`.

Implementation and tests use synthetic credentials and `httpx.MockTransport` only. CI makes no real KIS call and requires no KIS secret. The harness code is readiness work only; no command has been run against KIS, no authenticated call or broker credential use has occurred, and this work does not establish PAPER or LIVE readiness.

```text
READONLY_CONNECTIVITY_HARNESS_READY=YES
REAL_KIS_CONNECTIVITY_VERIFIED=NO
KIS_AUTHENTICATED_CALL=NO
BROKER_CREDENTIALS_USED=NO
PAPER_EXECUTION=NO
REAL_PAPER_CALL_ALLOWED=NO
PAPER_READY=NO
LIVE_READY=NO
```

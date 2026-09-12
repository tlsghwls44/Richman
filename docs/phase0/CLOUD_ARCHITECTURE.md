# Cloud Architecture

기준일: 2026-09-12 · 상태: 비용·배포 후보 비교, 계정/리소스 생성 없음

## 후보 비교

| Provider | 적합 역할 | 기존 조사 기준 비용·제약 | 권고 / 미결 |
|---|---|---|---|
| Vercel | Next.js frontend/Preview | Hobby 개인·비상업 이용 조건; Pro 기준 시작 요금 별도 | 이용 자격·Git production gate 확인 |
| Supabase | PostgreSQL/Auth 후보 | Free DB 500MB, Storage 1GB, 비활성 pause 등 조건; Pro 월 $25부터 | 장기 PAPER는 유료·backup 필요성 평가 |
| Oracle Cloud | 상시 API/Worker VM | Always Free A1·capacity·idle reclaim 제약 | 가용성 보장으로 취급하지 않음 |
| Google Cloud | VM 대안 | Free e2-micro는 특정 미국 region 등 제한 | 한국 지연·IP/egress 비용 비교 |
| AWS / Azure | Production 대안 | 구체 region·VM·DB 견적 미산출 | 무료 사용을 전제로 설계하지 않음 |

근거: [Vercel Hobby](https://vercel.com/docs/plans/hobby), [Vercel pricing](https://vercel.com/pricing), [Supabase pricing](https://supabase.com/pricing), [OCI Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), [Google Free tier](https://docs.cloud.google.com/free/docs/free-cloud-features), [Google VPC pricing](https://cloud.google.com/vpc/network-pricing).

기존 OCI 조사에서 확인된 A1 조건은 월 무료 사용량 환산 2 OCPU/12GB 기준이었다. 오래된 4 OCPU/24GB 설명을 확정값으로 재사용하지 않는다. Idle 판정·회수와 capacity 제한이 있어 장기 PAPER 안정성 증거와 충돌할 수 있다. 계약 시 최신 조건을 다시 확인하고 회수를 피하기 위한 인위적 부하를 만들지 않는다.

Google 무료 region과 VM 외에 공인 IP·egress가 모두 무료라고 가정하지 않는다. Supabase Free나 Vercel Hobby는 LIVE의 SLA/내구성 요구를 충족한다는 근거가 아니다.

## 배치안

```mermaid
flowchart TD
  U["Authenticated User"] --> W["Vercel Frontend"]
  W --> A["HTTPS FastAPI"]
  subgraph VM["Low-cost VM"]
    A
    T["Long-running Worker"]
    J["Scheduled Research Jobs"]
  end
  A --> D["PostgreSQL"]
  T --> D
  J --> D
  J --> O["Parquet / Object Storage"]
  T --> K["KIS PAPER"]
  T --> M["Monitoring / Alert"]
  D --> B["Independent Backup"]
  O --> B
```

Trading Worker는 Vercel serverless에서 실행하지 않는다. 초기 VM의 systemd 등 단순 process manager를 권고하며 Docker는 재현성과 배포에 유리한지 확인 후 선택한다. Kubernetes는 제외한다. Research 작업이 주문/복구를 굶기지 않도록 자원·일정을 분리한다.

API/DB/Worker region 지연, ARM dependency wheel 호환성, 디스크·메모리·정적 IP·HTTPS 비용을 Phase 1/12에서 검증한다. 개발 단계 VM 생성은 사용자 승인 없이 수행하지 않는다.

## DB 연결·복구

Supabase direct connection의 IPv6 요구와 session/transaction pooler 차이를 확인한다. 세션 유지가 필요한 lease/advisory lock을 transaction pooler에 의존시키지 않는다. Migration용 접속 경로와 app pool을 구분한다. [공식 연결 안내](https://supabase.com/docs/guides/database/connecting-to-postgres).

DB backup은 object storage 파일 자체를 모두 포함하지 않는다. 무료 환경은 별도 export/보관/복원 시험이 필요하다. 유료 daily backup과 PITR도 동일 기능이 아니다. 실제 RPO/RTO를 승인하고 장애 시 Broker reconciliation까지 수행한다. [Backup 안내](https://supabase.com/docs/guides/platform/backups).

## 비용 계획 — 견적 아님

조건에 맞는 Foundation은 $0에 가까울 수 있으나 가용성을 보장하지 않는다. 장기 PAPER 계획용 범위는 대략 월 $40–70 + 데이터·LLM·도메인·세금·초과 사용료다. 유료 Vercel seat 사용 시 별도 추가될 수 있다. 지역·요금제·보관량 미확정 상태의 추정이며 구매 승인이 아니다.

LIVE에서는 저렴함보다 검증된 복구·모니터링·안정성을 우선한다. 현재는 PAPER/LIVE 리소스, 결제, production 배포를 전혀 생성하지 않는다.

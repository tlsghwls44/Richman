import { fetchBackendStatus } from "../lib/backend";
import { runtimeIdentity } from "../lib/runtime";

export const dynamic = "force-dynamic";

export default async function Home() {
  const web = runtimeIdentity();
  const backend = await fetchBackendStatus(process.env.API_BASE_URL);
  const labels = {
    ready: "Healthy",
    not_ready: "Not ready",
    not_configured: "Not connected",
    unavailable: "Unavailable",
    invalid_response: "Invalid response",
  };
  const identity = "identity" in backend ? backend.identity : null;

  return (
    <main>
      <p className="eyebrow">PROJECT FOUNDATION · PHASE 1</p>
      <h1>Richman</h1>
      <p>한국 주식 Quant Platform의 개발 기반입니다.</p>
      <section aria-labelledby="status-title">
        <h2 id="status-title">System status</h2>
        <dl>
          <dt>Environment</dt><dd>{web.environment}</dd>
          <dt>Web version</dt><dd>{web.application_version}</dd>
          <dt>Web Git SHA</dt><dd className="sha">{web.git_sha}</dd>
          <dt>API status</dt><dd>{labels[backend.status]}</dd>
          <dt>Database</dt><dd>{"database" in backend ? backend.database : "Unknown"}</dd>
          <dt>API environment</dt><dd>{identity?.environment ?? "Unknown"}</dd>
          <dt>API version</dt><dd>{identity?.application_version ?? "Unknown"}</dd>
          <dt>API Git SHA</dt><dd className="sha">{identity?.git_sha ?? "Unknown"}</dd>
          <dt>Trading mode</dt><dd>{identity?.trading_mode ?? web.trading_mode}</dd>
          <dt>LIVE trading</dt><dd className="disabled">DISABLED</dd>
        </dl>
      </section>
      <p className="note">현재 주문 기능은 없습니다. API 연결 전 상태는 Healthy로 표시하지 않습니다.</p>
    </main>
  );
}

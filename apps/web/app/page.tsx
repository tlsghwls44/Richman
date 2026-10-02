import Image from "next/image";
import Link from "next/link";
import { Button, Card, ScopeBanner } from "../components/design-system";
import { StatusBadge } from "../components/status-badge";

export const dynamic = "force-dynamic";
const stages = [
  ["01 Research", "Universe + raw Factors", true],
  ["02 Rank", "Exact contribution lineage", true],
  ["03 Backtest", "Bounded synthetic result", true],
  ["04 Portfolio", "Target composition concept", false],
  ["05 Execution", "Orders / OMS concept", false],
] as const;

export default function Landing() {
  return <div className="landing">
    <header className="landing-nav landing-container"><Link className="brand" href="/">Richman</Link><nav aria-label="Landing navigation"><Link href="/research">Research</Link><Link href="/backtests">Backtests</Link><a href="#roadmap">Roadmap</a></nav><Button href="/dashboard">Open Demo Workspace</Button></header>
    <main>
      <section className="landing-hero landing-container">
        <div className="hero-narrative"><StatusBadge tone="info">DEMO · SYNTHETIC DATA</StatusBadge><h1>Research with<br />traceable evidence.</h1><p>A personal quant research platform. Inspect published research, follow exact lineage, and examine bounded backtest results.</p><Button href="/dashboard" primary>Open Demo Workspace</Button><div className="hero-secondary"><Link href="/research">Explore Research →</Link><Link href="/backtests">View Backtests →</Link></div><p className="caption">No real market or broker data<br />READ ONLY · No execution enabled</p></div>
        <div className="landing-product"><h2>Research → Backtest</h2><p>One published chain. Every result has an identity.</p><p>Universe → Factors → Ranking</p>
          <div className="research-table-wrap desktop-only"><table className="research-table"><caption>Rank / Market / code / Contributions</caption><thead><tr><th scope="col">Rank</th><th scope="col">Market / code</th><th scope="col">Contributions</th></tr></thead><tbody>{["1","1","3"].map((rank,i)=><tr key={i}><td>{rank}</td><td>KOSPI · 00000{i+1}</td><td>3 raw factors</td></tr>)}</tbody></table></div>
          <div className="mobile-only"><Card title="1 · KOSPI / 000001"><p>Competition ranks 1, 1, 3</p><p>3 raw factors · exact persisted values</p></Card></div>
          <article className="card landing-metric"><span>net_return</span><strong>-11999 / 1000000</strong><code>≈ -1.20% · bounded synthetic</code></article>
          <figure className="card landing-chart"><figcaption>Equity</figcaption><p className="caption">● IS solid · ◇ OOS dashed · View exact data</p><div className="landing-chart-geometry"><Image className="landing-plot-desktop" src="/figma/landing-equity.svg" width={560} height={220} alt="Synthetic equity starts at 1/1, rises in sample and falls out of sample." /><Image className="landing-plot-tablet" src="/figma/landing-equity-tablet.svg" width={624} height={220} alt="Synthetic equity starts at 1/1, rises in sample and falls out of sample." /><Image className="landing-plot-mobile" src="/figma/landing-equity-mobile.svg" width={278} height={180} alt="Synthetic equity starts at 1/1, rises in sample and falls out of sample." /></div><div className="landing-chart-dates"><span>2026-09-23 · IN_SAMPLE</span><span>2026-09-24 · OUT_OF_SAMPLE</span></div><p>Verified equity at persisted execution endpoints. Starting equity = 1/1.</p></figure>
        </div>
      </section>
      <section className="landing-band"><div className="landing-container"><h2>From research to reproducible evidence</h2><p>A deliberate workflow, with clear boundaries.</p><div className="workflow-stages">{stages.map(([title,description,available])=><Card key={title} title={title} description={description}><StatusBadge tone={available ? "success" : "neutral"}>{available ? "IMPLEMENTED" : "FUTURE · NOT IMPLEMENTED"}</StatusBadge></Card>)}</div></div></section>
      <section className="landing-section landing-container"><h2>Look closely. Keep the evidence intact.</h2><p>Current capabilities in the demo workspace</p><div className="capability-grid"><Card title="Published research" description="Universe membership, three raw Factors, tied Ranking and source breadth — linked by exact publications." /><Card title="Bounded backtests" description="Overall, IN_SAMPLE and OUT_OF_SAMPLE metrics. Equity, Drawdown, Steps and simulated research fills." /><Card title="Clear platform boundaries" description="Readiness and runtime context stay visible. Full identifiers are available when you need to inspect provenance." /></div></section>
      <section className="landing-band"><div className="landing-container"><h2 className="page-title">Understand the result, not just the number.</h2><p>Research records are descriptive. Backtest results are bounded synthetic evidence.</p><p>Research preserves membership decisions, exact raw observations, factor contributions and source-sector labels. Ranking is not an investment recommendation.</p><p>Backtests use a pinned Ranking sequence and explicit fill/cost rules. The IS/OOS boundary is a bounded synthetic split; it is not independent external validation.</p></div></section>
      <section className="landing-section landing-container"><h2>A research workspace with honest limits</h2><p>Available views do not imply trading readiness.</p><ScopeBanner title="Research evidence · execution gates closed" tone="warning">PIT Dataset NO · Backtest Grade NO · PAPER NO · LIVE NO · KIS NOT VERIFIED</ScopeBanner><p>Synthetic preview data is separate from local read-only API data. No real market payload, broker credential or execution path is available in the demo.</p></section>
      <section className="landing-band" id="roadmap"><div className="landing-container"><h2>Built in deliberate stages</h2><p>Phase 11 is still incomplete.</p><dl className="metadata-list"><div className="metadata-row"><dt>Accepted</dt><dd>11A Shell · 11B Research · 11C Backtests</dd></div><div className="metadata-row"><dt>Implementation</dt><dd>11D Portfolio read-only views ? acceptance pending</dd></div><div className="metadata-row"><dt>Future</dt><dd>11E Orders / OMS</dd></div><div className="metadata-row"><dt>Readiness</dt><dd>PIT, production-grade backtest, PAPER and LIVE remain closed</dd></div></dl></div></section>
      <section className="landing-section landing-container"><h2 className="page-title">Explore the evidence.</h2><p>Enter a read-only workspace using clearly labelled synthetic data.</p><Button href="/dashboard" primary>Open Demo Workspace</Button></section>
    </main>
    <footer className="landing-band"><div className="landing-container"><p>Richman · Personal Quant Research Platform</p><p className="caption">Demo · Synthetic data · Read only · No investment recommendation</p></div></footer>
  </div>;
}

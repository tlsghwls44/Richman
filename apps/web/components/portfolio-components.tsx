import Link from "next/link";
import type { ReactNode } from "react";
import { ScopeBanner } from "./design-system";
import { ExactRational } from "./research-components";
import type { ExactRationalValue } from "../lib/backend";
import type { PortfolioOptions } from "../lib/portfolio";

export function PortfolioScope() {
  return <ScopeBanner title="BOUNDED_RESEARCH_PORTFOLIO" tone="warning">Research integer target allocations and target transitions only. These values describe Portfolio construction; they are not account positions, broker balances, orders or execution. SIGNAL_DATE_CLOSE_REFERENCE_V1 uses signal date T CLOSE for valuation and deterministic construction. It does not imply a fill, same-day execution, T+1 OPEN or a guaranteed next session.</ScopeBanner>;
}
export function portfolioHref(path: string, options: PortfolioOptions) {
  const query = new URLSearchParams();
  Object.entries(options).forEach(([k,v]) => {if (v !== undefined && v !== "") query.set(k,String(v));});
  return query.size ? `${path}?${query}` : path;
}
export function PortfolioTable({ caption, columns, rows }: {caption:string;columns:string[];rows:{id:string;cells:ReactNode[]}[]}) {
  if (!rows.length) return <p className="empty-state" role="status">No records match these filters.</p>;
  return <>
    <div className="research-table-wrap desktop-only"><table className="research-table portfolio-table"><caption>{caption}</caption><thead><tr>{columns.map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead><tbody>{rows.map((row) => <tr key={row.id}>{row.cells.map((cell,index) => index === 0 ? <th scope="row" key={index}>{cell}</th> : <td key={index}>{cell}</td>)}</tr>)}</tbody></table></div>
    <div className="portfolio-cards mobile-only" aria-label={caption}>{rows.map((row) => <article className="card portfolio-card" key={row.id}><h3>{row.cells[0]}</h3><dl>{row.cells.slice(1).map((cell,index) => <div key={columns[index+1]}><dt>{columns[index+1]}</dt><dd>{cell}</dd></div>)}</dl></article>)}</div>
  </>;
}
export function PortfolioPagination({cursor,path,query,label}: {cursor:string|null;path:string;query:PortfolioOptions;label:string}) {
  return <nav className="research-pagination" aria-label={`${label} pagination`}>{cursor ? <Link className="pagination-link" href={portfolioHref(path,query)}>Next {label} page</Link> : <span className="pagination-end">End of {label}</span>}</nav>;
}
export function TargetChange({value}: {value:string}) {
  const delta = BigInt(value);
  return <span>{delta > BigInt(0) ? "Increase target" : delta < BigInt(0) ? "Decrease target" : "Maintain target"}<br /><code className="exact-integer">{value}</code></span>;
}
export function PortfolioMetric({label,value}: {label:string;value:string|ExactRationalValue|null}) {
  return <article className="card portfolio-metric"><h3>{label}</h3>{value === null ? <p>Genesis · no previous Portfolio</p> : typeof value === "string" ? <code className="exact-integer">{value}</code> : <ExactRational value={value} />}</article>;
}

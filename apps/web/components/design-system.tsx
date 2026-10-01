import Link from "next/link";
import type { ReactNode } from "react";
import { CopyAction } from "./copy-action";
import type { PublicationMetadata } from "../lib/backend";

export function Button({ href, children, primary = false }: { href: string; children: ReactNode; primary?: boolean }) {
  return <Link href={href} className={`button${primary ? " button-primary" : ""}`}>{children}</Link>;
}
export function ScopeBanner({ title, children, tone = "demo" }: { title: string; children: ReactNode; tone?: "demo" | "warning" | "restricted" }) {
  return <aside className="scope-banner" data-tone={tone}><strong>{title}</strong><p>{children}</p></aside>;
}
export function Card({ title, description, children }: { title: string; description?: string; children?: ReactNode }) {
  return <article className="card"><h3>{title}</h3>{description ? <p>{description}</p> : null}{children}</article>;
}
export function ShaIdentifier({ value }: { value: string }) {
  return <details className="sha-disclosure"><summary><code>{value.length > 16 ? `${value.slice(0, 8)}…${value.slice(-4)}` : value}</code><span>View provenance →</span></summary><code className="sha-value">{value}</code><CopyAction value={value} /></details>;
}

export function SnapshotMetadata({ items }: { items: { label: string; value: ReactNode; className?: string }[] }) {
  const primary = items.filter((item) => /^(As-of date|Published at|Market scope|Included decisions|Excluded decisions|Ranking definition|Factor set|Definition ID|Definition version)$/.test(item.label));
  const secondary = items.filter((item) => !primary.includes(item));
  const identity = items.find((item) => item.label.includes("SHA"));
  const parents = items.filter((item) => /parent|FactorSnapshot|Universe snapshot/i.test(item.label));
  return <>{identity ? <div className="snapshot-identity">{identity.value}</div> : null}<dl className="metadata-list">{primary.map((item) => <div className="metadata-row" key={item.label}><dt>{item.label}</dt><dd>{item.value}</dd></div>)}</dl>{parents.length ? <div className="scope-banner publication-lineage"><h3>Publication lineage</h3><dl className="metadata-list">{parents.map((item) => <div className="metadata-row" key={item.label}><dt>{item.label}</dt><dd>{item.value}</dd></div>)}</dl></div> : null}<details className="provenance"><summary>Publication identity and provenance</summary><dl className="metadata-list">{secondary.map((item) => <div className="metadata-row" key={item.label}><dt>{item.label}</dt><dd>{item.value}</dd></div>)}</dl></details></>;
}
export function Provenance({ sha, items = [] }: { sha: string; items?: { label: string; value: string }[] }) {
  return <details className="provenance"><summary>Provenance</summary><p>Exact publication identity and pinned source evidence.</p><div className="provenance-identity"><code className="sha-value">{sha}</code><CopyAction value={sha} /></div><dl className="metadata-list">{items.map((item) => <div className="metadata-row" key={item.label}><dt>{item.label}</dt><dd>{item.label.includes("SHA") || item.label.includes("Manifest") ? <ShaIdentifier value={item.value} /> : item.value}</dd></div>)}</dl></details>;
}
const paths: Partial<Record<PublicationMetadata["domain"], string>> = { UNIVERSE: "universes", FACTORS: "factors", RANKING: "rankings", SECTOR_REGIME: "sector-regime" };
export function PublicationLineage({ publications }: { publications: PublicationMetadata[] }) {
  return <section className="scope-banner publication-lineage"><h3>Publication lineage</h3><p>Each stage links to its exact published identity.</p><nav aria-label="Research publication lineage">{Object.entries(paths).map(([domain, path], index) => {
    const item = publications.find((p) => p.domain === domain);
    const label = ["Universe", "Factors", "Ranking", "Sector / Regime"][index];
    return <span key={domain}>{index ? <span aria-hidden="true"> → </span> : null}{item?.status === "AVAILABLE" && item.exact_sha256 ? <Link href={`/research/${path}/${item.exact_sha256}`}>{label} <code>{item.exact_sha256.slice(0,8)}…</code></Link> : <span>{label} · unavailable</span>}</span>;
  })}</nav></section>;
}

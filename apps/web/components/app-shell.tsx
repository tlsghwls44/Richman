import Link from "next/link";
import type { ReactNode } from "react";
import { isSyntheticDemo } from "../lib/demo";
import { MobileNav } from "./mobile-nav";
import { StatusBadge } from "./status-badge";
import { ScopeBanner } from "./design-system";

type Destination = "dashboard" | "research" | "backtests" | "portfolio" | "orders" | "system";
const links: { href: string; label: string; id: Destination }[] = [
  { href: "/dashboard", label: "Dashboard", id: "dashboard" },
  { href: "/research", label: "Research", id: "research" },
  { href: "/backtests", label: "Backtests", id: "backtests" },
  { href: "/portfolio", label: "Portfolio", id: "portfolio" },
  { href: "/orders", label: "Orders / OMS", id: "orders" },
  { href: "/system", label: "System", id: "system" },
];
export function AppShell({ children, active, environment }: { children: ReactNode; active: Destination; environment: string }) {
  const demo = isSyntheticDemo();
  const label = links.find((link) => link.id === active)!.label;
  return <div className="app-shell">
    <a className="skip-link" href="#workspace">Skip to content</a>
    <aside className="sidebar">
      <Link className="brand" href="/" aria-label="Richman home">Richman</Link>
      <p className="nav-section-title">{demo ? "Demo workspace" : "Workspace"}</p>
      <nav aria-label="Primary navigation"><ul className="nav-list">{links.map((link) => <li key={link.id}><Link className="nav-link" href={link.href} aria-current={active === link.id ? "page" : undefined}>{link.label}</Link></li>)}</ul></nav>
      <div className="sidebar-footer"><p>Research with traceable evidence.<br />No execution is enabled.</p><StatusBadge tone="info">READ ONLY</StatusBadge></div>
    </aside>
    <div className="product-frame">
      <header className="topbar"><div className="mobile-menu-wrap"><MobileNav active={active} demo={demo} /></div><div className="topbar-context"><span className="topbar-product">Workspace <span aria-hidden="true">/</span> {label}</span><span className="topbar-desktop-label">READ ONLY · {demo ? "Demo workspace" : `${environment} · LOCAL ONLY`}</span></div></header>
      <main className="main-content" id="workspace">{demo ? <ScopeBanner title="DEMO · SYNTHETIC DATA">No real market or broker data</ScopeBanner> : null}{children}</main>
      <footer className="site-footer">Richman &#183; Read only &#183; Research evidence only</footer>
    </div>
  </div>;
}

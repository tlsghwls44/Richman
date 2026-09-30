import Link from "next/link";
import type { ReactNode } from "react";

import { MobileNav } from "./mobile-nav";
import { StatusBadge } from "./status-badge";

type Destination = "dashboard" | "research" | "backtests" | "system";

const links: { href: string; label: string; id: Destination }[] = [
  { href: "/", label: "Dashboard", id: "dashboard" },
  { href: "/research", label: "Research", id: "research" },
  { href: "/backtests", label: "Backtests", id: "backtests" },
  { href: "/system", label: "System", id: "system" },
];

export function AppShell({
  children,
  active,
  environment,
}: {
  children: ReactNode;
  active: Destination;
  environment: string;
}) {
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link className="brand" href="/" aria-label="Richman dashboard home">
          <span className="brand-mark" aria-hidden="true">R</span>
          <span>
            <span className="brand-name">Richman</span>
            <span className="brand-caption">Quant Platform</span>
          </span>
        </Link>
        <p className="nav-section-title">Workspace</p>
        <nav aria-label="Primary navigation">
          <ul className="nav-list">
            {links.map((link) => (
              <li key={link.id}>
                <Link
                  className="nav-link"
                  href={link.href}
                  aria-current={active === link.id ? "page" : undefined}
                >
                  <span className="nav-dot" aria-hidden="true" />
                  {link.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <div className="sidebar-footer">
          <StatusBadge tone="notice">READ ONLY</StatusBadge>
          <p>No trading controls are available in this workspace.</p>
        </div>
      </aside>

      <div className="product-frame">
        <header className="topbar">
          <div className="mobile-menu-wrap"><MobileNav active={active} /></div>
          <div className="topbar-context">
            <span className="topbar-product">Richman <span aria-hidden="true">/</span> Quant Platform</span>
            <span className="topbar-desktop-label">
              {active === "research"
                ? "Published research"
                : active === "backtests" ? "Published Backtests" : "Dashboard foundation"}
            </span>
          </div>
          <StatusBadge tone="info">{environment} · LOCAL ONLY</StatusBadge>
        </header>
        <main className="main-content">{children}</main>
        <footer className="site-footer">
          <span>Richman</span>
          <span>Local development surface · Read only</span>
        </footer>
      </div>
    </div>
  );
}

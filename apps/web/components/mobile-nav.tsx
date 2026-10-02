"use client";

import Link from "next/link";
import Image from "next/image";
import { useRef, useState } from "react";

type Destination = "dashboard" | "research" | "backtests" | "portfolio" | "orders" | "system";

const links: { href: string; label: string; id: Destination }[] = [
  { href: "/dashboard", label: "Dashboard", id: "dashboard" },
  { href: "/research", label: "Research", id: "research" },
  { href: "/backtests", label: "Backtests", id: "backtests" },
  { href: "/portfolio", label: "Portfolio", id: "portfolio" },
  { href: "/orders", label: "Orders / OMS", id: "orders" },
  { href: "/system", label: "System", id: "system" },
];

export function MobileNav({ active, demo = false }: { active: Destination; demo?: boolean }) {
  const triggerRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);

  function openMenu() {
    dialogRef.current?.showModal();
    setOpen(true);
  }

  function closeMenu() {
    dialogRef.current?.close();
    setOpen(false);
  }

  return (
    <>
      <button
        ref={triggerRef}
        className="menu-trigger"
        type="button"
        aria-label="Open navigation menu"
        aria-haspopup="dialog"
        aria-controls="mobile-navigation"
        aria-expanded={open}
        onClick={openMenu}
      >
        <Image src="/figma/menu.svg" alt="" width={20} height={20} />
      </button>
      <dialog
        className="mobile-drawer"
        id="mobile-navigation"
        ref={dialogRef}
        aria-labelledby="mobile-navigation-title"
        onClose={() => { setOpen(false); triggerRef.current?.focus(); }}
      >
        <div className="drawer-panel">
          <div className="drawer-heading">
            <div>
              <p className="brand-kicker">RICHMAN</p>
              <h2 id="mobile-navigation-title">Navigation</h2>
            </div>
            <button className="drawer-close" type="button" onClick={closeMenu} autoFocus>
              Close
            </button>
          </div>
          <nav aria-label="Mobile primary navigation">
            <ul className="nav-list">
              {links.map((link) => (
                <li key={link.id}>
                  <Link
                    className="nav-link"
                    href={link.href}
                    aria-current={active === link.id ? "page" : undefined}
                    onClick={closeMenu}
                  >
                    <span className="nav-dot" aria-hidden="true" />
                    {link.label}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
          <p className="drawer-note">{demo ? "DEMO \u00b7 SYNTHETIC DATA" : "Local development"}{"\u00b7"} READ ONLY</p>
        </div>
      </dialog>
    </>
  );
}

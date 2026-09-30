"use client";

import Link from "next/link";
import { useRef, useState } from "react";

type Destination = "dashboard" | "research" | "backtests" | "system";

const links: { href: string; label: string; id: Destination }[] = [
  { href: "/", label: "Dashboard", id: "dashboard" },
  { href: "/research", label: "Research", id: "research" },
  { href: "/backtests", label: "Backtests", id: "backtests" },
  { href: "/system", label: "System", id: "system" },
];

export function MobileNav({ active }: { active: Destination }) {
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
        className="menu-trigger"
        type="button"
        aria-label="Open navigation menu"
        aria-haspopup="dialog"
        aria-controls="mobile-navigation"
        aria-expanded={open}
        onClick={openMenu}
      >
        <span aria-hidden="true" className="menu-icon"><i /><i /><i /></span>
      </button>
      <dialog
        className="mobile-drawer"
        id="mobile-navigation"
        ref={dialogRef}
        aria-labelledby="mobile-navigation-title"
        onClose={() => setOpen(false)}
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
          <p className="drawer-note">Read only · Local development</p>
        </div>
      </dialog>
    </>
  );
}

"use client";

import { useId, useRef, useState, type ReactNode } from "react";

/** Secondary views; all panels remain mounted so exact values and filter state survive. */
export function Tabs({ label, items }: { label: string; items: { label: string; content: ReactNode }[] }) {
  const id = useId();
  const [selected, setSelected] = useState(0);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  function select(index: number) {
    setSelected(index);
    buttons.current[index]?.focus();
  }
  return <div className="tabs">
    <div className="tab-list" role="tablist" aria-label={label}>
      {items.map((item, index) => <button key={item.label} ref={(element) => { buttons.current[index] = element; }}
        type="button" role="tab" id={`${id}-tab-${index}`} aria-controls={`${id}-panel-${index}`}
        aria-selected={selected === index} tabIndex={selected === index ? 0 : -1}
        onClick={() => setSelected(index)} onKeyDown={(event) => {
          const next = event.key === "ArrowRight" ? (index + 1) % items.length
            : event.key === "ArrowLeft" ? (index + items.length - 1) % items.length
            : event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 : undefined;
          if (next !== undefined) { event.preventDefault(); select(next); }
        }}>{item.label}</button>)}
    </div>
    {items.map((item, index) => <div key={item.label} role="tabpanel" id={`${id}-panel-${index}`}
      aria-labelledby={`${id}-tab-${index}`} tabIndex={0} hidden={selected !== index}>{item.content}</div>)}
  </div>;
}

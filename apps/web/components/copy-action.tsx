"use client";
import { useState } from "react";

export function CopyAction({ value }: { value: string }) {
  const [message, setMessage] = useState("");
  async function copy() {
    try { await navigator.clipboard.writeText(value); setMessage("Copied exact value"); }
    catch { setMessage("Copy unavailable. Select the exact value above."); }
  }
  return <span className="copy-action"><button type="button" onClick={copy}>Copy full SHA</button><span role="status">{message}</span></span>;
}

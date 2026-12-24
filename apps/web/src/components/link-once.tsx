"use client";

import { useId, useState } from "react";

/** A link the API gives once: read-only, with a copy button. Its field stays selectable for a manual copy. */
export function LinkOnce({ link, title, help, label, copy, copied }: { link: string; title: string; help: string; label: string; copy: string; copied: string }) {
  const id = useId();
  const [done, setDone] = useState(false);
  async function write() {
    try {
      await navigator.clipboard.writeText(link);
      setDone(true);
    } catch {
      setDone(false);
    }
  }
  return <div className="notice link-once" role="status">
    <p><strong>{title}</strong> · {help}</p>
    <span className="link-once-row">
      <label htmlFor={id} className="sr-only">{label}</label>
      <input id={id} readOnly value={link} onFocus={(e) => e.currentTarget.select()} />
      <button type="button" className="dashboard-button" onClick={() => void write()}>{done ? copied : copy}</button>
    </span>
  </div>;
}

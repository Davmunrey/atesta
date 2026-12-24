"use client";

import { type ReactNode, useId, useState } from "react";

/** A secret Atesta will not show again: its text, selectable, and a copy button. */
export function SecretOnce({ value, title, help, label, copy, copied, children }: {
  value: string; title: string; help: string; label: string; copy: string; copied: string; children?: ReactNode;
}) {
  const id = useId();
  const [done, setDone] = useState(false);
  async function write() {
    try {
      await navigator.clipboard.writeText(value);
      setDone(true);
    } catch {
      setDone(false); // the field stays selectable for a manual copy
    }
  }
  return <div className="notice link-once" role="status">
    <p><strong>{title}</strong> · {help}</p>
    <span className="link-once-row">
      <label htmlFor={id} className="sr-only">{label}</label>
      <input id={id} readOnly value={value} onFocus={(e) => e.currentTarget.select()} />
      <button type="button" className="dashboard-button" onClick={() => void write()}>{done ? copied : copy}</button>
    </span>
    {children}
  </div>;
}

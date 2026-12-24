"use client";

import { useTranslations } from "next-intl";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { Panel } from "@atesta/ui/page-frame";

export type CreateState = { id: string; open: boolean; toggle: () => void; close: () => void };

/** The state a list page shares between its header button and the form it opens (create-panel spec). */
export function useCreatePanel(): CreateState {
  const id = useId();
  const [open, setOpen] = useState(false);
  return { id, open, toggle: () => setOpen(!open), close: () => { setOpen(false); document.getElementById(`${id}-button`)?.focus(); } };
}

/** The page's main action until the form is open: then the form's own button is. A page with a second form gives that one `secondary`. */
export function CreateButton({ panel, secondary = false, children }: { panel: CreateState; secondary?: boolean; children: ReactNode }) {
  return <button id={`${panel.id}-button`} type="button" className={secondary || panel.open ? "dashboard-button" : "button-primary"} aria-expanded={panel.open}
    aria-controls={panel.open ? panel.id : undefined} onClick={panel.toggle}>{children}</button>;
}

/** The form under the header, only while it is open; its first field takes the focus. */
export function CreatePanel({ panel, title, description, children }: { panel: CreateState; title: string; description?: ReactNode; children: ReactNode }) {
  return panel.open ? <OpenPanel panel={panel} title={title} description={description}>{children}</OpenPanel> : null;
}

function OpenPanel({ panel, title, description, children }: { panel: CreateState; title: string; description?: ReactNode; children: ReactNode }) {
  const t = useTranslations("console");
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => body.current?.querySelector<HTMLElement>("input, select, textarea")?.focus(), []);
  return <Panel title={title} description={description} actions={<button type="button" className="dashboard-button" onClick={panel.close}>{t("closeForm")}</button>}>
    <div id={panel.id} ref={body}>{children}</div>
  </Panel>;
}

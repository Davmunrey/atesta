"use client";

import { type ReactNode, useState } from "react";
import { SidePanel } from "@atesta/ui/overlay";

export type CreateState = { open: boolean; show: () => void; close: () => void };

/** The state a list page shares between its header button and the form it opens (create-panel spec). */
export function useCreatePanel(): CreateState {
  const [open, setOpen] = useState(false);
  return { open, show: () => setOpen(true), close: () => setOpen(false) };
}

/** The page's main action. A page with a second form gives that one `secondary`. */
export function CreateButton({ panel, secondary = false, children }: { panel: CreateState; secondary?: boolean; children: ReactNode }) {
  return <button type="button" className={secondary ? "dashboard-button" : "button-primary"} aria-haspopup="dialog" onClick={panel.show}>{children}</button>;
}

/** Other ways to start the same record, above its form: from a document, or from a file. */
export function CreateFrom({ children }: { children: ReactNode }) {
  return <p className="create-from">{children}</p>;
}

/** The form in the side panel, only while it is open: the list stays where it was. */
export function CreatePanel({ panel, title, description, hold, children }: { panel: CreateState; title: string; description?: ReactNode; hold?: boolean; children: ReactNode }) {
  return panel.open ? <SidePanel title={title} description={description} hold={hold} onClose={panel.close}>{children}</SidePanel> : null;
}

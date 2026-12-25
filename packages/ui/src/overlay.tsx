"use client";

import { useTranslations } from "next-intl";
import { type MouseEvent, type ReactNode, type SyntheticEvent, useId, useLayoutEffect, useRef, useState } from "react";
import { Icon } from "./icons";

/** What a title means, one click away: the text opens beside the button, or from the bottom on a phone (less-text spec). */
export function HelpTip({ title, children }: { title: string; children: ReactNode }) {
  const t = useTranslations("console");
  const id = `help-${useId().replace(/:/g, "")}`;
  return <>
    <button type="button" className="help-button" popoverTarget={id} aria-label={t("helpAbout", { title })}><Icon name="help" size={18} /></button>
    <div id={id} popover="auto" className="help-tip">{children}</div>
  </>;
}

const FIELDS = "input:not([type=hidden]), select, textarea";

/**
 * The detail of what the page shows, or a form, at the side while the page stays where it was (less-text spec).
 * With `hold`, what it shows is shown once: only its close button takes it away, and nothing is left to save.
 * Mount it to open it. A native modal: the browser keeps the focus inside, closes on Escape and gives the focus back.
 */
export function SidePanel({ title, description, hold = false, onClose, children }: { title: string; description?: ReactNode; hold?: boolean; onClose: () => void; children: ReactNode }) {
  const t = useTranslations("console");
  const id = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const edited = useRef<HTMLFormElement | null>(null); // the form someone typed in; gone once it is saved
  const [asking, setAsking] = useState(false);
  useLayoutEffect(() => {
    const node = dialog.current!;
    node.showModal();
    node.querySelector<HTMLElement>(`.side-panel-body :is(${FIELDS})`)?.focus();
    const saved = () => { edited.current = null; }; // a form that stays open after saving resets itself
    node.addEventListener("reset", saved);
    return () => node.close(); // before the node goes, so the browser returns the focus
  }, []);
  const unsaved = () => Boolean(edited.current?.isConnected);
  const leave = () => { if (!hold && unsaved() && !asking) setAsking(true); else onClose(); };
  const onCancel = (e: SyntheticEvent) => { if (e.target !== dialog.current) return; e.preventDefault(); if (!hold) leave(); };
  const onClick = (e: MouseEvent<HTMLDialogElement>) => {
    if (e.target === dialog.current) { if (!hold) leave(); } // the backdrop: the content fills the dialog
    else if ((e.target as HTMLElement).closest('a[href^="#"]')) onClose(); // it points at the page behind
  };
  // A browser lets a page refuse Escape once: the second one, or Android's back gesture, closes the dialog anyway.
  const onNativeClose = (e: SyntheticEvent) => {
    if (e.target !== dialog.current || dialog.current.open) return;
    if (hold) dialog.current.showModal(); else onClose();
  };
  return <dialog ref={dialog} className="side-panel" aria-labelledby={id} onCancel={onCancel} onClick={onClick}
    onClose={onNativeClose}
    onInput={(e) => { edited.current = (e.target as HTMLElement).closest("form"); setAsking(false); }}>
    <div className="side-panel-content">
      <header className="side-panel-header"><h2 id={id} className="panel-title">{title}</h2>
        <button type="button" className="side-panel-close" aria-label={t("close")} onClick={leave}><Icon name="close" size={20} /></button></header>
      {asking && !hold ? <div className="side-panel-unsaved" role="alert"><p>{t("unsaved")}</p>
        <button type="button" className="dashboard-button" onClick={() => setAsking(false)}>{t("keepEditing")}</button>
        <button type="button" className="button-danger" onClick={onClose}>{t("discard")}</button></div> : null}
      <div className="side-panel-body">{description ? <p className="panel-description">{description}</p> : null}{children}</div>
    </div>
  </dialog>;
}

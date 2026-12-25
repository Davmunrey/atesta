"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { Children, type ReactNode, useId, useSyncExternalStore } from "react";
import { ErrorMessage } from "./error-message";
import { HelpTip } from "./overlay";

export type Crumb = { label: string; href?: string };

/** `plain` renders anchors, for the public site, where each navigation is a document load (DESIGN.md "Public site"). */
export function Breadcrumbs({ crumbs, plain = false }: { crumbs: Crumb[]; plain?: boolean }) {
  const To = plain ? "a" : Link;
  const t = useTranslations("console");
  return <nav aria-label={t("breadcrumbs")} className="breadcrumbs">
    <ol>{crumbs.map((c, i) => <li key={`${c.label}-${i}`}>
      {c.href && i < crumbs.length - 1 ? <To href={c.href}>{c.label}</To> : <span aria-current={i === crumbs.length - 1 ? "page" : undefined}>{c.label}</span>}
    </li>)}</ol>
  </nav>;
}

/** Breadcrumbs and the page header every console page starts with (console-shell spec);
 *  the shell names the tab after its heading. `description` is what a
 * person must read or the page's facts; `help` explains the page and stays behind its button (less-text spec). */
export function PageHeader({ crumbs = [], title, description, help, actions }: { crumbs?: Crumb[]; title: ReactNode; description?: ReactNode; help?: ReactNode; actions?: ReactNode }) {
  return <div className="page-header">
    {crumbs.length > 0 ? <Breadcrumbs crumbs={crumbs} /> : null}
    <div className="page-header-row">
      <div className="page-header-text">
        {help ? <div className="title-with-help"><h1 className="page-title">{title}</h1><HelpTip title={String(title)}>{help}</HelpTip></div> : <h1 className="page-title">{title}</h1>}
        {description ? <div className="page-description">{description}</div> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </div>
  </div>;
}

/** A titled container; panels never nest (console-shell spec). */
export function Panel({ title, description, help, actions, children, className }: { title?: ReactNode; description?: ReactNode; help?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  const id = useId();
  return <section className={`panel${className ? ` ${className}` : ""}`} aria-labelledby={title ? id : undefined}>
    {title ? <header className="panel-header">
      <div><div className="title-with-help"><h2 id={id} className="panel-title">{title}</h2>{help ? <HelpTip title={String(title)}>{help}</HelpTip> : null}</div>{description ? <p className="panel-description">{description}</p> : null}</div>
      {actions ? <div className="panel-actions">{actions}</div> : null}
    </header> : null}
    {Children.toArray(children).length > 0 ? <div className="panel-body">{children}</div> : null}
  </section>;
}

function subscribeNetwork(changed: () => void) {
  window.addEventListener("online", changed);
  window.addEventListener("offline", changed);
  return () => { window.removeEventListener("online", changed); window.removeEventListener("offline", changed); };
}

/** A load in progress: visible text in a polite status region, never an empty one (ui-polish spec). Without
 *  a connection the read waits for it, so the text says that instead (launch-readiness spec, issue 775). */
export function Loading({ label }: { label?: string }) {
  const t = useTranslations("app");
  const online = useSyncExternalStore(subscribeNetwork, () => navigator.onLine, () => true);
  return <p className="state-loading" role="status" aria-busy="true">{online ? label ?? t("loading") : t("offline")}</p>;
}

/** A failed load: what went wrong and a way to try again (ui-polish spec). */
export function LoadError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const t = useTranslations("app");
  return <div className="state-error"><ErrorMessage error={error} />
    <button type="button" className="dashboard-button" onClick={onRetry}>{t("retry")}</button></div>;
}

/** Nothing recorded yet (ui-polish spec). */
export function Empty({ children }: { children: ReactNode }) {
  return <p className="state-empty">{children}</p>;
}

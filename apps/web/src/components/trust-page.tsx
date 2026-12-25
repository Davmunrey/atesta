"use client";

import { useSearchParams } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import type { ReactNode } from "react";
import { type PublicTrustPage, usePublicTrustPage } from "@/lib/api/trust-page";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LinkProblem } from "./public-header";
import { OutsideLink } from "./outside-link";

/** An organization's trust page (trust-page spec), opened by its address. */
export function PublicTrust() {
  const t = useTranslations("trustPage");
  const address = useSearchParams().get("id");
  const page = usePublicTrustPage(address);
  if (!address) return <LinkProblem title={t("unavailable")}>{t("missing")}</LinkProblem>;
  if (page.isPending) return <p role="status">{t("loading")}</p>;
  if (page.isError) return page.error instanceof ApiError && [404, 422].includes(page.error.status)
    ? <LinkProblem title={t("unavailable")}>{t("notFound")}</LinkProblem> : <ErrorMessage error={page.error} />;
  return <TrustContent page={page.data} />;
}

/** What the page says, the same in public and in the editor's preview. Everything typed is untrusted: shown
 *  as text, and each link with its domain in view. */
export function TrustContent({ page: p, preview = false }: { page: PublicTrustPage; preview?: boolean }) {
  const t = useTranslations("trustPage");
  const format = useFormatter();
  const day = (value: string) => format.dateTime(new Date(`${value}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" });
  const Title = preview ? "h3" : "h1";
  return <div className="trust-page">
    <Title className={preview ? "trust-name" : "page-title"}>{p.organization_name}</Title>
    <p className="text-muted">{t("lead")}</p>
    {p.intro ? <p className="action-text">{p.intro}</p> : null}
    {p.contact_email ? <p>{t("contact")} <a href={`mailto:${p.contact_email}`} className="text-link underline wrap-anywhere">{p.contact_email}</a></p> : null}
    <Section title={t("frameworks")} help={t("frameworksHelp")} preview={preview} items={p.frameworks.map((f) => <>{f.name}{f.status === "draft" ? <span className="trust-fact">{t("notValidated")}</span> : null}</>)} />
    <Section title={t("certificates")} help={t("certificatesHelp")} preview={preview} items={p.certificates.map((c) => <>
      <strong>{c.title}</strong>
      <span className="trust-fact">{t("certificate", { issuer: c.issuer, date: day(c.valid_until) })}{c.url ? <> · <OutsideLink url={c.url} label={(domain) => t("certificateLink", { domain })} /></> : null}</span></>)} />
    <Section title={t("policies")} help={t("policiesHelp")} preview={preview} items={p.policies.map((x) => <><strong>{x.title}</strong><span className="trust-fact">{t("approved", { date: day(x.approved_on) })}</span></>)} />
    <Section title={t("controls")} help={t("controlsHelp")} preview={preview} items={p.controls.map((c) => c.title_en)} />
    <footer className="trust-note"><p>{t("note", { organization: p.organization_name })}</p>
      <p>{t("updated", { date: format.dateTime(new Date(p.updated_on), { dateStyle: "long" }) })}</p></footer>
  </div>;
}

function Section({ title, help, items, preview }: { title: string; help: string; items: ReactNode[]; preview: boolean }) {
  const Heading = preview ? "h4" : "h2";
  return items.length === 0 ? null : <section className="trust-section"><Heading>{title}</Heading>
    <p className="text-sm text-muted">{help}</p>
    <ul>{items.map((item, i) => <li key={i}>{item}</li>)}</ul></section>;
}

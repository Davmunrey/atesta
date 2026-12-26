"use client";

import { useTranslations } from "next-intl";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { BrandMark } from "@atesta/ui/brand-mark";
import { FrameworkMappingTable } from "@/components/framework-mapping";
import { PageTrail } from "@/components/public/page-trail";
import { PageIndex } from "@/components/public/page-index";
import { TrySection } from "@/components/public/rehearsal-try";
import { legalEntity } from "@/content/legal-entity";
import type { FrameworkPageCatalog, Group, Item } from "@/lib/catalog/frameworks";

const POINTS = ["p1", "p2", "p3"] as const;

/** A catalog title, marked as Spanish where the official one exists only in Spanish. */
function Title({ of }: { of: Pick<Item, "title_es" | "title_en"> }) {
  return <span lang={of.title_en ? undefined : "es"}>{of.title_en ?? of.title_es}</span>;
}

/** The requirements with the evidence our own guide lists for each (A11). A console data table: it stacks on a phone. */
function EvidenceTable({ group }: { group: Group }) {
  const t = useTranslations("frameworkPages.list");
  return <div className="table-region public-table evidence-table" role="region" tabIndex={0} aria-label={group.title_en ?? group.title_es}>
    <table>
      <thead><tr>{(["code", "requirement", "evidence"] as const).map((k) => <th key={k} scope="col">{t(k)}</th>)}</tr></thead>
      <tbody>{group.items.map((r) => <tr key={r.id}>
        <th scope="row" className="lv-code">{r.label}</th>
        <td><Title of={r} /></td>
        <td data-label={t("evidence")}>{r.evidence}</td>
      </tr>)}</tbody>
    </table>
  </div>;
}

function Requirements({ group, open }: { group: Group; open: boolean }) {
  const t = useTranslations("frameworkPages.list");
  return <details className="ens-group" open={open}>
    <summary>{group.prefix ? <span className="lv-code">{group.prefix}</span> : null} <Title of={group} /><span className="ens-count">{t("count", { count: group.items.length })}</span></summary>
    {group.items.every((r) => r.evidence) ? <EvidenceTable group={group} /> : <ul className="framework-items">{group.items.map((r) => <li key={r.id}>
      {r.source ? <a href={r.source} className="lv-code">{r.label}</a> : <span className="lv-code">{r.label}</span>}<Title of={r} /></li>)}</ul>}
  </details>;
}

/** /frameworks/<slug> (landing-legal amendment A8, issue 707): one framework, what Grulla does for it and its
 *  requirements, read from its pack at build time. The same component for every framework (rule 9). */
export function FrameworkPage({ catalog }: { catalog: FrameworkPageCatalog }) {
  const t = useTranslations("frameworkPages");
  const page = useTranslations(`frameworkPages.pages.${catalog.key as "nis2"}`);
  const names = useTranslations("public.nav.names");
  const landing = useTranslations("landing");
  const name = names(catalog.key as "nis2");
  const mail = `mailto:${legalEntity.email}?subject=${encodeURIComponent(t("subject", { name }))}`;
  const tried = useTranslations("rehearsal.try");
  const requirements = t("list.title", { count: catalog.count });
  return (
    <main id="content" tabIndex={-1} className="landing framework-page">
      <section className="page-hero" aria-labelledby="framework-title">
        <div className="page-hero-copy">
          <PageTrail path={catalog.href} />
          <h1 id="framework-title" className="landing-title">{page.rich("title", { hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{page("sub")}</p>
          <div className="landing-actions"><a href={mail} className="landing-cta">{landing("requestAccess")}</a>{catalog.check ? <a href={catalog.check} className="landing-signin">{t("check")}</a> : null}<a href={catalog.source} className="landing-signin">{t("source")}</a></div>
          <p className="page-status">{t("draft")}</p>
        </div>
        <PageIndex items={[{ id: "in-atesta", label: t("how") }, { id: "rehearsal", label: t("rehearsal.title") }, ...(catalog.example ? [{ id: "try", label: tried("title") }] : []), { id: "requirements", label: requirements }, { id: "shared", label: t("shared.title") }, { id: "scope", label: t("fit.title") }]} />
      </section>

      <section id="in-atesta" className="page-band" aria-labelledby="framework-how">
        <h2 id="framework-how" className="landing-h2">{t("how")}</h2>
        <ul className="landing-steps">{POINTS.map((k) => <li key={k}>
          <h3 className="landing-step-title">{page(`${k}.title`)}</h3>
          <p className="landing-step-body">{page(`${k}.body`)}</p>
        </li>)}</ul>
      </section>

      <section id="rehearsal" className="page-band framework-split" aria-labelledby="framework-rehearsal">
        <h2 id="framework-rehearsal" className="landing-h2">{t("rehearsal.title")}</h2>
        <div className="framework-pair">
          <p className="landing-statement">{t("rehearsal.body")}</p>
          <p className="product-body">{t("rehearsal.limit")}</p>
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a document load, as in the public header */}
          <p><a href="/#how-it-works" className="landing-signin">{t("rehearsal.link")}</a></p>
        </div>
      </section>

      {catalog.example ? <TrySection /> : null}

      <section id="requirements" className="page-band" aria-labelledby="framework-list">
        <div className="page-band-copy wide-head">
          <h2 id="framework-list" className="landing-h2">{requirements}</h2>
          <p className="product-body">{t(catalog.official ? "list.official" : "list.own")}</p>
        </div>
        <div className="ens-framework">{catalog.groups.map((g, i) => <Requirements key={g.title_es} group={g} open={i === 0} />)}</div>
        {catalog.related.length > 0 ? <div className="framework-related"><p>{t("list.related")}</p>
            <ul>{catalog.related.map((r) => <li key={r.pack}><span lang="es">{r.name}</span> <span className="ens-count">{t("list.count", { count: r.count })}</span></li>)}</ul></div> : null}
      </section>

      <section id="shared" className="page-band framework-split" aria-labelledby="framework-shared">
        <div className="page-band-copy">
          <h2 id="framework-shared" className="landing-h2">{t("shared.title")}</h2>
          <p className="product-body">{t("shared.body")}</p>
        </div>
        <FrameworkMappingTable mapping={catalog.mapping} />
      </section>

      <section id="scope" className="page-band framework-split" aria-labelledby="framework-fit">
        <h2 id="framework-fit" className="landing-h2">{t("fit.title")}</h2>
        <dl className="sec-rules">{(["scope", "limits"] as const).map((k) => <div key={k}><dt>{t(`fit.${k}`)}</dt><dd>{catalog[k]}</dd></div>)}</dl>
      </section>

      <section className="landing-close" aria-labelledby="framework-close">
        <BrandMark className="landing-close-seal" />
        <h2 id="framework-close" className="landing-close-title">{t("close", { name })}</h2>
        <a href={mail} className="landing-cta landing-cta-ink">{landing("requestAccess")}</a>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}

"use client";

import { useTranslations } from "next-intl";
import { BrandMark } from "@atesta/ui/brand-mark";
import { AssistantLauncher } from "@/components/assistant/launcher";
import { FrameworkMappingTable } from "@/components/framework-mapping";
import { PageTrail } from "@/components/public/page-trail";
import { CHECKS } from "@/components/public/site-map";
import { legalEntity } from "@/content/legal-entity";
import type { ComparisonCatalog } from "@/lib/catalog/frameworks";

/** Where a reader starts, by what they are being asked for. */
const START = ["iso27001", "soc2", "ens", "law"] as const;

/** /frameworks (landing-legal amendment A11): the frameworks of the public site side by side, in the order of
 *  `content/frameworks.json`. What it says of each is content; the count and the source come from its pack. */
export function ComparePage({ catalog }: { catalog: ComparisonCatalog }) {
  const t = useTranslations("compare");
  const names = useTranslations("public.nav.names");
  const nav = useTranslations("public.nav");
  const landing = useTranslations("landing");
  const mail = `mailto:${legalEntity.email}?subject=${encodeURIComponent(landing("mail.subject"))}`;
  return (
    <main id="content" tabIndex={-1} className="landing compare-page">
      <section className="page-hero page-hero-wide" aria-labelledby="compare-title">
        <PageTrail path="/frameworks" />
        <div className="page-hero-copy wide-head">
          <h1 id="compare-title" className="landing-title">{t.rich("title", { hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{t("sub")}</p>
        </div>
        <div className="table-region public-table compare-table" role="region" tabIndex={0} aria-label={t("table.caption")}>
          <table>
            <thead><tr>{(["framework", "who", "checks", "ends", "size"] as const).map((k) => <th key={k} scope="col">{t(`table.${k}`)}</th>)}</tr></thead>
            <tbody>{catalog.frameworks.map((f) => {
              const key = f.key as "nis2";
              return <tr key={key}>
                <th scope="row"><a href={f.href}>{names(key)}</a></th>
                {(["who", "checks", "ends"] as const).map((k) => <td key={k} data-label={t(`table.${k}`)}>{t(`rows.${key}.${k}`)}</td>)}
                <td data-label={t("table.size")}>{t("table.count", { count: f.count })}<a href={f.source} className="compare-source">{t("table.source")}</a></td>
              </tr>;
            })}</tbody>
          </table>
          <p className="text-sm text-muted">{t("table.note")}</p>
        </div>
      </section>

      <section className="page-band" aria-labelledby="compare-start">
        <h2 id="compare-start" className="landing-h2">{t("start.title")}</h2>
        <ul className="landing-steps compare-start">{START.map((key) => <li key={key}>
          <h3 className="landing-step-title">{t(`start.${key}.when`)}</h3>
          <p className="landing-step-body">{t(`start.${key}.do`)}</p>
          {key === "ens" ? <p><a href="/ens-check" className="landing-signin">{nav("diagnosis")}</a></p>
            : CHECKS.filter((c) => c.key === key).map((c) => <p key={c.href}><a href={c.href} className="landing-signin">{nav("selfCheck", { name: names(c.key) })}</a></p>)}
        </li>)}</ul>
      </section>

      <section className="page-band framework-split" aria-labelledby="compare-shared">
        <div className="page-band-copy">
          <h2 id="compare-shared" className="landing-h2">{t("shared.title")}</h2>
          <p className="product-body">{t("shared.body")}</p>
        </div>
        <FrameworkMappingTable mapping={catalog.mapping} />
      </section>

      <section className="landing-close" aria-labelledby="compare-close">
        <BrandMark className="landing-close-seal" />
        <h2 id="compare-close" className="landing-close-title">{t("close")}</h2>
        <a href={mail} className="landing-cta landing-cta-ink">{landing("requestAccess")}</a>
      </section>
      <AssistantLauncher surface="landing" />
    </main>
  );
}

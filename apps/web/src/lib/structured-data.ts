import { legalEntity } from "@/content/legal-entity";
import messages from "../../messages/en.json";
import { ORIGIN, trailTo } from "./site";

const json = (data: object) => JSON.stringify({ "@context": "https://schema.org", ...data }).replaceAll("<", "\\u003c");

/** The breadcrumb the page shows, for a search engine (landing-legal amendment A11). */
export function breadcrumbData(path: string): string {
  const { crumbs } = messages.public;
  const steps = [{ name: crumbs.home, path: "/" }, ...trailTo(path).map((p) => ({ name: crumbs[p.key as "ens"], path: p.path }))];
  return json({ "@type": "BreadcrumbList", itemListElement: steps.map((s, i) => ({ "@type": "ListItem", position: i + 1, name: s.name, item: `${ORIGIN}${s.path}` })) });
}

/** What a search engine reads about Atesta on the home page (launch-readiness spec, issue 776): the texts the page already shows, and
 *  no price, rating or customer. `<` is escaped so that no text can close the script it travels in. Only for server files. */
export function homeStructuredData(): string {
  const name = messages.brand.name;
  const { description } = messages.meta.home;
  const publisher = { "@id": `${ORIGIN}/#organization` };
  return json({
    "@graph": [
      { "@type": "Organization", ...publisher, name, url: `${ORIGIN}/`, email: legalEntity.email },
      { "@type": "WebSite", "@id": `${ORIGIN}/#website`, name, url: `${ORIGIN}/`, inLanguage: "en", publisher },
      { "@type": "SoftwareApplication", name, url: `${ORIGIN}/product`, description, applicationCategory: "BusinessApplication", operatingSystem: "Web", publisher },
    ],
  });
}

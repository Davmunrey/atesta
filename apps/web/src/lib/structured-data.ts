import { legalEntity } from "@/content/legal-entity";
import messages from "../../messages/en.json";
import { ORIGIN } from "./site";

/** What a search engine reads about Atesta on the home page (launch-readiness spec, issue 776): the texts the page already shows, and
 *  no price, rating or customer. `<` is escaped so that no text can close the script it travels in. Only for server files. */
export function homeStructuredData(): string {
  const name = messages.brand.name;
  const { description } = messages.meta.home;
  const publisher = { "@id": `${ORIGIN}/#organization` };
  return JSON.stringify({
    "@context": "https://schema.org",
    "@graph": [
      { "@type": "Organization", ...publisher, name, url: `${ORIGIN}/`, email: legalEntity.email },
      { "@type": "WebSite", "@id": `${ORIGIN}/#website`, name, url: `${ORIGIN}/`, inLanguage: "en", publisher },
      { "@type": "SoftwareApplication", name, url: `${ORIGIN}/product`, description, applicationCategory: "BusinessApplication", operatingSystem: "Web", publisher },
    ],
  }).replaceAll("<", "\\u003c");
}

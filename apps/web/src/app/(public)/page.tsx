import { LandingPage } from "@/components/landing/landing-page";
import { loadHome } from "@/lib/catalog/frameworks";
import { pageMetadata } from "@/lib/page-metadata";
import { homeStructuredData } from "@/lib/structured-data";

export const metadata = pageMetadata("/");

/** The home is rendered at build time: its requirements come from the catalog packs. */
export default function Landing() {
  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: homeStructuredData() }} />
    <LandingPage catalog={loadHome()} />
  </>;
}

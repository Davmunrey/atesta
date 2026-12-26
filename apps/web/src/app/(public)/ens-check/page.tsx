import { DiagnosisPage } from "@/components/public/diagnosis-page";
import { loadEnsCatalog } from "@/lib/catalog/ens";
import { pageMetadata } from "@/lib/page-metadata";
import { breadcrumbData } from "@/lib/structured-data";

export const metadata = pageMetadata("/ens-check");

/** The measures come from the catalog pack at build time, as on /ens. */
export default function Diagnostico() {
  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: breadcrumbData("/ens-check") }} />
    <DiagnosisPage catalog={loadEnsCatalog()} />
  </>;
}

import { DiagnosisPage } from "@/components/public/diagnosis-page";
import { loadEnsCatalog } from "@/lib/catalog/ens";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/diagnostico");

/** The measures come from the catalog pack at build time, as on /ens. */
export default function Diagnostico() {
  return <DiagnosisPage catalog={loadEnsCatalog()} />;
}

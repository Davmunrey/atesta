import { DiagnosisPage } from "@/components/public/diagnosis-page";
import { loadEnsCatalog } from "@/lib/catalog/ens";

/** The measures come from the catalog pack at build time, as on /ens. */
export default function Diagnostico() {
  return <DiagnosisPage catalog={loadEnsCatalog()} />;
}

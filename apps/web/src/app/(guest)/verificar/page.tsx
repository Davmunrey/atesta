import { PageTitle } from "@/components/public/page-title";
import { VerifyCopy } from "@/components/public/verify-copy";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/verificar");

export default function VerificarPage() {
  return <main id="content" tabIndex={-1} className="policy-page"><PageTitle /><VerifyCopy /></main>;
}

import { ServiceStatus } from "@/components/public/service-status";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/estado");

export default function EstadoPage() {
  return <main id="content" tabIndex={-1} className="policy-page"><ServiceStatus /></main>;
}

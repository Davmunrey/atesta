import { AuditorsPage } from "@/components/public/auditors-page";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/auditores");

export default function Auditores() {
  return <AuditorsPage />;
}

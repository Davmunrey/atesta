import { RehearsalPage } from "@/components/public/rehearsal-page";
import { loadHome } from "@/lib/catalog/frameworks";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/audit-rehearsal");

export default function Simulacro() {
  return <RehearsalPage catalog={loadHome()} />;
}

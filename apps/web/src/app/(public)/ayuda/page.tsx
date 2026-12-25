import { HelpPage } from "@/components/public/help-page";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/ayuda");

export default function Ayuda() {
  return <HelpPage />;
}

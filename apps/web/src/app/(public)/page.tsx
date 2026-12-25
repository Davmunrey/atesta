import { LandingPage } from "@/components/landing/landing-page";
import { loadHome } from "@/lib/catalog/frameworks";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/");

/** The home is rendered at build time: its requirements come from the catalog packs. */
export default function Landing() {
  return <LandingPage catalog={loadHome()} />;
}

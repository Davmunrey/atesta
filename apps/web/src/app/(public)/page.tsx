import { LandingPage } from "@/components/landing/landing-page";
import { loadHome } from "@/lib/catalog/frameworks";

/** The home is rendered at build time: its requirements come from the catalog packs. */
export default function Landing() {
  return <LandingPage catalog={loadHome()} />;
}

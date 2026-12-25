import { EnsPage } from "@/components/public/ens-page";
import { loadEnsCatalog } from "@/lib/catalog/ens";
import { loadEnsStory } from "@/lib/catalog/ens-story";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/ens");

/** /ens is rendered at build time: the measures come from the catalog pack, not from the client. */
export default function Ens() {
  return <EnsPage catalog={loadEnsCatalog()} story={loadEnsStory()} />;
}

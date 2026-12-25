import { ProductoPage } from "@/components/public/producto-page";
import { loadEnsStory } from "@/lib/catalog/ens-story";

/** /producto is rendered at build time: its measure sheet reads the catalog pack, like the landing. */
export default function Producto() {
  return <ProductoPage measure={loadEnsStory().measure} />;
}

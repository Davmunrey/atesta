import { ProductPage } from "@/components/public/product-page";
import { loadEnsStory } from "@/lib/catalog/ens-story";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/product");

/** /product is rendered at build time: its measure sheet reads the catalog pack, like the landing. */
export default function Producto() {
  return <ProductPage measure={loadEnsStory().measure} />;
}

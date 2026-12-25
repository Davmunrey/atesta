import { ComparePage } from "@/components/public/compare-page";
import { loadComparison } from "@/lib/catalog/frameworks";
import { pageMetadata } from "@/lib/page-metadata";
import { breadcrumbData } from "@/lib/structured-data";

export const metadata = pageMetadata("/frameworks");

export default function Frameworks() {
  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: breadcrumbData("/frameworks") }} />
    <ComparePage catalog={loadComparison()} />
  </>;
}

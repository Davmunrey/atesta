import { SelfCheckPage } from "@/components/public/self-check-page";
import { checkSlugs, loadSelfCheck } from "@/lib/catalog/frameworks";
import { pageMetadata } from "@/lib/page-metadata";
import { breadcrumbData } from "@/lib/structured-data";

/** The self-check of each framework that lists its questions in `content/frameworks.json` (A10). */
export const dynamicParams = false;
export const generateStaticParams = () => checkSlugs().map((slug) => ({ slug }));

export const generateMetadata = async ({ params }: { params: Promise<{ slug: string }> }) => pageMetadata(`/frameworks/${(await params).slug}/self-check`);

export default async function SelfCheck({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: breadcrumbData(`/frameworks/${slug}/self-check`) }} />
    <SelfCheckPage check={loadSelfCheck(slug)} />
  </>;
}

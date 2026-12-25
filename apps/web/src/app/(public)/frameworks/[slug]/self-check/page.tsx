import { SelfCheckPage } from "@/components/public/self-check-page";
import { checkSlugs, loadSelfCheck } from "@/lib/catalog/frameworks";
import { pageMetadata } from "@/lib/page-metadata";

/** The self-check of each framework that lists its questions in `content/frameworks.json` (A10). */
export const dynamicParams = false;
export const generateStaticParams = () => checkSlugs().map((slug) => ({ slug }));

export const generateMetadata = async ({ params }: { params: Promise<{ slug: string }> }) => pageMetadata(`/frameworks/${(await params).slug}/self-check`);

export default async function SelfCheck({ params }: { params: Promise<{ slug: string }> }) {
  return <SelfCheckPage check={loadSelfCheck((await params).slug)} />;
}

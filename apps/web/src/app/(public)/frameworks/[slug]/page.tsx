import { FrameworkPage } from "@/components/public/framework-page";
import { frameworkSlugs, loadFrameworkPage } from "@/lib/catalog/frameworks";
import { pageMetadata } from "@/lib/page-metadata";

/** One page for each framework in `content/frameworks.json`, rendered at build time from its pack. */
export const dynamicParams = false;
export const generateStaticParams = () => frameworkSlugs().map((slug) => ({ slug }));

export const generateMetadata = async ({ params }: { params: Promise<{ slug: string }> }) => pageMetadata(`/frameworks/${(await params).slug}`);

export default async function Framework({ params }: { params: Promise<{ slug: string }> }) {
  return <FrameworkPage catalog={loadFrameworkPage((await params).slug)} />;
}

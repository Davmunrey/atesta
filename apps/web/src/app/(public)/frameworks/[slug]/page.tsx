import { FrameworkPage } from "@/components/public/framework-page";
import { frameworkSlugs, loadFrameworkPage } from "@/lib/catalog/frameworks";
import { pageMetadata } from "@/lib/page-metadata";
import { breadcrumbData } from "@/lib/structured-data";

/** One page for each framework in `content/frameworks.json`, rendered at build time from its pack. */
export const dynamicParams = false;
export const generateStaticParams = () => frameworkSlugs().map((slug) => ({ slug }));

export const generateMetadata = async ({ params }: { params: Promise<{ slug: string }> }) => pageMetadata(`/frameworks/${(await params).slug}`);

export default async function Framework({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: breadcrumbData(`/frameworks/${slug}`) }} />
    <FrameworkPage catalog={loadFrameworkPage(slug)} />
  </>;
}

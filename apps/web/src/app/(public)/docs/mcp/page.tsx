import { McpGuide } from "@/components/mcp-guide";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/docs/mcp");

export default function McpGuidePage() {
  return <McpGuide />;
}

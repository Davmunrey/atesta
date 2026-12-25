import type { ReactNode } from "react";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/terms");

export default function TermsLayout({ children }: { children: ReactNode }) {
  return children;
}

import type { ReactNode } from "react";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/aviso-legal");

export default function AvisoLegalLayout({ children }: { children: ReactNode }) {
  return children;
}

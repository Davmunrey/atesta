import type { ReactNode } from "react";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/consultoras");

export default function ConsultorasLayout({ children }: { children: ReactNode }) {
  return children;
}

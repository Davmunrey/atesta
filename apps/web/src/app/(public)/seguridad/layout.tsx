import type { ReactNode } from "react";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/seguridad");

export default function SeguridadLayout({ children }: { children: ReactNode }) {
  return children;
}

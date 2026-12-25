import type { ReactNode } from "react";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/privacidad");

export default function PrivacidadLayout({ children }: { children: ReactNode }) {
  return children;
}

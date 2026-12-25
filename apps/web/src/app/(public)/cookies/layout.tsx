import type { ReactNode } from "react";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/cookies");

export default function CookiesLayout({ children }: { children: ReactNode }) {
  return children;
}

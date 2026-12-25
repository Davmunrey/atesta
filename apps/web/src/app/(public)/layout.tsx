import type { ReactNode } from "react";
import "@/styles/page-transition.css";
import { PublicHeader } from "@/components/public-header";
import { PageTitle } from "@/components/public/page-title";
import { PublicFooter } from "@/components/public/public-footer";

export default function PublicLayout({ children }: { children: ReactNode }) {
  return (
    <div className="public-surface flex min-h-dvh flex-col bg-bg text-fg">
      <PageTitle />
      <PublicHeader />
      {children}
      <PublicFooter />
    </div>
  );
}

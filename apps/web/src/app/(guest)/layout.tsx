import type { ReactNode } from "react";
import { GuestHeader } from "@/components/guest-header";
import { SiteFooter } from "@/components/site-footer";

/** Pages opened from a link by someone who is not a customer: no menu and nothing to buy. */
export default function GuestLayout({ children }: { children: ReactNode }) {
  return (
    <div className="public-surface flex min-h-dvh flex-col bg-bg text-fg">
      <GuestHeader />
      {children}
      <SiteFooter />
    </div>
  );
}

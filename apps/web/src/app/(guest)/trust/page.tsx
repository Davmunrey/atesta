import type { Metadata } from "next";
import { Suspense } from "react";
import { PublicCard } from "@/components/public/public-card";
import { PublicTrust } from "@/components/trust-page";

// The organization decides who gets the address: no search engine lists it (trust-page spec).
export const metadata: Metadata = { robots: { index: false } };

export default function TrustPage() {
  return (
    <main id="content" tabIndex={-1} className="public-card-page">
      <PublicCard><Suspense><PublicTrust /></Suspense></PublicCard>
    </main>
  );
}

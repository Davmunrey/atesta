import type { Metadata } from "next";
import { PublicCard } from "@/components/public/public-card";
import { EvidenceAnswer } from "@/components/evidence-answer";

// The token lives in the fragment, which browsers never send; no referrer leaves this page either.
export const metadata: Metadata = { referrer: "no-referrer", robots: { index: false } };

export default function EvidencePage() {
  return (
    <main id="content" tabIndex={-1} className="public-card-page">
      <PublicCard><EvidenceAnswer /></PublicCard>
    </main>
  );
}

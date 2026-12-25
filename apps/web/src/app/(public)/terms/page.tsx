"use client";

import { LegalDraft } from "@/components/legal-draft";

/** Terms of service (launch-readiness spec, issue 785). Draft: it states what the product does today, and what the owner or a lawyer decides is pending. */
export default function Terms() {
  return <LegalDraft page="terms" clauses={[
    { id: "parties", fields: ["name", "nif", "address", "email"] },
    { id: "service" }, { id: "accounts" }, { id: "use" }, { id: "access" }, { id: "data" }, { id: "trial" },
    { id: "availability" }, { id: "liability" }, { id: "ending" }, { id: "changes" }, { id: "law" },
  ]} />;
}

import type { Metadata } from "next";
import { Suspense } from "react";
import { PublicCard } from "@/components/public/public-card";
import { SignIn } from "@/components/sign-in";

export const metadata: Metadata = { robots: { index: false } };

export default function SignInPage() {
  return (
    <main id="content" tabIndex={-1} className="public-card-page">
      <PublicCard><Suspense><SignIn /></Suspense></PublicCard>
    </main>
  );
}

import type { Metadata } from "next";
import type { ReactNode } from "react";
import { fontVariables } from "@atesta/ui/fonts";
import { LANGUAGE } from "@atesta/ui/i18n/locale";
import messages from "../../messages/en.json";
import "./globals.css";
import { Providers } from "./providers";
import { ORIGIN } from "@/lib/site";

export const metadata: Metadata = { metadataBase: new URL(ORIGIN), title: messages.brand.name };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang={LANGUAGE} className={fontVariables}>
      <body className="min-h-dvh bg-bg font-sans text-fg antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}

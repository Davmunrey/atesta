"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { I18nProvider } from "@atesta/ui/i18n/provider";
import { type ReactNode, useState } from "react";
import { OFFLINE_FAILS, retryQuery } from "@atesta/ui/api-error";
import messages from "../../messages/en.json";

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: retryQuery }, mutations: OFFLINE_FAILS } }));
  return (
    <QueryClientProvider client={client}>
      <I18nProvider messages={messages}>{children}</I18nProvider>
    </QueryClientProvider>
  );
}

"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { reportPageFault } from "@/lib/api/page-faults";
import { PageHeader } from "@atesta/ui/page-frame";

/** A console page that broke (launch-readiness spec, issue 772). The menu stays, and the team is told. */
export default function ConsoleError({ error, retry }: { error: unknown; retry: () => void }) {
  const t = useTranslations("broken");
  const client = useQueryClient();
  // The answer that broke the page is asked for again, not read back from memory. The menu's stay: they are in use.
  const again = () => { client.removeQueries({ type: "inactive" }); retry(); };
  const route = usePathname();
  useEffect(() => reportPageFault(error, route), [error, route]);
  return <>
    <PageHeader title={t("title")} description={<p role="alert">{t("console")}</p>} />
    <p className="flex flex-wrap items-center gap-4"><button type="button" className="button-primary" onClick={again}>{t("retry")}</button>
      <Link href="/app" className="text-link underline">{t("organizations")}</Link></p>
  </>;
}

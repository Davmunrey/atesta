"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { PageHeader } from "@atesta/ui/page-frame";

/** A page of the portal that broke (launch-readiness spec, issue 772). The menu stays. */
export default function PortalError({ retry }: { error: unknown; retry: () => void }) {
  const t = useTranslations("portal.broken");
  const client = useQueryClient();
  // The answer that broke the page is asked for again, not read back from memory. The menu's stay: they are in use.
  const again = () => { client.removeQueries({ type: "inactive" }); retry(); };
  return <>
    <PageHeader title={t("title")} description={<p role="alert">{t("body")}</p>} />
    <p className="flex flex-wrap items-center gap-4"><button type="button" className="button-primary" onClick={again}>{t("retry")}</button>
      <Link href="/" className="text-link underline">{t("back")}</Link></p>
  </>;
}

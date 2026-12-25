"use client";

import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { SITE } from "@/lib/site";

/** The browser's title in the language chosen (A9): the exported page carries the Spanish one. */
export function PageTitle() {
  const t = useTranslations("meta");
  const path = usePathname().replace(/(.)\/$/, "$1");
  const page = SITE.find((p) => p.path === path);
  const title = page ? t(`${page.key}.title`) : null;
  useEffect(() => { if (title) document.title = title; }, [title]);
  return null;
}

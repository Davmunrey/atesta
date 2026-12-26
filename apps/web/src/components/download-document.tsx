"use client";

import { useTranslations } from "next-intl";
import { useId, useState } from "react";
import { useBrand } from "@/lib/api/brand";
import { outgoing } from "./outgoing";
import { type DocumentFile, fileName, type Format, FORMATS, saveDocument } from "@/lib/document";

/** Saves the document on screen in the chosen format (document-downloads spec). Its cover names who
 *  helped to prepare it (consultancy-brand spec), so nothing is saved until that is known. */
export function DownloadDocument({ orgId, describe, waiting = false }: { orgId: string; describe: () => DocumentFile; waiting?: boolean }) {
  const t = useTranslations("download");
  const brand = useBrand(orgId).data;
  const [format, setFormat] = useState<Format>("docx");
  const [saved, setSaved] = useState("");
  const id = useId();
  const save = () => {
    const plain = describe();
    const document = brand ? { ...plain, subtitle: [plain.subtitle, `${outgoing(plain.lang)("consultancyBrand.preparedWith")} ${brand.name}`, brand.contact].filter(Boolean).join(" · ") } : plain;
    saveDocument(document, format);
    setSaved(fileName(document, format));
  };
  return <div className="download-document" role="group" aria-label={t("action")}>
    <label htmlFor={id} className="sr-only">{t("format")}</label>
    <select id={id} value={format} onChange={(e) => setFormat(e.target.value as Format)}>
      {FORMATS.map((f) => <option key={f} value={f}>{t(`formats.${f}`)}</option>)}
    </select>
    <button type="button" className="dashboard-button" onClick={save} disabled={waiting || brand === undefined}>{t("action")}</button>
    <span role="status" className="sr-only">{saved ? t("saved", { name: saved }) : ""}</span>
  </div>;
}

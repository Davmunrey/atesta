"use client";

import { useTranslations } from "next-intl";
import { useId, useState } from "react";
import { type DocumentFile, fileName, type Format, FORMATS, saveDocument } from "@/lib/document";

/** Saves the document on screen in the chosen format (document-downloads spec). */
export function DownloadDocument({ describe }: { describe: () => DocumentFile }) {
  const t = useTranslations("download");
  const [format, setFormat] = useState<Format>("docx");
  const [saved, setSaved] = useState("");
  const id = useId();
  const save = () => {
    const document = describe();
    saveDocument(document, format);
    setSaved(fileName(document, format));
  };
  return <div className="download-document" role="group" aria-label={t("action")}>
    <label htmlFor={id} className="sr-only">{t("format")}</label>
    <select id={id} value={format} onChange={(e) => setFormat(e.target.value as Format)}>
      {FORMATS.map((f) => <option key={f} value={f}>{t(`formats.${f}`)}</option>)}
    </select>
    <button type="button" className="dashboard-button" onClick={save}>{t("action")}</button>
    <span role="status" className="sr-only">{saved ? t("saved", { name: saved }) : ""}</span>
  </div>;
}

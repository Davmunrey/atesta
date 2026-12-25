"use client";

import { useMessages, useTranslations } from "next-intl";
import { useEffect } from "react";
import { ApiError, NetworkError, messageKey, rememberShown } from "./api-error";

export function ErrorMessage({ error }: { error: unknown }) {
  const t = useTranslations();
  const messages = useMessages();
  useEffect(() => rememberShown(error), [error]);
  const code = error instanceof ApiError ? error.code : null;
  return (
    <p role="alert" className="rounded-md border border-danger px-3 py-2 text-danger">
      {t(error instanceof NetworkError ? (error.unconfirmed ? "errors.unconfirmed" : "errors.network") : messageKey(code, messages))}
    </p>
  );
}

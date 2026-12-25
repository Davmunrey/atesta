"use client";

import { useTranslations } from "next-intl";
import { forgetOnSignOut, keepDraftsOf } from "@/lib/measure-draft";
import { type ReactNode, createContext, use, useEffect } from "react";
import { ApiError } from "@atesta/ui/api-error";
import { useMeQuery } from "@/lib/api/hooks";
import type { components } from "@/lib/api/schema";
import { LOGOUT_URL, loginUrl } from "@atesta/ui/auth";
import { keepChatLink } from "@/lib/chat-return";
import { goTo } from "@/lib/navigation";
import { useTypefaceReady } from "@/lib/typeface";
import { ErrorMessage } from "@atesta/ui/error-message";

type Me = components["schemas"]["MeOut"];
const MeContext = createContext<Me | null>(null);

export function useMe(): Me {
  const me = use(MeContext);
  if (me === null) throw new Error("useMe outside AuthGate");
  return me;
}

/** GET /api/v1/me decides signed-in state (web-shell spec); 401 goes to sign-in and back. */
export function AuthGate({ children }: { children: ReactNode }) {
  const t = useTranslations("app");
  const me = useMeQuery();
  const typeface = useTypefaceReady();
  const signedOut = me.error instanceof ApiError && me.error.status === 401;

  useEffect(() => {
    if (signedOut) {
      keepChatLink(); // the way back from sign-in has no fragment
      goTo(loginUrl(window.location.pathname + window.location.search));
    }
  }, [signedOut]);

  const userId = me.data?.id;
  useEffect(() => { if (userId) keepDraftsOf(userId); }, [userId]);
  useEffect(forgetOnSignOut, []);

  if (me.data && typeface) return <MeContext value={me.data}>{children}</MeContext>;
  if (me.error && !signedOut) return <>
    <ErrorMessage error={me.error} />
    {me.error instanceof ApiError && me.error.code === "identity.account_deleted" ? <p><a href={LOGOUT_URL} className="text-link underline">{t("signOut")}</a></p> : null}
  </>;
  return <p role="status">{t("loading")}</p>;
}

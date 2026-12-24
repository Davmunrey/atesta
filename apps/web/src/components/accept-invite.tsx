"use client";

import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { isLocale } from "@atesta/ui/i18n/locale";
import { ApiError } from "@atesta/ui/api-error";
import { useAcceptInvitation, useInvitationPreview, useMeQuery } from "@/lib/api/hooks";
import { loginUrl } from "@atesta/ui/auth";
import { captureInviteToken, forgetInviteToken } from "@/lib/invite";
import { goTo } from "@/lib/navigation";
import { orgHome } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError } from "@atesta/ui/page-frame";
import { LinkProblem } from "./public-header";

// A different account might still accept these; anything else means the token is spent.
const RETRYABLE = new Set(["identity.email_mismatch", "identity.email_unverified", "auth.invalid_token"]);

export function AcceptInvite() {
  const t = useTranslations("invite");
  const roles = useTranslations("roles");
  const format = useFormatter();
  const locale = useLocale();
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const me = useMeQuery();
  const accept = useAcceptInvitation();
  const signedOut = me.error instanceof ApiError && me.error.status === 401;

  // Browser-only state (fragment, sessionStorage), read once after hydration.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setToken(captureInviteToken()), []);

  useEffect(() => {
    if (token && signedOut) goTo(loginUrl(isLocale(locale) ? locale : "es", "/invite"));
  }, [token, signedOut, locale]);

  const preview = useInvitationPreview(token, me.isSuccess && !accept.isSuccess);
  const spent = preview.error instanceof ApiError && !(preview.error.code !== null && RETRYABLE.has(preview.error.code)) && [404, 409, 410].includes(preview.error.status);
  useEffect(() => { if (spent) forgetInviteToken(); }, [spent]);

  function onAccept(value: string) {
    accept.mutate(value, {
      onSuccess: (result) => {
        forgetInviteToken();
        goTo(orgHome(result.organization_id));
      },
      onError: (error) => {
        if (!(error instanceof ApiError && error.code !== null && RETRYABLE.has(error.code))) forgetInviteToken();
      },
    });
  }

  if (token === null) return <LinkProblem title={t("unavailable")}>{t("missing")}</LinkProblem>;
  if (token === undefined || me.isPending || signedOut) return <p role="status">{t("loading")}</p>;
  if (me.isError) return <ErrorMessage error={me.error} />;
  if (preview.isPending) return <p role="status">{t("loading")}</p>;
  // The link may still be good: a failure of the network or the server says nothing about it.
  if (preview.isError && !(preview.error instanceof ApiError && preview.error.status < 500 && preview.error.status !== 429))
    return <LoadError error={preview.error} onRetry={() => void preview.refetch()} />;
  if (preview.isError) return <section className="flex flex-col gap-4">
    <h1 className="page-title">{t("unavailable")}</h1>
    <p className="text-muted">{t("signedInAs", { email: me.data.email })}</p>
    <ErrorMessage error={preview.error} />
  </section>;
  const offer = preview.data;
  return (
    <section className="flex flex-col gap-4">
      <h1 className="page-title">{t("title", { organization: offer.organization_name })}</h1>
      <dl className="invite-offer">
        <div><dt>{t("invitedBy")}</dt><dd>{offer.invited_by}</dd></div>
        <div><dt>{t("role")}</dt><dd>{roles(offer.role)}<span className="block text-sm text-muted">{t(`can.${offer.role}`)}</span></dd></div>
        {offer.access_expires_on ? <div><dt>{t("until")}</dt><dd>{format.dateTime(new Date(`${offer.access_expires_on}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" })}</dd></div> : null}
      </dl>
      <p className="text-muted">{t("signedInAs", { email: me.data.email })}</p>
      {accept.isError ? <ErrorMessage error={accept.error} /> : null}
      <button
        type="button"
        disabled={accept.isPending}
        onClick={() => onAccept(token)}
        className="self-start rounded-md bg-primary px-4 py-2 font-medium text-primary-fg"
      >
        {t("accept")}
      </button>
    </section>
  );
}

"use client";

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { isLocale } from "@atesta/ui/i18n/locale";
import { ApiError } from "@atesta/ui/api-error";
import { useAcceptInvitation, useInvitationLink, useInvitationPreview, useMeQuery } from "@/lib/api/hooks";
import { loginUrl } from "@atesta/ui/auth";
import { captureInviteToken, forgetInviteToken } from "@/lib/invite";
import { goTo } from "@/lib/navigation";
import { orgHome } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError } from "@atesta/ui/page-frame";
import { OfferDetails } from "./invite-offer";
import { NameField, useNameFirst } from "./person-name";
import { LinkProblem } from "./public-header";

// A different account might still accept these; anything else means the token is spent.
const RETRYABLE = new Set(["identity.email_mismatch", "identity.email_unverified", "auth.invalid_token"]);

export function AcceptInvite() {
  const t = useTranslations("invite");
  const locale = useLocale();
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const me = useMeQuery();
  const accept = useAcceptInvitation();
  const first = useNameFirst();
  const signedOut = me.error instanceof ApiError && me.error.status === 401;

  // Browser-only state (fragment, sessionStorage), read once after hydration.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setToken(captureInviteToken()), []);

  const preview = useInvitationPreview(token, me.isSuccess && !accept.isSuccess);
  const link = useInvitationLink(token, signedOut); // who invites and to what, before signing in
  const deadLink = link.error instanceof ApiError && [404, 410].includes(link.error.status);
  const spent = deadLink || preview.error instanceof ApiError && !(preview.error.code !== null && RETRYABLE.has(preview.error.code)) && [404, 409, 410].includes(preview.error.status);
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
  if (deadLink) return <LinkProblem title={t("unavailable")}>{t("missing")}</LinkProblem>;
  if (token === undefined || me.isPending || (signedOut && link.isPending)) return <p role="status">{t("loading")}</p>;
  if (signedOut) return <section className="flex flex-col gap-4">
    <h1 className="page-title">{link.data ? t("title", { organization: link.data.organization_name }) : t("signInTitle")}</h1>
    {link.data ? <><OfferDetails offer={link.data} /><p>{t("signInWith", { email: link.data.sent_to })}</p></> : <p>{t("signInHelp")}</p>}
    <a className="button-primary self-start" href={loginUrl(isLocale(locale) ? locale : "es", "/invite")}>{t("signIn")}</a>
  </section>;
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
  const failure = first.error ?? accept.error;
  return (
    <section className="flex flex-col gap-4">
      <h1 className="page-title">{t("title", { organization: offer.organization_name })}</h1>
      <OfferDetails offer={offer} />
      <p className="text-muted">{t("signedInAs", { email: me.data.email })}</p>
      <form className="register-form" onSubmit={(e) => { e.preventDefault(); first.then(e.currentTarget, () => onAccept(token)); }}>
        {me.data.display_name ? null : <NameField />}
        {failure ? <ErrorMessage error={failure} /> : null}
        <button type="submit" disabled={first.isPending || accept.isPending} className="button-primary justify-self-start">{t("accept")}</button>
      </form>
    </section>
  );
}

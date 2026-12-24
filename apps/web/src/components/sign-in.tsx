"use client";

import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { loginUrl } from "@atesta/ui/auth";
import { ErrorMessage } from "@atesta/ui/error-message";
import { isLocale } from "@atesta/ui/i18n/locale";
import { useSignInProviders } from "@/lib/api/hooks";

const REFUSALS = ["cancelled", "mfa_required", "email_unverified", "work_account_required", "unavailable", "failed"] as const;
const COMPANIES = ["microsoft", "google"] as const;

/** The choice of how to sign in (company-sign-in spec). Each option is a link: the API's BFF does
 * the rest. A refused sign-in comes back here with a code of ours. */
export function SignIn() {
  const t = useTranslations("signIn");
  const locale = useLocale();
  const params = useSearchParams();
  const providers = useSignInProviders();
  const code = params.get("error");
  const refusal = code === null ? null : (REFUSALS.find((known) => known === code) ?? "failed");
  const href = (via: string) =>
    `${loginUrl(isLocale(locale) ? locale : "es", params.get("return_to") ?? "/app")}&via=${via}`;

  return <section className="grid gap-4">
    <h1 className="page-title">{t("title")}</h1>
    {refusal ? <p role="alert">{t(`refused.${refusal}`)}</p> : null}
    {providers.isPending ? <p role="status">{t("loading")}</p> : <>
      <ul className="sign-in-options">
        {COMPANIES.filter((name) => providers.data?.[name]).map((name) => <li key={name}>
          <a href={href(name)} className="dashboard-button action-link">
            {/* eslint-disable-next-line @next/next/no-img-element -- a static export has no image optimizer */}
            <img src={`/sign-in/${name}.svg`} alt="" width={20} height={20} />{t(name)}</a></li>)}
        <li><a href={href("email")} className="dashboard-button action-link">{t("email")}</a></li>
      </ul>
      {providers.isError ? <ErrorMessage error={providers.error} /> : null}
      <p className="text-muted">{t("same")}</p>
    </>}
  </section>;
}

"use client";

import { useTranslations } from "next-intl";
import { useId } from "react";
import { useCreateOrg, useSignInProviders } from "@/lib/api/hooks";
import type { components } from "@/lib/api/schema";
import { goTo } from "@/lib/navigation";
import { orgHome } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { type Crumb, PageHeader, Panel } from "@atesta/ui/page-frame";
import { NameField, useNameFirst } from "./person-name";

type Account = Pick<components["schemas"]["MeOut"], "email" | "sign_in"> & { display_name?: string | null };

/** Only where there is more than one way to sign in: otherwise nobody can have used the wrong one. */
function SignedInAs({ account }: { account: Account }) {
  const t = useTranslations("createOrg");
  const { data: offered } = useSignInProviders();
  if (account.sign_in === "email" && !offered?.microsoft && !offered?.google) return null;
  return <p className="notice sign-in-account">{t("account", { email: account.email, method: account.sign_in })}</p>;
}

/** The new-organization form, on the console page grid (console-unification spec). `account` is for
 * a person without organizations, who may have signed in with another method than the usual one
 * (company-sign-in spec). */
export function CreateOrgForm({ crumbs, account }: { crumbs?: Crumb[]; account?: Account }) {
  const t = useTranslations("createOrg");
  const create = useCreateOrg();
  const first = useNameFirst();
  const nameId = useId();
  const failure = first.error ?? create.error;

  function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = String(new FormData(event.currentTarget).get("name") ?? "").trim();
    first.then(event.currentTarget, () => create.mutate(name, { onSuccess: (org) => goTo(orgHome(org.id)) }));
  }

  return <>
    <PageHeader crumbs={crumbs} title={t("title")} description={t("help")} />
    {account ? <SignedInAs account={account} /> : null}
    <Panel>
      <form onSubmit={onSubmit} className="routine-form">
        <span><label htmlFor={nameId}>{t("name")}</label>
          <input id={nameId} name="name" required maxLength={200} autoComplete="organization" /></span>
        {account && !account.display_name ? <NameField /> : null}
        {failure ? <ErrorMessage error={failure} /> : null}
        <div className="form-actions"><button type="submit" disabled={first.isPending || create.isPending} className="button-primary">{t("submit")}</button></div>
      </form>
    </Panel>
  </>;
}

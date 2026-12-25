"use client";

import { useFormatter, useTranslations } from "next-intl";
import type { ReactNode } from "react";
import type { components } from "@/lib/api/schema";
import { useAcceptMyInvitation } from "@/lib/api/hooks";
import { goTo } from "@/lib/navigation";
import { orgHome } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Panel } from "@atesta/ui/page-frame";
import { NameField, useNameFirst } from "./person-name";

type Offer = components["schemas"]["Preview"];

/** Who invites, with which role and until when: the same wherever an invitation is read. */
export function OfferDetails({ offer }: { offer: Offer }) {
  const t = useTranslations("invite");
  const roles = useTranslations("roles");
  const format = useFormatter();
  return <dl className="invite-offer">
    <div><dt>{t("invitedBy")}</dt><dd>{offer.invited_by}</dd></div>
    <div><dt>{t("role")}</dt><dd>{roles(offer.role)}<span className="block text-sm text-muted">{t(`can.${offer.role}`)}</span></dd></div>
    {offer.access_expires_on ? <div><dt>{t("until")}</dt><dd>{format.dateTime(new Date(`${offer.access_expires_on}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" })}</dd></div> : null}
  </dl>;
}

/** An invitation to this person's email, found without its link (issue 716). */
export function MyInvitation({ offer, name, children }: { offer: components["schemas"]["Offer"]; name: string | null; children?: ReactNode }) {
  const t = useTranslations("invite");
  const accept = useAcceptMyInvitation();
  const first = useNameFirst();
  const failure = first.error ?? accept.error;
  return <Panel title={t("title", { organization: offer.organization_name })}>
    <OfferDetails offer={offer} />
    <form className="register-form" onSubmit={(e) => { e.preventDefault(); first.then(e.currentTarget, () => accept.mutate(offer.id, { onSuccess: (r) => goTo(orgHome(r.organization_id)) })); }}>
      {name ? null : <NameField />}
      {failure ? <ErrorMessage error={failure} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={first.isPending || accept.isPending || accept.isSuccess}>{t("accept")}</button>{children}</div>
    </form>
  </Panel>;
}

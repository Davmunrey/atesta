"use client";

import { useTranslations } from "next-intl";
import { useId } from "react";
import { useSetName } from "@/lib/api/hooks";
import { ErrorMessage } from "@atesta/ui/error-message";
import { CreatePanel, useCreatePanel } from "./create-panel";

/** How the others will read this person; optional, since their email already names them (issue 716). */
export function NameField({ initial }: { initial?: string | null }) {
  const t = useTranslations("personName");
  const id = useId();
  return <span><label htmlFor={id}>{t("label")}</label>
    <input id={id} name="display_name" maxLength={100} autoComplete="name" defaultValue={initial ?? ""} aria-describedby={`${id}-help`} />
    <span id={`${id}-help`} className="text-sm text-muted">{t("help")}</span></span>;
}

/** Saves the name of a form that asked for it, if one was given, and then does what the form is for. */
export function useNameFirst() {
  const save = useSetName();
  return {
    isPending: save.isPending, error: save.error,
    then: (form: HTMLFormElement, next: () => void) => {
      const name = String(new FormData(form).get("display_name") ?? "").trim();
      if (!name) next();
      else save.mutate(name, { onSuccess: next });
    },
  };
}

/** One's own name, in the list of members: the only place where it is changed later. */
export function ChangeName({ current }: { current: string | null }) {
  const t = useTranslations("personName");
  const panel = useCreatePanel();
  const save = useSetName();
  return <>
    <button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={panel.show}>{t(current ? "change" : "add")}</button>
    <CreatePanel panel={panel} title={t("title")}>
      <form className="register-form" onSubmit={(e) => { e.preventDefault(); save.mutate(String(new FormData(e.currentTarget).get("display_name") ?? "").trim(), { onSuccess: panel.close }); }}>
        <NameField initial={current} />
        {save.isError ? <ErrorMessage error={save.error} /> : null}
        <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("save")}</button></div>
      </form>
    </CreatePanel>
  </>;
}

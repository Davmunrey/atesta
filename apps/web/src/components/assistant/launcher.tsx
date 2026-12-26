"use client";

import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, lazy, useEffect, useId, useRef, useState } from "react";
import { BrandMark } from "@atesta/ui/brand-mark";
import { Icon } from "@atesta/ui/icons";
import { useMe } from "@/components/auth-gate";
import { useUnread } from "@/lib/api/support";
import { selectOrg, shutOut } from "@/lib/org";
import type { Surface } from "./panel";

const Panel = lazy(() => import("./panel"));

/**
 * The assistant's launcher (assistant spec): a button fixed at the bottom right and a non-modal
 * `<dialog popover="auto">` (modern-web-guidance, dialog rule 2). The page stays usable, Esc and
 * the close button dismiss it, and the browser returns focus to the launcher. The panel, the
 * engine and the index load on first open only. `invite` adds an inline button that opens the same
 * dialog, for pages that point a visitor to the assistant (the 404, issue 384).
 */
export function AssistantLauncher({ surface, orgId, invite, unread = 0, openTeam = false }: { surface: Surface; orgId?: string | null; invite?: string; unread?: number; openTeam?: boolean }) {
  const t = useTranslations("assistant");
  const id = useId().replace(/:/g, "");
  const [opens, setOpens] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const app = surface === "app"; // signed in, it is the help: the catalog, and the team
  // The email that says there is an answer leads here.
  useEffect(() => { if (openTeam) dialog.current?.showPopover?.(); }, [openTeam]);
  return (
    <>
      {invite ? <button type="button" className="landing-cta" popoverTarget={`assistant-${id}`}>{invite}</button> : null}
      <button type="button" className="assistant-launcher" popoverTarget={`assistant-${id}`}>
        <BrandMark small />
        {surface === "app" ? <Icon name="help" size={22} className="icon-assistant" /> : null}
        <span>{t(app ? "help" : "open")}{unread > 0 ? <span className="sr-only">, {t("team.unread", { count: unread })}</span> : null}</span>
        {unread > 0 ? <i className="support-unread" aria-hidden="true" /> : null}
      </button>
      <dialog ref={dialog} id={`assistant-${id}`} popover="auto" className="assistant-dialog" aria-labelledby={`assistant-${id}-title`}
        onToggle={(event) => { if ((event.nativeEvent as ToggleEvent).newState === "open") setOpens((n) => n + 1); else if (openTeam) forgetHelp(); }}>
        <div className="assistant-head">
          <h2 id={`assistant-${id}-title`} className="assistant-title">{t(app ? "help" : "title")}</h2>
          <button type="button" className="assistant-button" popoverTarget={`assistant-${id}`} popoverTargetAction="hide">{t("close")}</button>
        </div>
        {opens > 0 ? <Suspense fallback={<p className="assistant-body text-muted">{t("loading")}</p>}><Panel surface={surface} orgId={orgId} focusTick={opens} /></Suspense> : null}
      </dialog>
    </>
  );
}

/** Closed, the address stops asking for the panel: a second press of the same link opens it again. */
function forgetHelp() {
  const url = new URL(window.location.href);
  url.searchParams.delete("help");
  window.history.replaceState(null, "", url);
}

/** The signed-in help: answers link to the measure in the organization on screen, and the team reads what is written here. */
export function AppAssistant() {
  const params = useSearchParams();
  const me = useMe();
  const org = selectOrg(me.memberships, params.get("org"));
  const orgId = org && !shutOut(org, me.sign_in) ? org.organization_id : null;
  const { unread } = useUnread(orgId, me.id);
  return <AssistantLauncher key={orgId} surface="app" orgId={orgId} unread={unread.length} openTeam={params.get("help") === "team"} />;
}

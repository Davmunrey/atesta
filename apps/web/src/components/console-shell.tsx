"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { FOR_FRAME, PageShownProvider, usePagePhase, useWaitOver } from "@/lib/late-answers";
import { following, isHeld } from "@/lib/queue";
import { signOutDrafts } from "@/lib/measure-draft";
import { type ReactNode, useCallback, useDeferredValue, useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { AccountMenu, AppShell, type NavGroup, type NavItem, type NavTabs, Notice, isDesktop, subscribeMedia } from "@atesta/ui/app-shell";
import { useOverview, useTrial } from "@/lib/api/hooks";
import { useServiceStatus } from "@/lib/api/service-status";
import { useAuditQuestions } from "@/lib/api/audit-questions";
import { type RecordKey, useRecordUse, useSearch } from "@/lib/api/register-hooks";
import { LOGOUT_URL } from "@atesta/ui/auth";
import { Loading } from "@atesta/ui/page-frame";
import { type Membership, orgAccessReviews, orgActivity, orgAiSystems, orgAssets, orgAuditQuestions, orgAudits, orgClientQuestionnaires, orgConnections, orgContinuity, orgFramework, orgFrameworks, orgGovernance, orgHome, orgIncidents, orgIntegrations, orgInvitations, orgMeasure, orgMembers, orgMyWork, orgNotifications, orgPlan, orgPolicies, orgPrivacy, orgRecords, orgRehearsals, orgReport, orgRisks, orgSettings, orgSuppliers, orgTraining, orgTrust, selectOrg, shutOut } from "@/lib/org";
import { canInvite, canReviewControls, isContributor } from "@/lib/permissions";
import { TopbarBrand } from "./brand";
import { useMe } from "./auth-gate";
import { Icon } from "@atesta/ui/icons";
import { SiteFooter } from "./site-footer";
import { PausedNotice } from "./leaving";
import { NextInQueue, QueueList, useQueue } from "./queue";
import { CompanyOnlyView } from "./company-only";
import { FromQueueProvider, type Opened } from "./queue-place";
import { SuspendedView } from "./suspended-view";
import { addressOf, useQueuePlace } from "./use-queue-place";
import { legalEntity } from "@/content/legal-entity";

// A detail page lights up its list in the menu.
const DETAIL_PAGES: Record<string, string> = {
  "/app/framework": "/app/frameworks",
  "/app/dossier": "/app/frameworks",
  "/app/law-changes": "/app/frameworks",
  "/app/form": "/app/frameworks",
  "/app/access-review": "/app/access-reviews",
  "/app/accounts": "/app/access-reviews",
  "/app/training-campaign": "/app/training-campaigns",
  "/app/training-people": "/app/training-campaigns",
  "/app/incident": "/app/incidents",
  "/app/authority-report": "/app/incidents",
  "/app/asset": "/app/assets",
  "/app/ai-system": "/app/ai-systems",
  "/app/supplier": "/app/suppliers",
  "/app/invitations": "/app/members", // reached from Miembros
  "/app/read-document": "/app/suppliers",
  "/app/policy": "/app/policies",
  "/app/audit": "/app/audits",
  "/app/rehearsal": "/app/rehearsals",
  "/app/client-questionnaire": "/app/client-questionnaires",
  "/app/continuity-service": "/app/continuity",
  "/app/risk": "/app/risks",
  "/app/risk-analyses": "/app/risks",
  "/app/risk-analysis": "/app/risks",
  "/app/supplier-questionnaires": "/app/suppliers",
  "/app/supplier-questionnaire": "/app/suppliers",
  "/app/supplier-assessment": "/app/suppliers",
  "/app/evidence-requests": "/app/my-work", // reached from there and from a control's evidence
  "/app/objective": "/app/governance",
  "/app/meeting": "/app/governance",
  "/app/processing-activity": "/app/privacy",
  "/app/privacy-request": "/app/privacy",
  "/app/privacy-register": "/app/privacy",
};
const ORG_PAGES = ["/app/org", "/app/framework", "/app/form", "/app/frameworks", "/app/members", "/app/invitations", "/app/activity", "/app/my-work", "/app/plan", "/app/settings", "/app/access-reviews", "/app/access-review", "/app/accounts", "/app/policies", "/app/policy", "/app/training-campaigns", "/app/training-campaign", "/app/training-people", "/app/incidents", "/app/incident", "/app/authority-report", "/app/risks", "/app/risk", "/app/risk-analyses", "/app/risk-analysis", "/app/records", "/app/assets", "/app/asset", "/app/ai-systems", "/app/ai-system", "/app/suppliers", "/app/supplier-questionnaires", "/app/supplier-questionnaire", "/app/supplier-assessment", "/app/supplier", "/app/read-document", "/app/audits", "/app/rehearsals", "/app/rehearsal", "/app/client-questionnaires", "/app/client-questionnaire", "/app/audit", "/app/continuity", "/app/continuity-service", "/app/privacy", "/app/privacy-register", "/app/processing-activity", "/app/privacy-request", "/app/governance", "/app/objective", "/app/meeting", "/app/law-changes", "/app/import", "/app/integrations", "/app/connections", "/app/notifications", "/app/dossier", "/app/report", "/app/audit-questions", "/app/evidence-requests", "/app/trust"];
/** The entry of the menu that a page belongs to. */
function sectionOf(pathname: string, params: { has: (name: string) => boolean; get: (name: string) => string | null }): string {
  if (pathname === "/app/import") return params.has("framework") ? "/app/frameworks" : params.has("analysis") ? "/app/risk-analyses" : "/app/suppliers";
  return pathname === "/app/read-document" && params.get("for") === "policy" ? "/app/policies" : DETAIL_PAGES[pathname] ?? pathname;
}
type Section = NavItem & { record?: RecordKey };
type Sections = { group: string; tab: Tab; items: Section[]; folded?: boolean }[];

/** Whether what decides the entries of the menu has answered once, even with an error. Until then it is
 *  not shown: an entry must not move from under the person who is about to press it (issue 700). Asking
 *  again hides nothing: `isFetched` stays true, where `isPending` returns after an error. */
function useMenuSettled(org: Membership | null): boolean {
  const id = org?.organization_id ?? "";
  const asks = org !== null && org.role !== "auditor";
  const use = useRecordUse(id, org !== null);
  const questions = useAuditQuestions(id, asks, FOR_FRAME);
  const waitOver = useWaitOver(id);
  return org === null || waitOver || (use.isFetched && (!asks || questions.isFetched));
}

/** The three places of the menu (queue spec). */
export type Tab = "queue" | "records" | "audit";

/** The menu (console-navigation spec, which keeps the table of entries): three loose entries, five
 *  sections, and the records nobody needs yet folded at the end. */
export function useSections(org: Membership | null): Sections {
  const t = useTranslations("org");
  const c = useTranslations("console");
  const use = useRecordUse(org?.organization_id ?? "", org !== null);
  // The auditor always has it; the rest of the organization, once there is a question.
  const questions = useAuditQuestions(org?.organization_id ?? "", org !== null && org.role !== "auditor", FOR_FRAME);
  if (!org) return [];
  const asked = org.role === "auditor" || (questions.data?.length ?? 0) > 0;
  const id = org.organization_id;
  const contributor = isContributor(org.role);
  const admin = canReviewControls(org.role);
  const groups: Sections = [
    { group: "", tab: "queue", items: [
      { key: "/app/org", label: t("overview"), href: orgHome(id), icon: "home" },
      ...(contributor ? [{ key: "/app/my-work", label: t("myWork"), href: orgMyWork(id), icon: "work" },
        { key: "/app/plan", label: t("plan"), href: orgPlan(id), icon: "plan" }] : []),
    ] },
    { group: c("groups.compliance"), tab: "records", items: [
      { key: "/app/frameworks", label: c("frameworks"), href: orgFrameworks(id), icon: "frameworks" },
      { key: "/app/policies", label: c("policies"), href: orgPolicies(id), icon: "policies", record: "policies" },
      { key: "/app/governance", label: c("governance"), href: orgGovernance(id), icon: "governance", record: "governance" },
      { key: "/app/privacy", label: c("privacy"), href: orgPrivacy(id), icon: "privacy", record: "privacy" },
    ] },
    { group: c("groups.risks"), tab: "records", items: [
      { key: "/app/risks", label: c("risks"), href: orgRisks(id), icon: "risks", record: "risks" },
      { key: "/app/assets", label: c("assets"), href: orgAssets(id), icon: "assets", record: "assets" },
      { key: "/app/ai-systems", label: c("aiSystems"), href: orgAiSystems(id), icon: "aiSystems", record: "ai_systems" },
      { key: "/app/suppliers", label: c("suppliers"), href: orgSuppliers(id), icon: "suppliers", record: "suppliers" },
      { key: "/app/continuity", label: c("continuity"), href: orgContinuity(id), icon: "continuity", record: "continuity" },
      { key: "/app/incidents", label: c("incidents"), href: orgIncidents(id), icon: "incidents", record: "incidents" },
    ] },
    { group: c("groups.people"), tab: "records", items: [
      ...(contributor ? [{ key: "/app/members", label: t("members"), href: orgMembers(id), icon: "members" }] : []),
      { key: "/app/training-campaigns", label: c("training"), href: orgTraining(id), icon: "training", record: "training" },
      { key: "/app/access-reviews", label: c("accessReviews"), href: orgAccessReviews(id), icon: "reviews", record: "access_reviews" },
    ] },
    { group: c("groups.audit"), tab: "audit", items: [
      { key: "/app/audits", label: c("audits"), href: orgAudits(id), icon: "audits", record: "audits" },
      ...(contributor ? [{ key: "/app/rehearsals", label: c("rehearsals"), href: orgRehearsals(id), icon: "rehearsals" },
        { key: "/app/client-questionnaires", label: c("clientQuestionnaires"), href: orgClientQuestionnaires(id), icon: "clientQuestionnaires" }] : []),
      { key: "/app/report", label: c("report"), href: orgReport(id), icon: "report" },
      ...(asked ? [{ key: "/app/audit-questions", label: c("auditQuestions"), href: orgAuditQuestions(id), icon: "assistant" }] : []),
      ...(admin ? [{ key: "/app/activity", label: t("activity"), href: orgActivity(id), icon: "activity" }] : []),
    ] },
    { group: c("groups.organization"), tab: "records", items: [
      ...(contributor ? [{ key: "/app/connections", label: c("connections"), href: orgConnections(id), icon: "connections" }] : []),
      ...(contributor ? [{ key: "/app/trust", label: c("trust"), href: orgTrust(id), icon: "trust" }] : []),
      ...(admin ? [{ key: "/app/integrations", label: c("integrations"), href: orgIntegrations(id), icon: "integrations" }] : []),
      ...(org.role === "owner" ? [{ key: "/app/settings", label: t("settings"), href: orgSettings(id), icon: "settings" }] : []),
    ] },
  ];
  // If the answer fails, nothing is folded: the menu never hides an entry by mistake.
  const spare = new Set((use.data ?? []).filter((r) => !r.needed && !r.used).map((r) => r.key));
  // The place Audit is short: whoever has places keeps its record there (queue spec, part 2).
  const folds = (s: Section) => s.record !== undefined && spare.has(s.record) && !(contributor && s.record === "audits");
  const folded = groups.flatMap((g) => g.items.filter(folds));
  return [
    ...groups.map((g) => ({ ...g, items: g.items.filter((s) => !folds(s)) })).filter((g) => g.items.length > 0),
    ...(folded.length > 0 ? [{ group: c("groups.more", { count: folded.length }), tab: "records" as const, items: folded, folded: true }] : []),
  ];
}

/** What the place Records shows (queue spec, part 2): the page of all of them, the ones in use or asked for in
 *  one list, and the organization's own entries. The rest are only on the page, except the one that is open. */
function recordsMenu(sections: Sections, orgId: string, current: string, text: { all: string; yours: string; organization: string }): NavGroup[] {
  const records = sections.filter((g) => g.tab === "records");
  const inView = records.flatMap((g) => (g.folded ? g.items.filter((i) => i.key === current) : g.items));
  const [frameworks, others] = [inView.filter((i) => i.key === "/app/frameworks"), inView.filter((i) => !i.record && i.key !== "/app/frameworks")];
  return [
    { group: "", items: [{ key: "/app/records", label: text.all, href: orgRecords(orgId), icon: "records" }, ...frameworks] },
    { group: text.yours, items: inView.filter((i) => i.record) },
    { group: text.organization, items: others },
  ].filter((g) => g.items.length > 0);
}

/** The console frame (console-shell spec): the shared shell (@atesta/ui) with the organization's
 *  navigation, switcher, search and notices. */
export function ConsoleShell({ children }: { children: ReactNode }) {
  const t = useTranslations("org");
  const a = useTranslations("app");
  const q = useTranslations("queue");
  const c = useTranslations("console");
  const { memberships, email, sign_in } = useMe();
  const pathname = usePathname();
  const params = useSearchParams();
  const org = selectOrg(memberships, params.get("org"));
  const current = sectionOf(pathname, params);
  const inOrg = org !== null && ORG_PAGES.includes(pathname);
  // A suspended organization (operator-portal spec): one page in place of every other, with no
  // organization navigation; its owners keep Ajustes for export and closure.
  const suspended = inOrg && Boolean(org.suspended);
  // An organization that asks for Microsoft or Google (company-sign-in spec) does the same with other accounts.
  const refused = inOrg && shutOut(org, sign_in);
  const navigable = inOrg && !suspended && !refused;
  const replaced = suspended && !(org.role === "owner" && pathname === "/app/settings");
  const groups = useSections(navigable ? org : null);
  const menuSettled = useMenuSettled(navigable ? org : null);
  // Whoever works has a queue; an auditor reads, and keeps one menu (queue spec).
  const worker = org && navigable && isContributor(org.role) ? org : null;
  const queue = useQueue(worker);
  const holds = groups.find((g) => g.items.some((i) => i.key === current))?.tab ?? "records";
  const place = useQueuePlace(worker?.organization_id ?? "", current, addressOf(pathname, params), holds, queue.items);
  const { open } = place;
  const [visit, setVisit] = useState(0);
  const openFromQueue = useCallback((opened: Opened, again: boolean) => {
    const to = new URL(opened.href, window.location.origin);
    if (again) setVisit((n) => n + 1);
    open(opened, { section: sectionOf(to.pathname, to.searchParams), at: addressOf(to.pathname, to.searchParams) });
  }, [open]);
  const after = place.held ? following(queue.items, place.held) : null;
  const fromQueue = { open: openFromQueue, next: after?.done ? after.next : null, visit };
  const inQueue = place.tab === "queue";
  const tabs: NavTabs | undefined = worker ? {
    label: q("tabs"), value: place.tab, onChange: (key) => place.choose(key as Tab),
    items: [
      { key: "queue", label: q("tab.queue"), icon: "work", href: orgHome(worker.organization_id), count: queue.settled ? { value: queue.items.length, label: q("waiting", { count: queue.items.length }) } : undefined },
      { key: "records", label: q("tab.records"), icon: "records", href: orgRecords(worker.organization_id) },
      { key: "audit", label: q("tab.audit"), icon: "audits" },
    ],
    marked: queue.items.some((i) => place.held !== null && isHeld(i, place.held)),
    panel: inQueue ? (onNavigate) => <QueueList queue={queue} current={place.held?.key ?? null} onNavigate={onNavigate} /> : undefined,
  } : undefined;
  const menu = !worker ? groups : place.tab === "records" ? recordsMenu(groups, worker.organization_id, current, { all: c("allRecords"), yours: c("groups.yours"), organization: c("groups.organization") })
    : groups.filter((g) => g.tab === place.tab);
  // The page keeps its place, unseen, until its panels and the notices above it are known: nothing
  // moves from under the person who is about to press it (issues 700 and 723).
  const record = ["id", "framework", "measure"].map((name) => params.get(name) ?? "");
  const opened = usePagePhase([pathname, org?.organization_id ?? "", ...record].join("|"));
  const phase = navigable ? opened : "shown";
  return <FromQueueProvider value={fromQueue}><AppShell home="/app" nav={navigable ? menu : null} navSettled={worker && inQueue ? queue.settled : menuSettled}
    navLabel={t("sections")} tabs={tabs} current={current} bar={worker && after ? <NextInQueue org={worker} {...after} /> : null}
    topbar={<>{org && inOrg ? <OrgSwitcher org={org} memberships={memberships} /> : null}
      {org && navigable ? <TopbarBrand orgId={org.organization_id} /> : null}
      {org && navigable ? <GlobalSearch org={org} /> : <span className="topbar-spacer" />}</>}
    end={<><AccountMenu email={email} signOutHref={LOGOUT_URL} onSignOut={signOutDrafts}>
      {worker ? <Link href={orgNotifications(worker.organization_id)} className="account-link">{a("notificationsLink")}</Link> : null}
      <Link href="/app/account" className="account-link">{a("accountLink")}</Link>
    </AccountMenu></>}
    notices={org && inOrg && !refused ? <Notices org={org} /> : null} footer={<SiteFooter />}>
    {org && refused ? <CompanyOnlyView org={org} /> : org && replaced ? <SuspendedView org={org} /> : <>
      {phase === "waiting" ? <div className="page-loading"><Loading /></div> : null}
      <PageShownProvider value={phase === "shown"}>
        <div className="page-content" data-phase={phase} inert={phase === "waiting"}>{children}</div>
      </PageShownProvider>
    </>}
  </AppShell></FromQueueProvider>;
}

function OrgSwitcher({ org, memberships }: { org: Membership; memberships: Membership[] }) {
  const t = useTranslations("org");
  const router = useRouter();
  const pathname = usePathname();
  const id = useId();
  if (memberships.length < 2) return <span className="topbar-org">{org.organization_name}</span>;
  function switchTo(next: string) {
    const target = selectOrg(memberships, next);
    if (!target) return;
    const destination = pathname === "/app/members" && isContributor(target.role) ? orgMembers
      : pathname === "/app/my-work" && isContributor(target.role) ? orgMyWork
      : pathname === "/app/plan" && isContributor(target.role) ? (next: string) => orgPlan(next)
      : pathname === "/app/invitations" && canInvite(target.role) ? orgInvitations
      : pathname === "/app/records" ? orgRecords
      : pathname === "/app/frameworks" ? orgFrameworks : orgHome;
    router.push(destination(next));
  }
  return <span className="topbar-org">
    <label htmlFor={id} className="sr-only">{t("switcher")}</label>
    <select id={id} value={org.organization_id} onChange={(e) => switchTo(e.target.value)} className="topbar-select">
      {memberships.map((m) => <option key={m.organization_id} value={m.organization_id}>{m.organization_name}</option>)}
    </select>
  </span>;
}

function Notices({ org }: { org: Membership }) {
  const t = useTranslations("org");
  const service = useTranslations("status");
  const format = useFormatter();
  const troubled = useServiceStatus().data?.open ?? [];
  const trial = useTrial(org.organization_id, !org.suspended).data;
  const day = (iso: string) => format.dateTime(new Date(iso), { dateStyle: "long" });
  // The trial's end date is for owners and admins; the read-only state is for everyone. On the home, near the end,
  // their panel says both (customer-experience spec).
  const told = usePathname() === "/app/org" && trial?.near === true && canReviewControls(org.role) && !org.closure_erase_after;
  const trialRunning = !told && trial?.ends_at && !trial.ended && canReviewControls(org.role) ? trial.ends_at : null;
  const trialEnded = !told && trial?.ended && trial.ends_at ? trial.ends_at : null;
  if (!org.access_expires_on && !org.closure_erase_after && !org.paused_at && troubled.length === 0 && !trialRunning && !trialEnded) return null;
  return <aside className="notices" aria-label={t("notices")}>
    {troubled.length > 0 ? <Notice severity="overdue"><span>{service("notice", { parts: format.list(troubled.map((i) => service(`part.${i.part}`)), { type: "conjunction" }) })} <a href="/status" className="text-link underline">{service("link")}</a></span></Notice> : null}
    <PausedNotice org={org} />
    {trialRunning ? <Notice>{t("trialEnds", { date: day(trialRunning) })}</Notice> : null}
    {trialEnded ? <Notice severity="overdue">{t("trialEnded", { date: day(trialEnded), email: legalEntity.email })}</Notice> : null}
    {org.access_expires_on ? <Notice>
      {t("auditorUntil", { date: format.dateTime(new Date(`${org.access_expires_on}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" }) })}</Notice> : null}
    {org.closure_erase_after ? <Notice severity="overdue">
      {t("closing", { date: format.dateTime(new Date(org.closure_erase_after), { dateStyle: "long" }) })}</Notice> : null}
  </aside>;
}

type Result = { id: string; group: "pages" | "frameworks" | "measures"; label: string; detail?: string; href: string; lang?: string };

/** Global search (console-shell spec): an ARIA 1.2 combobox over pages, frameworks and measures. */
function GlobalSearch({ org }: { org: Membership }) {
  const c = useTranslations("console");
  const t = useTranslations("org");
  const router = useRouter();
  const sections = [...useSections(org).flatMap((g) => g.items), { key: "/app/records", label: c("allRecords"), href: orgRecords(org.organization_id) },
    ...(canInvite(org.role) ? [{ key: "/app/invitations", label: t("invitations"), href: orgInvitations(org.organization_id) }] : [])];
  const overview = useOverview(org.organization_id, FOR_FRAME);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const deferred = useDeferredValue(query.trim());
  const measures = useSearch(org.organization_id, deferred);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  useEffect(() => {
    const focus = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); input.current?.focus(); }
    };
    document.addEventListener("keydown", focus);
    return () => document.removeEventListener("keydown", focus);
  }, []);
  const needle = deferred.toLocaleLowerCase();
  const results: Result[] = needle.length < 2 ? [] : [
    ...sections.filter((s) => s.label.toLocaleLowerCase().includes(needle)).map((s) => ({ id: `p:${s.key}`, group: "pages" as const, label: s.label, href: s.href })),
    ...(overview.data?.frameworks ?? []).filter((f) => f.name.toLocaleLowerCase().includes(needle))
      .map((f) => ({ id: `f:${f.key}`, group: "frameworks" as const, label: f.name, href: orgFramework(org.organization_id, f.key) })),
    ...(measures.data ?? []).map((m) => ({
      id: `m:${m.framework_key}:${m.code}`, group: "measures" as const, label: m.title_en ?? m.title_es,
      lang: !m.title_en ? "es" : undefined, detail: `${m.code} · ${m.framework_name}`,
      href: orgMeasure(org.organization_id, m.framework_key, m.code),
    })),
  ];
  const shown = open && needle.length >= 2;
  // Below the desktop width the bar has room for one word, not a cut-off sentence.
  const wide = useSyncExternalStore(subscribeMedia, isDesktop, () => true);
  const current = Math.min(active, Math.max(results.length - 1, 0));
  function go(result: Result | undefined) {
    if (!result) return;
    setOpen(false); setQuery("");
    router.push(result.href);
  }
  return <div className="topbar-search" role="search">
    <Icon name="search" className="topbar-search-icon" />
    <input ref={input} type="search" role="combobox" aria-label={c("searchLabel")} placeholder={c(wide ? "searchPlaceholder" : "searchShort")}
      aria-expanded={shown} aria-controls={listId} aria-autocomplete="list"
      aria-activedescendant={shown && results[current] ? `${listId}-${current}` : undefined}
      value={query} onChange={(e) => { setQuery(e.target.value); setOpen(true); setActive(0); }} onFocus={() => setOpen(true)}
      onBlur={() => setTimeout(() => setOpen(false), 150)}
      onKeyDown={(e) => {
        if (e.key === "ArrowDown") { e.preventDefault(); setActive(Math.min(current + 1, results.length - 1)); }
        else if (e.key === "ArrowUp") { e.preventDefault(); setActive(Math.max(current - 1, 0)); }
        else if (e.key === "Enter") { e.preventDefault(); go(results[current]); }
        else if (e.key === "Escape") { setQuery(""); setOpen(false); }
      }} />
    <kbd className="topbar-kbd" aria-hidden="true">⌘K</kbd>
    <ul id={listId} role="listbox" aria-label={c("searchLabel")} className="search-results" hidden={!shown}>
      {results.length === 0 ? <li role="option" aria-selected="false" aria-disabled="true" className="search-empty">
        {measures.isFetching ? c("searching") : c("noResults")}</li>
        : results.map((r, i) => <li key={r.id} id={`${listId}-${i}`} role="option" aria-selected={i === current}
          onMouseDown={(e) => { e.preventDefault(); go(r); }} onMouseEnter={() => setActive(i)}>
          <span className="search-group">{c(`results.${r.group}`)}</span>
          <span className="search-label" lang={r.lang}>{r.label}</span>
          {r.detail ? <span className="search-detail">{r.detail}</span> : null}
        </li>)}
    </ul>
  </div>;
}

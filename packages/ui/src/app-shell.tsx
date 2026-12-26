"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { type ReactNode, type Ref, useCallback, useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { Announcer } from "./announcer";
import { BrandMark } from "./brand-mark";
import { focusIsLost } from "./focus";
import { Icon, type IconName } from "./icons";
import { NAV_KEY } from "./storage-keys";

export type NavItem = { key: string; label: string; href: string; icon: IconName };
/** `group` empty: entries with no heading. `folded`: behind a disclosure that says how many it holds. */
export type NavGroup = { group: string; items: NavItem[]; folded?: boolean };

/** The places above the entries of the menu (queue spec). `nav` holds the entries of the one that is on. */
export type NavTabs = {
  label: string; value: string; onChange: (key: string) => void;
  /** `href`: on a phone it is a page, not a part of the menu. `count`: what waits there, with its words. */
  items: { key: string; label: string; icon: IconName; href?: string; count?: { value: number; label: string } }[];
  /** What the place shows before its entries, which then close the menu in one row. */
  panel?: (onNavigate: () => void) => ReactNode;
  /** The panel already marks where the person is, so no entry does. */ marked?: boolean;
};

const DESKTOP = "(min-width: 64rem)";

// The collapsed rail is a remembered preference; media and storage are read as external stores.
const listeners = new Set<() => void>();
const subscribeNav = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const readCollapsed = () => localStorage.getItem(NAV_KEY) === "collapsed";
function setCollapsed(value: boolean) {
  localStorage.setItem(NAV_KEY, value ? "collapsed" : "expanded");
  for (const l of listeners) l();
}
// Without matchMedia (old engines, tests) the shell behaves as on a desktop.
const hasMedia = () => typeof window !== "undefined" && typeof window.matchMedia === "function";
export const subscribeMedia = (l: () => void) => {
  if (!hasMedia()) return () => {};
  const m = window.matchMedia(DESKTOP); m.addEventListener("change", l); return () => m.removeEventListener("change", l);
};
export const isDesktop = () => !hasMedia() || window.matchMedia(DESKTOP).matches;

/**
 * The frame of every signed-in Grulla app (console-shell spec; ADR-017, "Design system"): the ink
 * top bar with the lockup, grouped side navigation (a rail on desktop, a drawer below), notices and
 * the page. Each app passes its own navigation, top-bar content and account menu. An app other than
 * the console names itself beside the lockup (`label`, with a short form for phones), so staff never
 * mistake it for the console
 * (ADR-017, "Environment marker"). `tabs` splits the menu into places, which a phone has at the foot of the
 * screen; `bar` stays at the foot of the page (queue spec).
 */
export function AppShell({ home, label, nav, navSettled = true, navLabel, tabs, current, topbar, end, notices, bar, footer, children }: {
  home: string; label?: { full: string; short: string }; nav: NavGroup[] | null; /** False while its entries may still change: it keeps its place, unseen. */ navSettled?: boolean; navLabel: string; tabs?: NavTabs; current?: string;
  topbar?: ReactNode; end: ReactNode; notices?: ReactNode; bar?: ReactNode; footer?: ReactNode; children: ReactNode;
}) {
  const c = useTranslations("console");
  const brand = useTranslations("brand");
  const collapsed = useSyncExternalStore(subscribeNav, readCollapsed, () => false);
  const desktop = useSyncExternalStore(subscribeMedia, isDesktop, () => true);
  const [drawer, setDrawer] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const before = useRef<string>(undefined); // the place that was on when the drawer opened
  const opener = useRef<HTMLButtonElement | null>(null);
  const sidenav = useRef<HTMLElement>(null);
  const navId = useId();
  const main = useRef<HTMLElement>(null);
  const pathname = usePathname();
  const shownPath = useRef(pathname);
  const section = nav?.flatMap((g) => g.items).find((i) => i.key === current)?.label;
  const name = brand("name");
  // The tab, the history entry and what a screen reader says on arrival: the page's heading, or its
  // menu entry while it loads. Next writes its static title again after each navigation, so this
  // watches the head as well as the page.
  useEffect(() => {
    const write = () => {
      const heading = main.current?.querySelector("h1")?.textContent || section;
      // Spaces as document.title reads them back: with two together it would never match, and this would not end.
      const title = (heading ? `${heading} · ${name}` : name).replace(/\s+/g, " ").trim();
      if (document.title !== title) document.title = title;
    };
    write();
    const observer = new MutationObserver(write);
    for (const node of [document.head, main.current!]) observer.observe(node, { childList: true, subtree: true, characterData: true });
    return () => observer.disconnect();
  }, [pathname, section, name]);
  useEffect(() => { // the link that was followed is gone: go on from the new page, not from the top bar
    if (shownPath.current === pathname) return;
    shownPath.current = pathname;
    if (focusIsLost()) main.current?.focus({ preventScroll: true });
  }, [pathname]);
  const place = tabs?.value;
  useEffect(() => { // opened from the foot of the screen, which comes after it: the reader goes on inside
    if (drawer && opener.current !== menuButton.current) sidenav.current?.focus({ preventScroll: true });
  }, [drawer, place]);
  const changePlace = tabs?.onChange;
  const closeDrawer = useCallback(() => { // without going anywhere: the menu is again where the page is
    setDrawer(false);
    if (before.current && before.current !== place) changePlace?.(before.current);
    (opener.current ?? menuButton.current)?.focus();
  }, [place, changePlace]);
  useEffect(() => { // wherever the focus is: the button that opened it may still have it
    if (!drawer || desktop) return;
    const close = (e: KeyboardEvent) => { if (e.key === "Escape") closeDrawer(); };
    document.addEventListener("keydown", close);
    return () => document.removeEventListener("keydown", close);
  }, [drawer, desktop, closeDrawer]);
  const toggleDrawer = (from: HTMLButtonElement, open: boolean) => {
    if (open && !drawer) before.current = place;
    opener.current = from;
    if (open) setDrawer(true); else closeDrawer();
  };
  const expanded = desktop ? !collapsed : drawer;
  return <div className="console" data-nav={nav ? (collapsed ? "collapsed" : "expanded") : "none"} data-drawer={drawer ? "open" : "closed"} data-tab={nav && tabs ? tabs.value : undefined}>
    <a href="#main-content" className="skip-link">{c("skip")}</a>
    <header className="topbar">
      {nav ? <button ref={menuButton} type="button" className="topbar-icon" aria-controls={navId} aria-expanded={expanded}
        aria-label={c(expanded ? "menuHide" : "menuShow")} title={c(expanded ? "menuHide" : "menuShow")}
        onClick={(e) => (desktop ? setCollapsed(!collapsed) : toggleDrawer(e.currentTarget, !drawer))}>
        <Icon name="menu" />
      </button> : null}
      <Link href={home} className="topbar-brand" aria-label={label ? `${brand("name")} · ${label.full}` : brand("name")}><BrandMark /><span className="brand-word">{brand("name")}</span></Link>
      {/* The full name, or its short form on a phone; the brand link already reads it out. */}
      {label ? <span className="topbar-label" aria-hidden="true"><span>{label.full}</span><span>{label.short}</span></span> : null}
      {topbar ?? <span className="topbar-spacer" />}
      <div className="topbar-end">{end}</div>
    </header>
    <div className="console-body">
      {nav ? <SideNav ref={sidenav} id={navId} label={navLabel} groups={nav} tabs={tabs} phone={!desktop} settled={navSettled} current={current} collapsed={desktop && collapsed}
        onNavigate={() => !desktop && setDrawer(false)} /> : null}
      {/* Pointer-only backdrop: keyboards close the drawer with Esc or the menu button. */}
      {drawer && !desktop ? <div className="drawer-scrim" aria-hidden="true" onClick={closeDrawer} /> : null}
      <div className="console-main">
        {notices}
        <main ref={main} id="main-content" tabIndex={-1} className="console-page">{children}</main>
        {bar}
        {footer}
      </div>
    </div>
    {nav && tabs && !desktop ? <nav className="tab-bar" aria-label={tabs.label}>
      {tabs.items.map((tab) => {
        const on = tab.key === tabs.value;
        const inside = <><Icon name={tab.icon} /><span>{tab.label}</span><TabCount count={tab.count} /></>;
        return tab.href ? <Link key={tab.key} href={tab.href} data-on={on} aria-current={on ? "true" : undefined} onClick={() => { tabs.onChange(tab.key); setDrawer(false); }}>{inside}</Link>
          : <button key={tab.key} type="button" data-on={on} aria-controls={navId} aria-expanded={drawer && on}
            onClick={(e) => { const close = drawer && on; toggleDrawer(e.currentTarget, !close); if (!close) tabs.onChange(tab.key); }}>{inside}</button>;
      })}
    </nav> : null}
    <Announcer />
  </div>;
}

function TabCount({ count }: { count?: { value: number; label: string } }) {
  return count?.value ? <span className="tab-count"><span aria-hidden="true">{count.value}</span><span className="sr-only">{count.label}</span></span> : null;
}

function SideNav({ ref, id, label, groups, tabs, phone, settled, current, collapsed, onNavigate }: {
  ref: Ref<HTMLElement>; id: string; label: string; groups: NavGroup[]; tabs?: NavTabs; phone: boolean; settled: boolean; current?: string; collapsed: boolean; onNavigate: () => void;
}) {
  // The rail has room for the icons of the entries only.
  const panel = collapsed ? undefined : tabs?.panel;
  return <nav ref={ref} id={id} tabIndex={phone ? -1 : undefined} aria-label={label} className="sidenav" data-collapsed={collapsed ? "true" : "false"} data-settled={settled} aria-busy={!settled}>
    {tabs && !phone ? <div className="sidenav-tabs" role="group" aria-label={tabs.label}>{tabs.items.map((tab) =>
      <button key={tab.key} type="button" aria-pressed={tab.key === tabs.value} title={collapsed ? tab.label : undefined} onClick={() => tabs.onChange(tab.key)}>
        <Icon name={tab.icon} /><span className="sidenav-text">{tab.label}</span><TabCount count={tab.count} />
      </button>)}</div> : null}
    {panel?.(onNavigate)}
    {groups.map(({ group, items, folded }) => {
      const list = <ul>{items.map((s) => <li key={s.key}>
        <Link href={s.href} aria-current={s.key === current && !(panel && tabs?.marked) ? "page" : undefined} title={collapsed ? s.label : undefined} onClick={onNavigate}>
          <Icon name={s.icon} /><span className="sidenav-text">{s.label}</span>
        </Link>
      </li>)}</ul>;
      // The rail has no room for a disclosure: its icons stay in sight.
      return folded && !collapsed ? <details key={group} className="sidenav-group" open={items.some((s) => s.key === current)}>
        <summary className="sidenav-label"><Icon name="chevron" size={16} />{group}</summary>{list}
      </details> : <div key={group || "top"} className={panel ? "sidenav-foot" : "sidenav-group"}>
        {group ? <p className="sidenav-label" aria-hidden={collapsed}>{group}</p> : null}{list}
      </div>;
    })}
  </nav>;
}

/** The account menu (workspace-ux spec): a quiet initial; who is signed in lives in the popover. */
export function AccountMenu({ email, signOutHref, onSignOut, children }: {
  email: string; signOutHref: string; /** Empties what the tab kept for this person. */ onSignOut?: () => void; children?: ReactNode;
}) {
  const t = useTranslations("app");
  const id = useId();
  const initial = (email.trim()[0] ?? "?").toLocaleUpperCase();
  return <>
    <button type="button" className="account-trigger" popoverTarget={id} aria-label={t("account")} title={email}>
      <span aria-hidden="true">{initial}</span>
    </button>
    <div id={id} popover="auto" className="account-menu" aria-label={t("account")}>
      <p className="account-email"><span className="text-muted">{t("signedInLabel")}</span> <strong>{email}</strong></p>
      {children}
      <a href={signOutHref} onClick={onSignOut} onAuxClick={(e) => { if (e.button === 1) onSignOut?.(); }} className="account-signout">{t("signOut")}</a>
    </div>
  </>;
}

/** A one-line notice under the top bar or in a page: icon plus text; `overdue` for what blocks. */
export function Notice({ severity, children }: { severity?: "overdue"; children: ReactNode }) {
  return <p className="notice" data-severity={severity} role="note"><Icon name={severity ?? "pending"} />{children}</p>;
}

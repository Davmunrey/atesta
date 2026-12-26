/** Grulla's drawn icon set (console-shell spec): 24-unit grid, 1.75 stroke, round joins, currentColor. */
import type { ReactNode, SVGProps } from "react";

const PATHS: Record<string, ReactNode> = {
  home: <><path d="M3.5 10.5 12 4l8.5 6.5" /><path d="M5.5 9v10.5h13V9" /><path d="M10 19.5v-5h4v5" /></>,
  work: <><rect x="4.5" y="4" width="15" height="16.5" rx="1.5" /><path d="m8 9 1.5 1.5L12 8" /><path d="M14 9.5h2.5" /><path d="m8 15 1.5 1.5L12 14" /><path d="M14 15.5h2.5" /></>,
  plan: <><rect x="3.5" y="5.5" width="17" height="14.5" rx="1.5" /><path d="M3.5 10h17M8 3.5v3.5M16 3.5v3.5" /><path d="M7 13.5h6M11 16.75h6" /></>,
  records: <><path d="M4 4.5h16v4H4Z" /><path d="M5.5 8.5v11h13v-11" /><path d="M9.5 12.5h5" /></>,
  frameworks: <><path d="m12 4 8.5 4.5L12 13 3.5 8.5Z" /><path d="m3.5 12.5 8.5 4.5 8.5-4.5" /><path d="m3.5 16.5 8.5 4.5 8.5-4.5" /></>,
  members: <><circle cx="9" cy="8.5" r="3.25" /><path d="M3.5 19.5c.6-3.2 2.8-5 5.5-5s4.9 1.8 5.5 5" /><path d="M15.5 5.5a3.25 3.25 0 0 1 0 6.25" /><path d="M17.5 14.6c1.6.6 2.7 2.4 3 4.9" /></>,
  invitations: <><rect x="3.5" y="5.5" width="17" height="13" rx="1.5" /><path d="m4 7 8 6 8-6" /></>,
  activity: <><path d="M3.5 12h4l2.5-6.5 4 13 2.5-6.5h4" /></>,
  settings: <><circle cx="12" cy="12" r="3" /><path d="M12 3.5v2.25M12 18.25v2.25M3.5 12h2.25M18.25 12h2.25M6 6l1.6 1.6M16.4 16.4 18 18M6 18l1.6-1.6M16.4 7.6 18 6" /></>,
  search: <><circle cx="10.5" cy="10.5" r="6" /><path d="m15 15 5.5 5.5" /></>,
  assistant: <><path d="M4 5.5h16v11h-8.5L7.5 20v-3.5H4Z" /><path d="M8 9.5h8M8 12.75h5" /></>,
  help: <><circle cx="12" cy="12" r="8.5" /><path d="M9.75 9.75a2.35 2.35 0 1 1 3.4 2.1c-.75.4-1.15.85-1.15 1.65" /><circle cx="12" cy="16.25" r=".5" /></>,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  menu: <><path d="M4 7h16M4 12h16M4 17h16" /></>,
  reviews: <><path d="M12 3.5 19 6v5.5c0 4.2-2.9 7.7-7 9-4.1-1.3-7-4.8-7-9V6Z" /><path d="m9 12 2.25 2.25L15.5 10" /></>,
  policies: <><path d="M7 3.5h7.5L19 8v12.5H7Z" /><path d="M14.5 3.5V8H19" /><path d="M10 12.5h6M10 16h6" /></>,
  training: <><path d="M3.5 9 12 5l8.5 4-8.5 4Z" /><path d="M7 11v4.5c1.4 1.3 3.1 2 5 2s3.6-.7 5-2V11" /><path d="M20.5 9v5" /></>,
  incidents: <><path d="M12 3.5 20.5 19H3.5Z" /><path d="M12 9.5V14" /><circle cx="12" cy="16.75" r=".5" /></>,
  assets: <><rect x="4" y="4" width="16" height="6.5" rx="1.5" /><rect x="4" y="13.5" width="16" height="6.5" rx="1.5" /><path d="M7.5 7.25h.01M7.5 16.75h.01M11 7.25h5.5M11 16.75h5.5" /></>,
  aiSystems: <><rect x="6.5" y="6.5" width="11" height="11" rx="1.5" /><path d="M9.75 3.5v3M14.25 3.5v3M9.75 17.5v3M14.25 17.5v3M3.5 9.75h3M3.5 14.25h3M17.5 9.75h3M17.5 14.25h3" /><circle cx="12" cy="12" r="2" /></>,
  suppliers: <><path d="M3.5 6.5h10.5v10H3.5Z" /><path d="M14 10h3.5l3 3.25v3.25H14" /><circle cx="7.5" cy="17.5" r="1.75" /><circle cx="16.75" cy="17.5" r="1.75" /></>,
  rehearsals: <><path d="M20 12a8 8 0 1 1-2.6-5.9" /><path d="M20.5 3.5v4h-4" /><path d="m8.75 12.25 2.25 2.25 4.25-4.75" /></>,
  clientQuestionnaires: <><path d="M4 4.5h16v11.5h-8L7.5 20v-4H4Z" /><path d="m7.75 9.5 1.25 1.25 2.25-2.5M13.5 9.5h3.5M8 13h9" /></>,
  audits: <><path d="M9 5H5.5v15.5h8" /><path d="M15 5h3.5v6" /><path d="M9 3.5h6v3H9Z" /><circle cx="16" cy="16" r="3" /><path d="m18.25 18.25 2.25 2.25" /><path d="M8.5 11h5" /></>,
  continuity: <><path d="M20 12a8 8 0 1 1-2.6-5.9" /><path d="M20.5 3.5V8H16" /><path d="M12 8v4.25l2.75 1.75" /></>,
  risks: <><path d="M4.5 4.5v15h15" /><path d="M8.5 15.5h3v-3h3.5V9h4" /><path d="m16.5 6.5 2.5 2.5-2.5 2.5" /></>,
  governance: <><path d="M12 4v3" /><path d="M4.5 7h15" /><path d="M6.5 7 4 13.5h5L6.5 7ZM17.5 7 15 13.5h5L17.5 7Z" /><path d="M12 7v12.5M8.5 19.5h7" /></>,
  privacy: <><rect x="3.5" y="5" width="17" height="14" rx="1.5" /><circle cx="8.75" cy="10.5" r="1.75" /><path d="M5.75 15.75c.4-1.6 1.5-2.5 3-2.5s2.6.9 3 2.5" /><path d="M14.5 10h3.25M14.5 14h3.25" /></>,
  trust: <><path d="M12 3.5 19 6v5.5c0 4.2-2.8 7.3-7 9-4.2-1.7-7-4.8-7-9V6Z" /><path d="m8.75 11.75 2.25 2.25 4.25-4.5" /></>,
  connections: <><path d="M10.5 13.5a3.5 3.5 0 0 0 5 0l3-3a3.5 3.5 0 0 0-5-5l-1 1" /><path d="M13.5 10.5a3.5 3.5 0 0 0-5 0l-3 3a3.5 3.5 0 0 0 5 5l1-1" /></>,
  integrations: <><path d="M9 7.5 4.5 12 9 16.5" /><path d="M15 7.5 19.5 12 15 16.5" /><path d="m13.25 5.5-2.5 13" /></>,
  report: <><path d="M6 3.5h12v17H6Z" /><path d="M9 15.5v-3M12 15.5v-6M15 15.5v-4.5" /></>,
  chevron: <><path d="m9.5 6 6 6-6 6" /></>,
  overdue: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5v5" /><path d="M12 16h.01" /></>,
  missing: <><path d="M12 4 21 19.5H3Z" /><path d="M12 10v4" /><path d="M12 17h.01" /></>,
  pending: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></>,
  done: <><circle cx="12" cy="12" r="8.5" /><path d="m8 12.5 2.75 2.75L16 9.5" /></>,
  partial: <><circle cx="12" cy="12" r="8.5" /><path d="M12 3.5v17" /><path d="M12 7.5h3.5M12 12h4.5M12 16.5h3.5" /></>,
  notApplicable: <><circle cx="12" cy="12" r="8.5" /><path d="m6 18 12-12" /></>,
};

export type IconName = keyof typeof PATHS;

/** Decorative by default: the text beside it carries the meaning. */
export function Icon({ name, size = 20, ...rest }: { name: IconName; size?: number } & SVGProps<SVGSVGElement>) {
  return <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth={1.75}
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" {...rest}>{PATHS[name]}</svg>;
}

"use client";

import { useTranslations } from "next-intl";
import { CHAT_LINK_KEY, CHAT_ORG_KEY } from "@/lib/chat-return";
import { REPORT_DRAFT_KEY, REPORT_KEY, TRAINING_DRAFT_KEY, TRAINING_KEY } from "@/lib/employee-link";
import { INVITE_KEY } from "@/lib/invite";
import { DRAFTS_KEY } from "@/lib/measure-draft";
import { EVIDENCE_DRAFT_KEY, EVIDENCE_LINK_KEY } from "@/lib/evidence-link";
import { START_LATER_KEY, STEPS_HIDDEN_KEY, SUPPORT_READ_KEY, UNSUBSCRIBE_KEY } from "@/lib/storage-keys";
import { ASSESSMENT_KEY, DRAFT_KEY } from "@/lib/supplier-link";
import { NAV_KEY } from "@atesta/ui/storage-keys";

// Browser tests compare these documented lifetimes with the real API's cookies.
const COOKIES = [
  { key: "auth", name: "atesta_auth", seconds: 600 },
  { key: "access", name: "atesta_at", seconds: 43200 },
  { key: "refresh", name: "atesta_rt", seconds: 43200 },
  { key: "signedOut", name: "atesta_out", seconds: 43200 },
  { key: "m365", name: "atesta_m365", seconds: 600 },
] as const;
// Kept in the browser until its data is deleted. Those with a colon end in the organization's id.
const BROWSER = [
  { key: "menu", name: NAV_KEY },
  { key: "start", name: START_LATER_KEY },
  { key: "steps", name: STEPS_HIDDEN_KEY },
  { key: "support", name: SUPPORT_READ_KEY },
] as const;
const SECTIONS = ["inventory", "storage", "signin", "choices"] as const;

export default function CookiesPage() {
  const t = useTranslations("cookies");
  const brand = useTranslations("brand");
  function duration(seconds: number) {
    if (seconds >= 3600) return t("hours", { count: seconds / 3600 });
    return t("minutes", { count: seconds / 60 });
  }
  return (
    <>
      <main id="content" tabIndex={-1} className="policy-page">
        <div className="policy-heading">
          <h1 className="page-title">{t("title")}</h1>
          <p className="text-sm text-muted">{t("updated")}</p>
          <p>{t("intro")}</p>
        </div>
        <div className="policy-layout">
          <nav aria-label={t("index")} className="policy-index">
            <p className="font-medium">{t("index")}</p>
            {SECTIONS.map((id) => <a key={id} href={`#${id}`}>{t(`${id}.title`, { brand: brand("name") })}</a>)}
          </nav>
          <div className="policy-copy">
            <section id="inventory" aria-labelledby="inventory-title">
              <h2 id="inventory-title">{t("inventory.title", { brand: brand("name") })}</h2>
              <p>{t("inventory.intro", { brand: brand("name") })}</p>
              <dl className="storage-list">
                {COOKIES.map(({ key, name, seconds }) => (
                  <div key={name}>
                    <dt><code className="font-mono text-sm">{name}</code></dt>
                    <dd>
                      <p>{t(`items.${key}`)}</p>
                      <p className="cookie-period"><span>{t("duration")}</span> <time dateTime={`PT${seconds}S`}>{duration(seconds)}</time></p>
                    </dd>
                  </div>
                ))}
              </dl>
              <p>{t("inventory.retention")}</p>
            </section>
            <section id="storage" aria-labelledby="storage-title">
              <h2 id="storage-title">{t("storage.title")}</h2>
              <p>{t.rich("storage.body", { key: () => <code className="font-mono text-sm">{INVITE_KEY}</code> })}</p>
              <p>{t.rich("storage.chat", { link: () => <code className="font-mono text-sm">{CHAT_LINK_KEY}</code>, org: () => <code className="font-mono text-sm">{CHAT_ORG_KEY}</code> })}</p>
              <p>{t.rich("storage.supplier", { key: () => <code className="font-mono text-sm">{ASSESSMENT_KEY}</code>, draft: () => <code className="font-mono text-sm">{DRAFT_KEY}</code> })}</p>
              <p>{t.rich("storage.evidence", { key: () => <code className="font-mono text-sm">{EVIDENCE_LINK_KEY}</code>, draft: () => <code className="font-mono text-sm">{EVIDENCE_DRAFT_KEY}</code> })}</p>
              <p>{t.rich("storage.employees", { training: () => <code className="font-mono text-sm">{TRAINING_KEY}</code>, answers: () => <code className="font-mono text-sm">{TRAINING_DRAFT_KEY}</code>, report: () => <code className="font-mono text-sm">{REPORT_KEY}</code>, draft: () => <code className="font-mono text-sm">{REPORT_DRAFT_KEY}</code> })}</p>
              <p>{t.rich("storage.measure", { key: () => <code className="font-mono text-sm">{DRAFTS_KEY}</code> })}</p>
              <p>{t.rich("storage.mail", { unsubscribe: () => <code className="font-mono text-sm">{UNSUBSCRIBE_KEY}</code> })}</p>
              <p>{t("storage.browser")}</p>
              <ul className="list-disc ps-5">{BROWSER.map(({ key, name }) => <li key={key}><code className="font-mono text-sm">{name}</code>: {t(`storage.keep.${key}`)}</li>)}</ul>
            </section>
            <section id="signin" aria-labelledby="signin-title">
              <h2 id="signin-title">{t("signin.title")}</h2>
              <p>{t("signin.body", { brand: brand("name") })}</p>
              <a href="https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-managed-login.html" className="text-link underline">{t("signin.source")}</a>
            </section>
            <section id="choices" aria-labelledby="choices-title">
              <h2 id="choices-title">{t("choices.title")}</h2>
              <p>{t("choices.body", { brand: brand("name") })}</p>
              <p>{t("choices.consequences")}</p>
            </section>
          </div>
        </div>
      </main>
    </>
  );
}

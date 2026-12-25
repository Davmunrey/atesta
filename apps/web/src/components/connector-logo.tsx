import { Icon } from "@atesta/ui/icons";

/** The logos in this repository, unchanged, from their owners' own pages. Source and terms of each
 * one are in THIRD_PARTY_NOTICES.md, and a test asks for them. `dark` names the owner's own version
 * for dark backgrounds; without it, one version serves both. */
export const CONNECTOR_LOGOS: Record<string, { dark: boolean }> = {
  buildkite: { dark: false },
  github: { dark: true },
  mongodbatlas: { dark: true },
  netbird: { dark: false },
  posthog: { dark: true },
  sentry: { dark: true },
};

/** File names in `public/connector-logos/local/`, which git ignores, listed when the app is built
 * (next.config.ts). `slack.svg` is a logo, `slack-dark.svg` its version for dark backgrounds. */
const LOCAL_FILES = (process.env.CONNECTOR_LOGO_FILES ?? "").split(",").filter(Boolean);

export function logoFiles(provider: string, local: readonly string[] = LOCAL_FILES): { light: string; dark?: string } | undefined {
  const own = Object.hasOwn(CONNECTOR_LOGOS, provider) ? CONNECTOR_LOGOS[provider] : undefined;
  if (own) {
    const file = `/connector-logos/${provider}`;
    return { light: `${file}.svg`, dark: own.dark ? `${file}-dark.svg` : undefined };
  }
  const find = (name: string) => {
    const file = local.find((f) => f === `${name}.svg` || f === `${name}.png`);
    return file && `/connector-logos/local/${file}`;
  };
  const light = find(provider);
  return light ? { light, dark: find(`${provider}-dark`) } : undefined;
}

/** Beside a service's name, which says what it is: decorative for a screen reader. A service
 * without a logo file in this build shows the same neutral icon as every other one without. */
export function ConnectorLogo({ provider, local }: { provider: string; local?: readonly string[] }) {
  const logo = logoFiles(provider, local);
  if (!logo) return <span className="connector-logo text-muted"><Icon name="connections" /></span>;
  return <span className="connector-logo"><picture>
    {logo.dark ? <source srcSet={logo.dark} media="(prefers-color-scheme: dark)" /> : null}
    <img src={logo.light} alt="" width={24} height={24} />
  </picture></span>;
}

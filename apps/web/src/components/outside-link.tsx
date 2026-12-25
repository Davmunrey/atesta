/** A link somebody else wrote, with its domain in view. One the browser cannot read is shown as text:
 * it must not break the page of whoever has to decide on it. */
export function OutsideLink({ url, label }: { url: string; label: (domain: string) => string }) {
  const domain = URL.canParse(url) ? new URL(url).hostname : "";
  return domain ? <a href={url} className="text-link underline" rel="noopener noreferrer nofollow" target="_blank">{label(domain)}</a> : <span className="wrap-anywhere">{url}</span>;
}

import { HelpTip } from "@atesta/ui/overlay";

/** A document section's heading. On screen its explanation waits behind the help button (less-text spec);
 *  on paper nobody can press one, so the text is printed under the heading. */
export function SectionTitle({ id, title, help }: { id: string; title: string; help: string }) {
  return <>
    <div className="title-with-help"><h2 id={id}>{title}</h2><HelpTip title={title}>{help}</HelpTip></div>
    <p className="print-only text-sm text-muted">{help}</p>
  </>;
}

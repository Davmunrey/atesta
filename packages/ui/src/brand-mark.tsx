/**
 * The Grulla mark (DESIGN.md, "Brand system"; brand-grulla spec): a crane on one leg that keeps watch
 * with a stone in its claw. Decorative beside the live wordmark, so it is hidden from assistive
 * technology. Below 1.5rem the whole bird does not read, and `small` draws its head and the stone.
 * The same geometry lives in public/brand.
 */
export function BrandMark({ className, small = false }: { className?: string; small?: boolean }) {
  const name = `brand-mark${className ? ` ${className}` : ""}`;
  if (small) return <svg className={name} viewBox="14 9 86 86" aria-hidden="true" focusable="false">
    <path fill="none" stroke="currentColor" strokeWidth="17" d="M30 104C30 78 58 72 44 34" />
    <path fill="currentColor" d="M35.5 38C32 16 52 8 65 20L97 38C85 43 73 44.5 62 42.5C54 52 38 52 35.5 38Z" />
    <circle className="brand-stone" cx="74" cy="72" r="13" />
  </svg>;
  return <svg className={name} viewBox="2 5 95 95" aria-hidden="true" focusable="false">
    <path fill="currentColor" d="M4 60C20 44 38 38 54 41C62 42.500 69 47 69 54C69 64 58 70 45 69.500C38 69.200 34 66.500 29 66.500C23 66.500 19 71 12 74C14 69 16 67 19 65C14 65.500 9 67.500 3 71C6 65 10 62.500 14 61C10.500 60.500 7.500 60.500 4 60Z"/>
    <path fill="none" stroke="currentColor" strokeWidth="6.500" strokeLinecap="round" d="M58 57C81 47 60 32 68 17"/>
    <path fill="currentColor" d="M64.700 18C64 11 71 7.500 76 11.500L95 19.500C89 21 80 21.500 74 20.500C71 24 65.500 23 64.700 18Z"/>
    <g fill="none" stroke="currentColor" strokeWidth="4.500" strokeLinecap="round" strokeLinejoin="round">
    <path d="M43 67V94M43 94H51"/>
    <path d="M53 66L70 71L64 79"/>
    </g>
    <circle className="brand-stone" cx="63" cy="83" r="6.8" />
  </svg>;
}

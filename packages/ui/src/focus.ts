"use client";

import { type RefObject, useEffect, useRef } from "react";

const FIELD = "form :is(input, select, textarea):enabled:not([type=hidden])";

/** True when the focused control left the page and the browser fell back to the document. */
export const focusIsLost = () => !document.activeElement || document.activeElement === document.body;

/**
 * Keeps a keyboard user's place when a button gives way to the form it opens, and back
 * (keyboard-and-screen-reader spec). Put the ref on an element that holds both, and
 * `data-opens-form` on the button. Opening focuses the first field; closing focuses the button that
 * came back. It acts only when focus was lost, so it never takes it from where the person moved.
 */
export function useFormFocus<T extends HTMLElement>(open: boolean): RefObject<T | null> {
  const scope = useRef<T>(null);
  const before = useRef(open);
  const moving = useRef(false);
  useEffect(() => { // on every render: after a save the button may come back a render later than the form left
    if (before.current !== open) { before.current = open; moving.current = true; }
    if (!moving.current) return;
    const first = scope.current?.querySelector<HTMLElement>(open ? FIELD : "[data-opens-form]");
    if (!first) return;
    moving.current = false;
    if (!focusIsLost()) return;
    // In a radio group the chosen option is the one Tab would reach.
    const chosen = first instanceof HTMLInputElement && first.type === "radio"
      ? [...scope.current!.querySelectorAll<HTMLInputElement>("input[type=radio]")].find((r) => r.name === first.name && r.checked) : null;
    (chosen ?? first).focus();
  });
  return scope;
}

"use client";

import { useSyncExternalStore } from "react";

type Message = { text: string; id: number };
let message: Message = { text: "", id: 0 };
let clear: ReturnType<typeof setTimeout> | undefined;
const listeners = new Set<() => void>();
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const show = (text: string) => { message = { text, id: message.id + 1 }; for (const l of listeners) l(); };

/** Says a result to a screen reader when the page itself shows it, such as a form that closed after
 *  saving. The words leave after a few seconds, so nobody meets them later while reading the page. */
export function announce(text: string) {
  clearTimeout(clear);
  show(text);
  clear = setTimeout(() => show(""), 5000);
}

/** The one status region `announce` speaks through. It is always in the page, because a region that
 *  appears together with its words is often not read. */
export function Announcer() {
  const { text, id } = useSyncExternalStore(subscribe, () => message, () => message);
  return <div role="status" className="sr-only" data-announcer>{text ? <span key={id}>{text}</span> : null}</div>;
}

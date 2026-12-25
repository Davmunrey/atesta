import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { vi } from "vitest";
import en from "../../messages/en.json";
import es from "../../messages/es.json";

// jsdom has no modal dialogs: enough of one to open, close and give the focus back.
if (typeof HTMLDialogElement !== "undefined" && !HTMLDialogElement.prototype.showModal) {
  const openers = new WeakMap<HTMLDialogElement, HTMLElement>();
  HTMLDialogElement.prototype.showModal = function () {
    openers.set(this, document.activeElement as HTMLElement);
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    if (!this.open) return;
    this.open = false;
    openers.get(this)?.focus();
  };
}

export function renderWithProviders(ui: ReactNode, locale: "es" | "en" = "es") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <NextIntlClientProvider locale={locale} messages={locale === "es" ? es : en} timeZone="UTC">
        {ui}
      </NextIntlClientProvider>
    </QueryClientProvider>,
  );
}

/** The buttons that do something: not the "?" that opens an explanation (less-text spec). */
export const actions = () => screen.queryAllByRole("button").filter((b) => !b.classList.contains("help-button"));

type Reply = [status: number, body: unknown];

/**
 * Replaces fetch with canned replies keyed by "METHOD /path". A list is consumed in order and its
 * last reply repeats. Unrouted requests get 404, except
 * the brand, which nobody has set. Returns every request made, in order.
 */
export function stubApi(routes: Record<string, Reply | Reply[]>): Request[] {
  const requests: Request[] = [];
  const queues = new Map(
    Object.entries(routes).map(([key, value]) => [key, Array.isArray(value[0]) ? [...(value as Reply[])] : [value as Reply]]),
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      requests.push(request);
      const { pathname } = new URL(request.url);
      const queue = queues.get(`${request.method} ${pathname}`);
      const unrouted: Reply = request.method === "GET" && pathname.endsWith("/brand") ? [200, null] : [404, {}];
      const [status, body] = (queue && queue.length > 1 ? queue.shift() : queue?.[0]) ?? unrouted;
      return new Response(status === 204 ? null : JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      });
    }),
  );
  return requests;
}

/** What pressing Download saves, by format: the file name and its text (document-downloads spec). */
export async function downloaded(format: string): Promise<{ name: string; text: string }> {
  let bytes: Promise<string> = Promise.resolve("");
  let name = "";
  URL.createObjectURL = (blob) => {
    bytes = new Promise((resolve) => {
      const reader = new FileReader(); // jsdom's Blob has no text()
      reader.onload = () => resolve(reader.result as string);
      reader.readAsText(blob as Blob);
    });
    return "blob:test";
  };
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { name = this.download; });
  fireEvent.change(screen.getByRole("combobox", { name: /^(Formato|Format)$/ }), { target: { value: format } });
  const save = screen.getByRole<HTMLButtonElement>("button", { name: /^(Descargar|Download)$/ });
  await waitFor(() => { if (save.disabled) throw new Error("still waiting for who prepared it"); });
  fireEvent.click(save);
  click.mockRestore();
  return { name, text: await bytes };
}

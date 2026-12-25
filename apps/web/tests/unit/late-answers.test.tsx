// @vitest-environment jsdom
import { act, cleanup, renderHook, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider, focusManager, onlineManager, useQuery } from "@tanstack/react-query";
import { type ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AppLayout from "@/app/(app)/app/layout";
import { FOR_FRAME, usePagePhase, useWaitOver } from "@/lib/late-answers";
import { renderWithProviders } from "./render";

// What would move the page is waited for, never for ever, and never takes back what was shown (issue 700).

vi.mock("next/navigation", () => ({
  usePathname: () => window.location.pathname,
  useSearchParams: () => new URLSearchParams(window.location.search),
  useRouter: () => ({ push: () => {} }),
}));

const me = { id: "synthetic-user", email: "late@example.test", email_verified: true, locale: "es",
  memberships: [{ organization_id: "primary", organization_name: "Synthetic Team", role: "owner" }] };
const SECONDARY = /\/(trial|record-use|audit-questions)$/;

/** Answers who the person is; `secondary` decides what the notices and the menu wait for. */
function stub(secondary: () => Promise<Response>) {
  const asked: string[] = [];
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "https://app.example.test").pathname;
    if (SECONDARY.test(path)) { asked.push(path); return secondary(); }
    return Promise.resolve(path === "/api/v1/me" ? Response.json(me) : Response.json({ detail: "none" }, { status: 404 }));
  }));
  return asked;
}
const never = () => new Promise<Response>(() => {});
const menuSettled = () => screen.getByRole("navigation", { name: "Secciones de la organización", hidden: true }).closest("[data-settled]")!.getAttribute("data-settled");
const phase = (content: HTMLElement) => content.closest("[data-phase]")!.getAttribute("data-phase");

beforeEach(() => window.history.replaceState(null, "", "/app/suppliers?org=primary"));
afterEach(() => { cleanup(); focusManager.setFocused(undefined); vi.useRealTimers(); vi.unstubAllGlobals(); });

it("keeps the page and the menu while a failed answer is asked for again", async () => {
  let answer = () => Promise.resolve(Response.json({ detail: "down" }, { status: 503 }));
  const asked = stub(() => answer());
  renderWithProviders(<AppLayout><input aria-label="Nombre" /></AppLayout>);
  const input = await screen.findByLabelText("Nombre");
  await waitFor(() => expect(menuSettled()).toBe("true"));
  answer = never;
  const before = asked.length;
  act(() => { focusManager.setFocused(false); focusManager.setFocused(true); });
  await waitFor(() => expect(asked.length).toBeGreaterThanOrEqual(before + 3));
  expect(screen.getByLabelText("Nombre")).toBe(input);
  expect(phase(input)).toBe("shown");
  expect(menuSettled()).toBe("true");
});

it("draws the page and the menu without an answer that does not come", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  stub(never);
  renderWithProviders(<AppLayout><h1>Page content</h1></AppLayout>);
  await waitFor(() => expect(menuSettled()).toBe("false"));
  await waitFor(() => expect(phase(screen.getByText("Page content"))).toBe("waiting"));
  expect(screen.getByText("Cargando…")).toBeTruthy();
  await act(() => vi.advanceTimersByTimeAsync(5000));
  expect(phase(screen.getByText("Page content"))).toBe("shown");
  expect(screen.queryByText("Cargando…")).toBeNull();
  expect(menuSettled()).toBe("true");
});

/** A page that asks for `asked` in an app of its own; each name is answered by calling `answer`. */
function opened(first: { key: string; asked: string[]; frame?: string[] }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const waiting = new Map<string, (now: string) => void>();
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const options = (name: string) => ({ queryKey: [name], staleTime: Infinity, queryFn: () => new Promise<string>((done) => { waiting.set(name, done); }) });
  const view = renderHook(({ key, asked, frame = [] }) => {
    const phase = usePagePhase(key);
    useQuery({ ...options(asked[0] ?? "-"), enabled: asked.length > 0 });
    useQuery({ ...options(asked[1] ?? "-"), enabled: asked.length > 1 });
    useQuery({ ...options(frame[0] ?? "-"), enabled: frame.length > 0, ...FOR_FRAME });
    return phase;
  }, { wrapper, initialProps: first });
  return { ...view, answer: async (name: string) => {
    await waitFor(() => expect(waiting.has(name)).toBe(true));
    await act(async () => { waiting.get(name)!("x"); await Promise.resolve(); });
  } };
}

it("waits for what the page asks for, not for what only the menu asks for", async () => {
  const page = opened({ key: "a", asked: ["own", "second"], frame: ["menu"] });
  await waitFor(() => expect(page.result.current).toBe("waiting"));
  await page.answer("own");
  expect(page.result.current).toBe("waiting");
  await page.answer("second");
  await waitFor(() => expect(page.result.current).toBe("shown"));
});

it("does not hide a page whose answers are at hand, nor wait for a page that was left", async () => {
  const page = opened({ key: "a", asked: ["own"] });
  await waitFor(() => expect(page.result.current).toBe("waiting"));
  page.rerender({ key: "b", asked: ["other"] }); // "own" never answers
  await page.answer("other");
  await waitFor(() => expect(page.result.current).toBe("shown"));
  const seen: string[] = [];
  page.rerender({ key: "c", asked: ["other"] });
  seen.push(page.result.current);
  await waitFor(() => { seen.push(page.result.current); expect(page.result.current).toBe("shown"); });
  expect(seen).not.toContain("waiting");
});

it("waits for the connection to come back", async () => {
  onlineManager.setOnline(false);
  try {
    const page = opened({ key: "a", asked: ["own"] });
    await waitFor(() => expect(page.result.current).toBe("waiting"));
    act(() => onlineManager.setOnline(true));
    await page.answer("own");
    await waitFor(() => expect(page.result.current).toBe("shown"));
  } finally { onlineManager.setOnline(true); }
});

it("waits again on coming back to a page after its longest wait was over", async () => {
  vi.useFakeTimers();
  const { result, rerender } = renderHook(({ key }) => useWaitOver(key), { initialProps: { key: "a" } });
  act(() => vi.advanceTimersByTime(5000));
  expect(result.current).toBe(true);
  rerender({ key: "b" });
  act(() => vi.advanceTimersByTime(1000));
  rerender({ key: "a" });
  expect(result.current).toBe(false);
});

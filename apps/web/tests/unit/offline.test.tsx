// @vitest-environment jsdom
import { focusManager, onlineManager, useQuery } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Providers } from "@/app/providers";
import { CreateOrgForm } from "@/components/create-org-form";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Loading } from "@atesta/ui/page-frame";
import { api } from "@/lib/api/client";
import { useTrainingLink } from "@/lib/api/routines";

// Offline, a save fails and says so, and a read waits and says so (launch-readiness spec, #775).
const UNREACHABLE = /^Grulla could not be reached/;

afterEach(() => {
  cleanup();
  onlineManager.setOnline(true);
  focusManager.setFocused(undefined);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function Reads() {
  const query = useQuery({ queryKey: ["x"], queryFn: () => api.GET("/api/v1/me"), retry: false });
  return query.isPending ? <Loading /> : query.isError ? <ErrorMessage error={query.error} /> : null;
}

it("a save and a first load without a network say so at once, and the save is not sent later", async () => {
  const fetch = vi.fn(async (): Promise<Response> => { throw new TypeError("Failed to fetch"); });
  vi.stubGlobal("fetch", fetch);
  onlineManager.setOnline(false);
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  render(<Providers><CreateOrgForm /></Providers>);
  fireEvent.change(screen.getByLabelText("Organization name"), { target: { value: "Acme" } });
  fireEvent.click(screen.getByRole("button", { name: "Create organization" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(UNREACHABLE);
  expect(screen.getByLabelText<HTMLInputElement>("Organization name").value).toBe("Acme");
  const sent = fetch.mock.calls.length;
  onlineManager.setOnline(true);
  await new Promise((done) => setTimeout(done, 50));
  expect(fetch.mock.calls.length).toBe(sent);
  cleanup();

  onlineManager.setOnline(false);
  render(<Providers><Reads /></Providers>);
  expect(screen.getByRole("status").textContent).toMatch(/^There is no connection/);
});

it("a save that left and got no answer is not said to be lost", async () => {
  vi.stubGlobal("fetch", async (): Promise<Response> => { throw new TypeError("Failed to fetch"); });
  render(<Providers><CreateOrgForm /></Providers>);
  fireEvent.change(screen.getByLabelText("Organization name"), { target: { value: "Acme" } });
  fireEvent.click(screen.getByRole("button", { name: "Create organization" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/may or may not have been saved/);
});

it("a read sent as a POST, which keeps its token out of the address, does not talk of saving", async () => {
  vi.stubGlobal("fetch", async (): Promise<Response> => { throw new TypeError("Failed to fetch"); });
  render(<Providers><Link /></Providers>);
  expect((await screen.findByRole("alert")).textContent).toMatch(UNREACHABLE);
  const files = import.meta.glob<string>("../../src/**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true });
  const saves = Object.entries(files).filter(([path, code]) => !path.endsWith(".d.ts") && /queryFn: [^\n]*\bunwrap\(api\.POST/.test(code));
  expect(saves.map(([path]) => path)).toEqual([]);
});

function Link() {
  const link = useTrainingLink("a-token");
  return link.isError ? <ErrorMessage error={link.error} /> : null;
}

function Page() {
  const query = useQuery({ queryKey: ["page"], queryFn: () => api.GET("/api/v1/me"), staleTime: 0, retry: false });
  return query.isError ? <p>failed</p> : query.data ? <input aria-label="Draft" /> : null;
}

it("a page already open is not asked for again offline, and is once the network is back", async () => {
  const fetch = vi.fn(async () => Response.json({}));
  vi.stubGlobal("fetch", fetch);
  render(<Providers><Page /></Providers>);
  fireEvent.change(await screen.findByLabelText("Draft"), { target: { value: "half typed" } });
  onlineManager.setOnline(false);
  fetch.mockRejectedValue(new TypeError("Failed to fetch"));
  focusManager.setFocused(false);
  focusManager.setFocused(true);
  await new Promise((done) => setTimeout(done, 50));
  expect(screen.getByLabelText<HTMLInputElement>("Draft").value).toBe("half typed");
  expect(fetch).toHaveBeenCalledOnce();
  fetch.mockImplementation(async () => Response.json({}));
  onlineManager.setOnline(true);
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
});

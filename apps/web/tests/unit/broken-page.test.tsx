// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import ConsoleError from "@/app/(app)/app/error";
import PublicError from "@/app/error";
import GlobalError from "@/app/global-error";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@atesta/ui/fonts", () => ({ fontVariables: "" })); // next/font runs only in a build
const at = vi.hoisted(() => ({ path: "/app/risks" }));
vi.mock("next/navigation", async (original) => ({ ...(await original<object>()), usePathname: () => at.path }));

beforeEach(() => { at.path = `/app/${Math.random().toString(36).replace(/[^a-z]/g, "")}`; }); // one report per route and page load
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("a broken console page offers a retry and tells the team the page and the kind of error, once", async () => {
  const requests = stubApi({ "POST /api/v1/page-faults": [204, null] });
  const retry = vi.fn();
  const error = new TypeError("Ana's risk: the server room floods");
  const { rerender } = renderWithProviders(<ConsoleError error={error} retry={retry} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("This page stopped working");
  expect(screen.getByRole("link", { name: "Your organizations" }).getAttribute("href")).toBe("/app");
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(retry).toHaveBeenCalledOnce();
  rerender(<></>);
  renderWithProviders(<ConsoleError error={new TypeError("again")} retry={retry} />);
  expect(requests).toHaveLength(1);
  expect(await requests[0]!.json()).toEqual({ kind: "TypeError", route: at.path });
});

it("an error with a name of its own making says only that it is an error", async () => {
  const requests = stubApi({ "POST /api/v1/page-faults": [204, null] });
  renderWithProviders(<ConsoleError error={Object.assign(new Error("x"), { name: "ana@example.com" })} retry={vi.fn()} />);
  expect(await requests[0]!.json()).toEqual({ kind: "Error", route: at.path });
});

it("a public page and a broken root show the message and report nothing", () => {
  const requests = stubApi({});
  for (const Page of [PublicError, GlobalError]) {
    const retry = vi.fn();
    renderWithProviders(<Page error={new Error("secret")} retry={retry} />);
    expect(document.body.textContent).toContain("This page stopped working");
    expect(document.body.textContent).not.toContain("secret");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
    cleanup();
  }
  expect(requests.filter((r) => r.url.includes("page-faults"))).toHaveLength(0);
});

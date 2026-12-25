// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import NotFound from "@/app/not-found";
import { AcceptInvite } from "@/components/accept-invite";
import { PublicHeader } from "@/components/public-header";
import { TrainingConfirm } from "@/components/training-confirm";
import { renderWithProviders, stubApi } from "./render";

// Public pages (ui-polish spec, issue 301).
vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));
beforeEach(() => { sessionStorage.clear(); window.history.replaceState(null, "", "/"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("gives every public page one header: skip link, wordmark home and no language to choose", () => {
  renderWithProviders(<PublicHeader />);
  expect(screen.getByRole("link", { name: "Skip to content" }).getAttribute("href")).toBe("#content");
  expect(screen.getByRole("link", { name: "Back to Grulla home" }).getAttribute("href")).toBe("/");
  expect(screen.queryByRole("navigation", { name: /language/i })).toBeNull();
});

it("frames the 404 page like every public page", () => {
  renderWithProviders(<NotFound />);
  expect(screen.getByRole("link", { name: "Back to Grulla home" })).toBeTruthy();
  expect(screen.getByRole("heading", { level: 1, name: "This page does not exist." })).toBeTruthy();
  expect(document.querySelector("main#content")).toBeTruthy();
});

it("heads a missing invitation link and says what to do", async () => {
  renderWithProviders(<AcceptInvite />);
  expect(await screen.findByRole("heading", { level: 1, name: "Invitation unavailable" })).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toBe("This invitation link is not valid or was already used. Ask for a new invitation.");
});

it("calls a malformed training link invalid, never a form error", async () => {
  window.history.replaceState(null, "", "/training#token=not-a-real-token");
  stubApi({ "POST /api/v1/training/link": [422, { detail: { code: "request.invalid", fields: ["body.token"] } }] });
  renderWithProviders(<TrainingConfirm />);
  expect(await screen.findByRole("heading", { level: 1, name: "Training unavailable" })).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toBe("This training link is not valid. Ask whoever sent it for a new one.");
});

it("heads a missing training link too", async () => {
  renderWithProviders(<TrainingConfirm />);
  expect(await screen.findByRole("heading", { level: 1, name: "Training unavailable" })).toBeTruthy();
});

it("does not blame a good training link when too many people open it at once", async () => {
  window.history.replaceState(null, "", "/training#token=a-good-token");
  stubApi({ "POST /api/v1/training/link": [429, { detail: { code: "request.too_many" } }] });
  renderWithProviders(<TrainingConfirm />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/Wait a few seconds/);
  expect(screen.queryByText("Training unavailable")).toBeNull();
});

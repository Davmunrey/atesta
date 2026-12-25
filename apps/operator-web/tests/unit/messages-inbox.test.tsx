// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Messages } from "@/components/messages";
import { renderAs, stubApi } from "./render";

const address = vi.hoisted(() => ({ query: "" }));
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(address.query) }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); address.query = ""; });

const row = { id: "t1", organization_id: "o1", organization_name: "Alfa", status: "waiting", answer_by: "2026-12-28", last_at: "2026-12-25T10:00:00Z" };
const detail = { ...row, page: "/app/dossier", error_code: null, messages: [{ turn: "question", body: "¿Cómo exporto?", written_at: "2026-12-25T10:00:00Z" }] };

it("lists who waits and until when", async () => {
  stubApi({ "GET /api/v1/support": [200, [row]] });
  renderAs("support", <Messages />);
  const line = within(await screen.findByRole("row", { name: /Alfa/ }));
  expect(line.getByText("Espera respuesta")).toBeTruthy();
  expect(line.getByText("lunes, 28 de diciembre")).toBeTruthy();
  expect(line.getByRole("link").getAttribute("href")).toBe("/messages?id=t1");
});

it("reads one conversation and answers it", async () => {
  address.query = "id=t1";
  const requests = stubApi({ "GET /api/v1/support/t1": [200, detail], "POST /api/v1/support/t1/answers": [201, { ...detail, status: "answered" }] });
  renderAs("support", <Messages />);
  expect(await screen.findByText("¿Cómo exporto?")).toBeTruthy();
  expect(screen.getByText("/app/dossier")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Tu respuesta"), { target: { value: "Desde su página." } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar respuesta" }));
  await vi.waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ body: "Desde su página." });
});

it("is not for billing staff", () => {
  const requests = stubApi({});
  renderAs("billing", <Messages />);
  expect(requests).toHaveLength(0);
  expect(screen.queryByRole("table")).toBeNull();
});

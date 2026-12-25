// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { BrandForClients, BrandPanel, PreparedWith, TopbarBrand } from "@/components/brand";
import { MAX_LOGO, fit, toLogo } from "@/lib/logo";
import { brandable, type Membership } from "@/lib/org";
vi.mock("@/lib/logo", async (original) => { const real = await original<typeof import("@/lib/logo")>(); return { ...real, toLogo: vi.fn(real.toLogo) }; });
import { renderWithProviders, stubApi } from "./render";

// The consultancy's name and logo (consultancy-brand spec).
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const client = (id: string, over: Partial<Membership> = {}): Membership => ({ organization_id: id, organization_name: `Cliente ${id}`, role: "admin", access_expires_on: null, closure_erase_after: null, ...over });
const path = (id: string) => `/api/v1/orgs/${id}/brand`;
const brand = { name: "Consultora Norte", contact: "910 000 000", logo: "iVBORw0KGgo=", set_at: "2026-12-24T10:00:00Z" };

it("shows who prepares the work beside the document, and nothing when there is nobody", async () => {
  stubApi({ [`GET ${path("a")}`]: [200, brand] });
  renderWithProviders(<><PreparedWith orgId="a" /><TopbarBrand orgId="a" /></>);
  const cover = (await screen.findByText("Preparado con")).closest("div")!;
  expect(cover.textContent).toContain("Consultora Norte");
  expect(cover.textContent).toContain("910 000 000");
  expect(cover.querySelector("img")!.getAttribute("src")).toBe("data:image/png;base64,iVBORw0KGgo=");
  expect(screen.getByText("Preparado con Consultora Norte")).toBeTruthy(); // the logo alone says nothing to a screen reader
  cleanup();
  const requests = stubApi({ [`GET ${path("a")}`]: [200, null] });
  renderWithProviders(<PreparedWith orgId="a" />, "en");
  await vi.waitFor(() => expect(requests).toHaveLength(1));
  expect(document.body.textContent).toBe("");
});

it("sets one brand for the clients picked, and keeps the ones that failed ready to try again", async () => {
  const requests = stubApi({ [`GET ${path("a")}`]: [200, null], [`PUT ${path("a")}`]: [200, brand], [`PUT ${path("b")}`]: [403, { detail: { code: "identity.forbidden" } }] });
  renderWithProviders(<BrandForClients clients={["a", "b", "c"].map((id) => client(id))} />);
  fireEvent.change(screen.getByLabelText("Nombre"), { target: { value: "Consultora Norte" } });
  expect((screen.getByRole("button", { name: "Marca al menos un cliente" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Marcar todos" }));
  const box = (id: string) => screen.getByRole("checkbox", { name: `Cliente ${id}` }) as HTMLInputElement;
  fireEvent.click(box("c"));
  fireEvent.click(screen.getByRole("button", { name: "Aplicar a 2 clientes" }));
  expect(await screen.findByText("Guardado en 1 cliente.")).toBeTruthy();
  const failed = screen.getByText(/No se ha podido guardar en 1 cliente/).closest<HTMLElement>("div")!;
  expect(within(failed).getByRole("listitem").textContent).toContain("Cliente b");
  expect(["a", "b", "c"].map((id) => box(id).checked)).toEqual([false, true, false]);
  const written = requests.filter((r) => r.method === "PUT");
  expect(written.map((r) => new URL(r.url).pathname)).toEqual([path("a"), path("b")]);
  expect(await written[0]!.json()).toEqual({ name: "Consultora Norte", contact: "", logo: null });
});

it("keeps what is typed while a picture is redrawn, and only the last picture chosen", async () => {
  const waiting: ((logo: string) => void)[] = [];
  const real = vi.mocked(toLogo).getMockImplementation()!;
  vi.mocked(toLogo).mockImplementation(() => new Promise((done) => waiting.push(done)));
  stubApi({ [`GET ${path("a")}`]: [200, null] });
  renderWithProviders(<BrandForClients clients={[client("a")]} />);
  fireEvent.click(screen.getByRole("button", { name: "Marcar todos" }));
  const file = screen.getByLabelText("Logo (opcional)");
  for (const name of ["slow", "last"]) fireEvent.change(file, { target: { files: [new File(["x"], name)] } });
  fireEvent.change(screen.getByLabelText("Nombre"), { target: { value: "Norte" } });
  expect((screen.getByRole("button", { name: "Aplicar a 1 cliente" }) as HTMLButtonElement).disabled).toBe(true);
  vi.mocked(toLogo).mockImplementation(real);
  waiting[1]!("bGFzdA==");
  await screen.findByRole("button", { name: "Quitar el logo" });
  waiting[0]!("c2xvdw==");
  await new Promise((done) => setTimeout(done));
  expect(document.querySelector("img")!.src).toContain("bGFzdA==");
  expect((screen.getByLabelText("Nombre") as HTMLInputElement).value).toBe("Norte");
  expect((screen.getByRole("button", { name: "Aplicar a 1 cliente" }) as HTMLButtonElement).disabled).toBe(false);
});

it("says that it could not load instead of leaving the name out", async () => {
  stubApi({ [`GET ${path("a")}`]: [[503, {}], [200, brand]] });
  renderWithProviders(<BrandPanel org={client("a", { role: "owner" })} />);
  fireEvent.click(await screen.findByRole("button", { name: "Reintentar" }));
  expect(await screen.findByText("Consultora Norte")).toBeTruthy();
});

it("lets the owner see it in Settings and take it out", async () => {
  const requests = stubApi({ [`GET ${path("a")}`]: [200, brand], [`DELETE ${path("a")}`]: [204, null] });
  renderWithProviders(<BrandPanel org={client("a", { role: "owner" })} />);
  fireEvent.click(await screen.findByRole("button", { name: "Quitar a Consultora Norte" }));
  expect(await screen.findByText("Nadie: los documentos salen solo con el nombre de Atesta.")).toBeTruthy();
  expect(requests.map((r) => r.method)).toEqual(["GET", "DELETE"]);
});

it("offers it only for organizations the person administers", () => {
  const all = [client("a"), client("b", { role: "owner" }), client("c", { role: "member" }), client("d", { role: "auditor" }), client("e", { suspended: true })];
  expect(brandable(all).map((m) => m.organization_id)).toEqual(["a", "b"]);
});

it("fits a picture in the limits without enlarging it, and says when it cannot read one", async () => {
  expect(fit(1600, 400)).toEqual({ width: 800, height: 200 });
  expect(fit(100, 1000)).toEqual({ width: 40, height: 400 });
  expect(fit(50, 20)).toEqual({ width: 50, height: 20 });
  expect(fit(10_000, 1).height).toBe(1);
  expect(MAX_LOGO.bytes).toBe(100_000);
  vi.stubGlobal("createImageBitmap", () => Promise.reject(new Error("not a picture")));
  expect(await toLogo(new Blob(["x"]))).toBeNull();
});

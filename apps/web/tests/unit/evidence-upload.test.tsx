// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ControlEvidence } from "@/components/control-evidence";
import { renderWithProviders, stubApi } from "./render";

const list = "GET /api/v1/orgs/primary/controls/ctl.paper/evidence";
const files = "POST /api/v1/orgs/primary/controls/ctl.paper/evidence/files";
const members = { "GET /api/v1/orgs/primary/members": [200, []] as [number, unknown], "GET /api/v1/orgs/primary/evidence-requests": [200, []] as [number, unknown] };
const uploads = { enabled: true, max_bytes: 25 * 1024 * 1024, extensions: ["csv", "docx", "jpeg", "jpg", "pdf", "png", "txt", "xlsx"] };
const page = (items: unknown[] = [], enabled = true) => ({ total: items.length, items, file_uploads: { ...uploads, enabled } });
const stored = {
  id: "11111111-1111-4111-8111-111111111111", kind: "document", title: "Política de acceso", statement: null, reference_url: null,
  created_by: null, created_at: "2026-11-24T09:00:00Z", collected_at: "2026-11-24T09:00:00Z",
  file: { name: "politica.pdf", media_type: "application/pdf", size_bytes: 345_678, sha256: "a".repeat(64), scan_status: "no_threats_found" },
};
const scanned = (scan_status: string) => ({ ...stored, file: { ...stored.file, scan_status } });
const download = `GET /api/v1/orgs/primary/evidence/${stored.id}/file`;
const pdf = (name = "Política de acceso v2.pdf", size = 12) => new File([new Uint8Array(size)], name, { type: "application/pdf" });

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });
const render = () => renderWithProviders(<ControlEvidence orgId="primary" controlKey="ctl.paper" canRecord />);
const open = () => fireEvent.click(screen.getByRole("button", { name: "View evidence" }));
const choose = (file: File) => fireEvent.change(screen.getByLabelText("File"), { target: { files: [file] } });
async function startUpload() {
  render(); open();
  fireEvent.click(await screen.findByRole("button", { name: "Upload file" }));
}

it("offers uploads only where the API says they work", async () => {
  stubApi({ ...members, [list]: [200, page([], false)] });
  render(); open();
  expect(await screen.findByRole("button", { name: "Record evidence" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Upload file" })).toBeNull();
});

it("states the limits and that files are scanned for malware before a file is chosen", async () => {
  stubApi({ ...members, [list]: [200, page()] });
  await startUpload();
  expect(document.activeElement).toBe(screen.getByLabelText("File"));
  expect(screen.getByText("PDF, PNG, JPG, TXT, CSV, DOCX or XLSX. Up to 25 MB.")).toBeTruthy();
  expect(screen.getByText("Grulla scans each file for malware before it can be downloaded.")).toBeTruthy();
  expect(screen.queryByText(/no lo analiza/)).toBeNull();
  expect(screen.getByLabelText("File").getAttribute("accept")).toBe(".csv,.docx,.jpeg,.jpg,.pdf,.png,.txt,.xlsx");
  expect((screen.getByRole("button", { name: "Upload file" }) as HTMLButtonElement).disabled).toBe(true);
});

it("uploads a file with a title taken from its name and refreshes the list", async () => {
  const calls = stubApi({ ...members, [list]: [[200, page()], [200, page([stored])]], [files]: [201, stored] });
  await startUpload();
  choose(pdf());
  const title = screen.getByLabelText("Evidence name") as HTMLInputElement;
  expect(title.value).toBe("Política de acceso v2");
  fireEvent.change(title, { target: { value: "  Política de acceso  " } });
  fireEvent.click(screen.getByRole("button", { name: "Upload file" }));
  expect(await screen.findByText("File uploaded. The review is decided separately.")).toBeTruthy();
  const sent = await calls.find((c) => c.method === "POST")!.formData();
  expect(sent.get("title")).toBe("Política de acceso");
  expect(String(sent.get("submission_id"))).toMatch(/^[a-f0-9-]{36}$/);
  // jsdom's FormData loses the file name when Node re-parses the request; the e2e test checks it in a browser.
  expect((sent.get("file") as File).size).toBe(12);
  expect(await screen.findByText("politica.pdf")).toBeTruthy();
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Upload file" })));
});

it.each([
  ["a file over the limit", () => Object.defineProperty(pdf(), "size", { value: 25 * 1024 * 1024 + 1 }), "The file is over the 25 MB limit. Reduce or split it before uploading."],
  ["a type outside the list", () => pdf("instalador.exe"), "That file type is not accepted. Upload a PDF, PNG, JPG, TXT, CSV, DOCX or XLSX."],
  ["an empty file", () => pdf("vacio.pdf", 0), "The file is empty. Choose a file with content."],
])("refuses %s before sending anything", async (_, file, message) => {
  const calls = stubApi({ ...members, [list]: [200, page()] });
  await startUpload();
  choose(file());
  expect(within(screen.getByRole("alert")).getByText(message)).toBeTruthy();
  expect((screen.getByRole("button", { name: "Upload file" }) as HTMLButtonElement).disabled).toBe(true);
  expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
});

it("shows the API's reason and keeps the same submission on a retry", async () => {
  const calls = stubApi({ ...members, [list]: [200, page()], [files]: [[503, { detail: { code: "evidence.storage_unavailable" } }], [201, stored]] });
  await startUpload();
  choose(pdf());
  fireEvent.click(screen.getByRole("button", { name: "Upload file" }));
  expect(within(await screen.findByRole("alert")).getByText(/Files cannot be stored or read right now/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Upload file" }));
  await screen.findByText("File uploaded. The review is decided separately.");
  const [first, second] = await Promise.all(calls.filter((c) => c.method === "POST").map((c) => c.formData()));
  expect(first!.get("submission_id")).toBe(second!.get("submission_id"));
});

it("lists an uploaded file with its name, type and size, and downloads it on request", async () => {
  const calls = stubApi({ ...members, [list]: [200, page([stored])], [download]: [200, "synthetic bytes"] });
  const created = vi.fn(() => "blob:synthetic");
  const revoked = vi.fn();
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: created, revokeObjectURL: revoked }));
  const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  render(); open();
  const item = (await screen.findByText("Política de acceso")).closest("li")!;
  expect(within(item).getByText("politica.pdf")).toBeTruthy();
  expect(within(item).getByText(/PDF · 338 kB/)).toBeTruthy();
  expect(within(item).queryByText(/The file is not available from this screen/)).toBeNull();
  fireEvent.click(within(item).getByRole("button", { name: "Download politica.pdf" }));
  await waitFor(() => expect(clicked).toHaveBeenCalledTimes(1));
  expect(created).toHaveBeenCalledTimes(1);
  expect(revoked).toHaveBeenCalledWith("blob:synthetic");
  expect(calls.filter((c) => new URL(c.url).pathname.endsWith("/file"))).toHaveLength(1);
});

it("shows an integrity failure as such, never as a missing file", async () => {
  stubApi({ ...members, [list]: [200, page([stored])], [download]: [409, { detail: { code: "evidence.file_integrity_failed" } }] });
  const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  render(); open();
  const item = (await screen.findByText("Política de acceso")).closest("li")!;
  fireEvent.click(within(item).getByRole("button", { name: "Download politica.pdf" }));
  expect(within(await within(item).findByRole("alert")).getByText(/The stored file no longer matches the one that was recorded, so it is not served/)).toBeTruthy();
  expect(clicked).not.toHaveBeenCalled();
});

it("keeps scan outputs without a download", async () => {
  const scan = { ...stored, id: "scan-1", kind: "scan_output", title: "prowler.ocsf.json", file: null };
  stubApi({ ...members, [list]: [200, page([scan])] });
  render(); open();
  const item = (await screen.findByText("prowler.ocsf.json")).closest("li")!;
  expect(within(item).getByText(/The file is not available from this screen/)).toBeTruthy();
  expect(within(item).queryByRole("button")).toBeNull();
});

// evidence-malware-scanning spec (#431): each file says where its scan stands; only a file the API
// will serve offers "Download".
it.each([
  ["pending", "Being scanned", "pending", /You can download it when the scan finishes, usually within a few minutes/, false],
  ["threats_found", "Blocked: possible malware", "overdue", /Nobody can download it\. Find out where it came from/, false],
  ["unsupported", "Could not be scanned", "missing", /If it is password-protected, upload a copy without a password/, false],
  ["access_denied", "Could not be scanned", "missing", /If it is password-protected, upload a copy without a password/, false],
  ["failed", "Could not be scanned", "missing", /If it is password-protected, upload a copy without a password/, false],
  ["not_scanned", "Not scanned (development environment)", "pending", null, true],
  ["no_threats_found", "No threats found", "done", null, true],
] as const)("shows a %s file as %j and offers a download only when it is served", async (status, label, severity, help, served) => {
  stubApi({ ...members, [list]: [200, page([scanned(status)])] });
  render(); open();
  const item = (await screen.findByText("Política de acceso")).closest("li")!;
  const badge = within(item).getByText(label).closest(".badge")!;
  expect(badge.getAttribute("data-severity")).toBe(severity);
  expect(badge.querySelector("svg")).toBeTruthy(); // icon plus text, never colour alone
  if (help) expect(within(item).getByText(help)).toBeTruthy();
  expect(within(item).queryByRole("button", { name: "Download politica.pdf" }) !== null).toBe(served);
});

it("shows the API's refusal if a file is blocked after the list was loaded", async () => {
  stubApi({ ...members, [list]: [200, page([stored])], [download]: [409, { detail: { code: "evidence.file_malware_found" } }] });
  const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  render(); open();
  const item = (await screen.findByText("Política de acceso")).closest("li")!;
  fireEvent.click(within(item).getByRole("button", { name: "Download politica.pdf" }));
  expect(within(await within(item).findByRole("alert")).getByText(/The malware scan found a possible threat in this file, so it is not served/)).toBeTruthy();
  expect(clicked).not.toHaveBeenCalled();
});

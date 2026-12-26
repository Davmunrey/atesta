import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { unwrap, unwrapRead } from "@atesta/ui/api-error";
import { api } from "./client";
import { useMutation } from "./use-mutation";

// People who work for the organization and have no account (employee-training spec).

export type PersonInput = components["schemas"]["PersonIn"];
export type TrainingPerson = components["schemas"]["PersonOut"];
export type TrainingGuide = components["schemas"]["GuideOut"];
export type EmployeeReport = components["schemas"]["EmployeeReportOut"];

const org = (orgId: string) => ({ params: { path: { org_id: orgId } } });
// As the API reads it: mail carries ASCII addresses only.
const EMAIL = /^[!-;=?A-~]+@[!-;=?A-~]+\.[!-;=?A-~]+$/;

/** One line's cells. Its separator is the first of tab, semicolon and comma found outside quotes, so
 *  "Pérez, Ana";ana@example.com keeps the comma of the name. */
function cellsOf(line: string): string[] {
  const parts = line.match(/"(?:[^"]|"")*"|[^"]+|"/g) ?? [];
  const quoted = (part: string) => part.length > 1 && part.startsWith('"');
  const separator = ["\t", ";", ","].find((s) => parts.some((p) => !quoted(p) && p.includes(s)));
  const cells = [""];
  for (const part of parts) {
    if (quoted(part)) { cells[cells.length - 1] += part.slice(1, -1).replaceAll('""', '"'); continue; }
    const [first = "", ...more] = separator ? part.split(separator) : [part];
    cells[cells.length - 1] += first;
    cells.push(...more);
  }
  return cells.map((c) => c.trim()).filter(Boolean);
}

/** A file's text. Excel in Spain still saves CSV as Windows-1252, as platform/spreadsheet.py knows. */
export function decodeText(bytes: ArrayBuffer): string {
  try { return new TextDecoder("utf-8", { fatal: true }).decode(bytes); } catch { return new TextDecoder("windows-1252").decode(bytes); }
}

/**
 * People from pasted lines or a CSV read in the browser: name, email and team in any order, since the email says
 * which is which, separated by commas, semicolons or tabs. "Ana Pérez <ana@example.com>" is read too. A first line
 * with no email is a header; any other line without one is given back by its number. Nothing is uploaded.
 */
export function parsePeople(text: string): { people: PersonInput[]; bad: number[] } {
  const people = new Map<string, PersonInput>();
  const bad: number[] = [];
  const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/);
  lines.forEach((raw, i) => {
    if (!raw.trim()) return;
    const cells = cellsOf(raw).flatMap((c) => /^(.*)<([^<>]*)>$/.exec(c)?.slice(1).map((p) => p.trim()).filter(Boolean) ?? [c]);
    const at = cells.findIndex((c) => EMAIL.test(c));
    const rest = cells.filter((_, n) => n !== at);
    if (at === -1 || rest.length === 0) {
      if (at !== -1 || people.size > 0 || bad.length > 0 || cells.length < 2) bad.push(i + 1);
      return;
    }
    const email = cells[at]!.toLowerCase();
    people.set(email, { full_name: rest[0]!.slice(0, 200), email, team: (rest[1] ?? "").slice(0, 100) });
  });
  return { people: [...people.values()], bad };
}

export function useTrainingPeople(orgId: string) {
  return useQuery({ queryKey: ["training-people", orgId], queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/training-people", org(orgId))) });
}

export function useTrainingGuides(orgId: string) {
  return useQuery({ queryKey: ["training-guides", orgId], staleTime: Infinity, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/training-guides", org(orgId))) });
}

function useEmployeeMutation<I, O>(orgId: string, fn: (input: I) => Promise<O>, onSuccess?: (data: O) => unknown) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess,
    onSettled: () => Promise.all(["training-people", "training", "employee-reports", "incidents", "routines-due"].map((key) => client.invalidateQueries({ queryKey: [key, orgId] }))),
  });
}

export function useAddPeople(orgId: string) {
  return useEmployeeMutation(orgId, (people: PersonInput[]) => unwrap(api.POST("/api/v1/orgs/{org_id}/training-people", { ...org(orgId), body: { people } })));
}

export function useRemovePerson(orgId: string) {
  return useEmployeeMutation(orgId, (id: string) => unwrap(api.DELETE("/api/v1/orgs/{org_id}/training-people/{person_id}", { params: { path: { org_id: orgId, person_id: id } } })));
}

export function useEmployeeReports(orgId: string) {
  return useQuery({ queryKey: ["employee-reports", orgId], queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/employee-reports", org(orgId))) });
}

/** The first link, or a new one in place of it. */
export function useOpenReportLink(orgId: string) {
  return useEmployeeMutation(orgId, () => unwrap(api.POST("/api/v1/orgs/{org_id}/employee-reports/link", org(orgId))));
}

export function useCloseReportLink(orgId: string) {
  return useEmployeeMutation(orgId, () => unwrap(api.DELETE("/api/v1/orgs/{org_id}/employee-reports/link", org(orgId))));
}

const report = (orgId: string, id: string) => ({ params: { path: { org_id: orgId, report_id: id } } });

/** `onCreated` belongs to the hook: the refreshed list removes the report's row, and with it any
 *  callback given to `mutate`. */
export function useReportIncident(orgId: string, id: string, onCreated: (incident: { id: string }) => void) {
  return useEmployeeMutation(orgId, (body: components["schemas"]["IncidentIn"]) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/employee-reports/{report_id}/incident", { ...report(orgId, id), body })), onCreated);
}

export function useDismissReport(orgId: string, id: string) {
  return useEmployeeMutation(orgId, (note: string) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/employee-reports/{report_id}/dismissal", { ...report(orgId, id), body: { note } })));
}

/** The public link (no account): the token goes in the body, never in a URL. */
export function useReportLink(token: string | null) {
  return useQuery({
    queryKey: ["report-link", token], retry: false, enabled: token !== null,
    staleTime: Infinity, // read once: a later answer, or a failure, must not take the page away from who is on it
    queryFn: () => unwrapRead(api.POST("/api/v1/employee-reports/link", { body: { token: token ?? "" } })),
  });
}

export function useSendReport() {
  return useMutation({ mutationFn: (body: components["schemas"]["EmployeeReportIn"]) => unwrap(api.POST("/api/v1/employee-reports", { body })) });
}

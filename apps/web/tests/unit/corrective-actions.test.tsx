// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { type ReactNode, useEffect, useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { CorrectiveActions, TrackedItem } from "@/components/corrective-actions";
import { MyWorkView } from "@/components/my-work-view";
import type { Role } from "@/lib/permissions";
import type { CorrectiveAction } from "@/lib/api/corrective-actions";
import { renderWithProviders, stubApi } from "./render";

const base = "/api/v1/orgs/primary/frameworks/synthetic_alpha/corrective-actions";
const members = [{ user_id: "u-ana", email: "ana@example.test", display_name: "Ana", role: "member" },
  { user_id: "u-leo", email: "leo@example.test", display_name: "Leo", role: "member" },
  { user_id: "u-audit", email: "auditor@example.test", display_name: "Auditora", role: "auditor" }];
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const action = (id: string, over: Partial<CorrectiveAction> = {}): CorrectiveAction => {
  const now = { status: "open" as const, owner_user_id: null, starts_on: null, due_on: null, created_by: "u-ana", ...over };
  return { id, title: `Acción ${id}`, detail: "", requirement_code: null, created_at: "2026-11-20T10:00:00Z", ...now,
    history: [{ status: now.status, owner_user_id: now.owner_user_id, starts_on: now.starts_on, due_on: now.due_on, note: "", recorded_by: "u-ana", recorded_at: "2026-11-20T10:00:00Z" }], ...over };
};
const show = (list: CorrectiveAction[], who: { canEdit: boolean; role: Role; userId: string }) => {
  const requests = stubApi({ [`GET ${base}`]: [200, list], "GET /api/v1/orgs/primary/members": [200, members],
    [`POST ${base}`]: [201, action("new")], [`POST ${base}/a/close`]: [201, action("a")], [`POST ${base}/a/plan`]: [201, action("a")] });
  renderWithProviders(<CorrectiveActions orgId="primary" frameworkKey="synthetic_alpha" codes={["R1", "R2"]} {...who} />);
  return requests;
};
const posted = (requests: Request[]) => vi.waitFor(() => { const r = requests.find((q) => q.method === "POST"); if (!r) throw new Error("no post"); return r; });
const admin = { canEdit: true, role: "admin" as const, userId: "u-admin" };

it("adds an action with its measure, owner and date", async () => {
  const requests = show([], admin);
  expect(await screen.findByText("There are no corrective actions yet.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Add action" }));
  fireEvent.change(screen.getByLabelText("What has to be corrected"), { target: { value: "Activar MFA" } });
  fireEvent.change(screen.getByLabelText("Measure"), { target: { value: "R2" } });
  await screen.findByRole("option", { name: "Ana" });
  expect(screen.queryByRole("option", { name: "Auditora" })).toBeNull(); // an auditor cannot close it
  fireEvent.change(screen.getByLabelText("Owner"), { target: { value: "u-ana" } });
  fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2027-01-15" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await (await posted(requests)).json()).toEqual({ title: "Activar MFA", detail: "", requirement_code: "R2", owner_user_id: "u-ana", starts_on: null, due_on: "2027-01-15" });
});

it("shows an open action past its date as overdue, and a closed one with how it was resolved", async () => {
  const done = action("b", { status: "done" });
  done.history = [{ ...done.history[0]!, note: "Hecho el lunes" }, ...action("b").history];
  show([action("a", { due_on: "2026-01-01", owner_user_id: "u-gone" }), done], admin);
  const [late, closed] = await screen.findAllByRole("listitem").then((all) => all.filter((li) => li.parentElement?.className === "action-list"));
  expect(within(late!).getByText("Overdue")).toBeTruthy();
  expect(await within(late!).findByText(/Former member/)).toBeTruthy();
  expect(within(closed!).getAllByText("Hecho el lunes")[0]).toBeTruthy();
  expect(within(closed!).getByText("History: 2 changes")).toBeTruthy();
  expect(within(closed!).getByRole("button", { name: "Reopen: Acción b" })).toBeTruthy();
});

it("lets the owner close their own action as done and nothing else", async () => {
  const requests = show([action("a", { owner_user_id: "u-ana" }), action("b")], { canEdit: false, role: "member", userId: "u-ana" });
  fireEvent.click(await screen.findByRole("button", { name: "Finish: Acción a" }));
  expect(screen.queryByRole("button", { name: /Acción b|Change|Add/ })).toBeNull();
  expect(screen.queryByRole("radio")).toBeNull();
  fireEvent.change(screen.getByLabelText("What was done, or why it was dropped"), { target: { value: "Activado" } });
  fireEvent.click(screen.getByRole("button", { name: "Finish" }));
  expect(await (await posted(requests)).json()).toEqual({ outcome: "done", note: "Activado" });
});

it("lets the owner hand their action on, with its dates as they are", async () => {
  const requests = show([action("a", { owner_user_id: "u-ana", due_on: "2027-01-15" })], { canEdit: false, role: "member", userId: "u-ana" });
  fireEvent.click(await screen.findByRole("button", { name: "Hand over: Acción a" }));
  await screen.findByRole("option", { name: "Leo" });
  expect(screen.queryByRole("option", { name: "Ana" })).toBeNull(); // not to themselves
  expect(screen.queryByLabelText("Due date")).toBeNull();
  fireEvent.change(screen.getByLabelText("Owner"), { target: { value: "u-leo" } });
  fireEvent.change(screen.getByLabelText("Note (optional)"), { target: { value: "Lo lleva sistemas" } });
  fireEvent.click(screen.getByRole("button", { name: "Hand over" }));
  expect(await (await posted(requests)).json()).toEqual({ owner_user_id: "u-leo", note: "Lo lleva sistemas" });
});

it("offers an auditor nothing to do, even on an action in their name", async () => {
  show([action("a", { owner_user_id: "u-audit" })], { canEdit: false, role: "auditor", userId: "u-audit" });
  expect(await screen.findByText("Acción a")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});

it("keeps a former member as owner when only the date changes", async () => {
  const requests = show([action("a", { owner_user_id: "u-gone" })], admin);
  fireEvent.click(await screen.findByRole("button", { name: "Change owner or dates: Acción a" }));
  await screen.findByRole("option", { name: "Former member" });
  fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2027-02-01" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await (await posted(requests)).json()).toEqual({ owner_user_id: "u-gone", starts_on: null, due_on: "2027-02-01", note: "" });
});

it("lists my open actions in Mi trabajo, linked to their detail in the plan", async () => {
  stubApi({ "GET /api/v1/orgs/primary/my-work": [200, []], "GET /api/v1/orgs/primary/my-work/corrective-actions": [200, [
    { id: "a", framework_key: "synthetic_alpha", framework_name: "Synthetic Alpha", requirement_code: "R1", title: "Activar MFA", due_on: "2026-01-01" }]] });
  renderWithProviders(<MyWorkView org={{ organization_id: "primary", organization_name: "Synthetic Team", role: "member", access_expires_on: null }} />);
  const link = await screen.findByRole("link", { name: "Activar MFA" });
  expect(link.getAttribute("href")).toBe("/app/plan?org=primary&task=a");
  expect(screen.getByText("Overdue")).toBeTruthy();
});

it("puts the form away with the state it changed, and keeps the note when the change is refused (#849)", async () => {
  stubApi({ "GET /api/v1/orgs/primary/members": [200, members] });
  type Change = Parameters<typeof TrackedItem>[0]["change"];
  const at = (status: "open" | "done", change: Partial<Change>) => <TrackedItem item={action("a", { status })} origin={null} orgId="primary" {...admin}
    change={{ isPending: false, isError: false, error: null, reset: () => {}, mutate: () => {}, ...change } as Change} />;
  let next: (now: ReactNode) => void = () => {};
  function Shown() { const [now, setNow] = useState<ReactNode>(at("open", {})); useEffect(() => { next = setNow; }, []); return now; }
  renderWithProviders(<Shown />);
  const rerender = (now: ReactNode) => act(() => next(now));
  fireEvent.click(await screen.findByRole("button", { name: "Finish: Acción a" }));
  const note = () => screen.queryByRole<HTMLTextAreaElement>("textbox", { name: "What was done, or why it was dropped" });
  fireEvent.change(note()!, { target: { value: "Activado" } });
  rerender(at("open", { isPending: true }));
  expect(note()).not.toBeNull();
  rerender(at("done", { isPending: true })); // the lists are still being read again
  expect(note()).toBeNull();
  rerender(at("done", { isError: true, error: new Error("refused") } as Partial<Change>)); // somebody else had closed it
  expect(note()!.value).toBe("Activado");
});

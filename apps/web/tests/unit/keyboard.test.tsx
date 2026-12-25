// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { announce, Announcer } from "@atesta/ui/announcer";
import { useFormFocus } from "@atesta/ui/focus";
import { AppShell } from "@atesta/ui/app-shell";
import { PageHeader } from "@atesta/ui/page-frame";
import { renderWithProviders } from "./render";

afterEach(() => { cleanup(); vi.useRealTimers(); });

function Card() {
  const [open, setOpen] = useState(false);
  const scope = useFormFocus<HTMLDivElement>(open);
  return <><button onClick={() => setOpen(false)}>Elsewhere</button><div ref={scope}>
    {open ? <form><input type="radio" name="a" aria-label="No" /><input type="radio" name="a" aria-label="Yes" defaultChecked />
      <button type="button" onClick={() => setOpen(false)}>Cancel</button></form>
      : <button data-opens-form onClick={() => setOpen(true)}>Edit</button>}
  </div></>;
}

it("moves focus into the form that replaces a button, and back (#626)", () => {
  render(<Card />);
  expect(document.activeElement).toBe(document.body); // nothing is focused on arrival
  screen.getByText("Edit").focus();
  fireEvent.click(screen.getByText("Edit"));
  expect(document.activeElement).toBe(screen.getByLabelText("Yes")); // the option Tab would reach
  screen.getByText("Cancel").focus();
  fireEvent.click(screen.getByText("Cancel"));
  expect(document.activeElement).toBe(screen.getByText("Edit"));
});

it("never takes focus from where the person has moved (#626)", () => {
  render(<Card />);
  fireEvent.click(screen.getByText("Edit"));
  screen.getByText("Elsewhere").focus();
  fireEvent.click(screen.getByText("Elsewhere"));
  expect(document.activeElement).toBe(screen.getByText("Elsewhere"));
});

it("announces from a region that is already there, repeats, and then leaves (#626)", () => {
  vi.useFakeTimers();
  render(<Announcer />);
  const region = screen.getByRole("status");
  expect(region.textContent).toBe("");
  act(() => announce("Saved."));
  const first = region.firstChild;
  expect(region.textContent).toBe("Saved.");
  act(() => announce("Saved."));
  expect(region.firstChild).not.toBe(first); // the same words again are new content, so they are read again
  act(() => { vi.advanceTimersByTime(5000); });
  expect(region.textContent).toBe("");
});

it("names the tab after the page's heading, also when Next writes its static title again (#626)", async () => {
  renderWithProviders(<AppShell home="/app" nav={null} navLabel="Secciones" end={null}><PageHeader title="Frameworks" /></AppShell>);
  expect(document.title).toBe("Frameworks · Grulla");
  document.title = "Grulla";
  await waitFor(() => expect(document.title).toBe("Frameworks · Grulla"));
});

// @vitest-environment jsdom
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { useMutation } from "@/lib/api/use-mutation";

/** A write whose answer the test gives by hand. */
function setup() {
  const answers: { resolve: (value: string) => void; reject: (error: Error) => void }[] = [];
  const send = vi.fn<(variables: unknown) => Promise<string>>(() => new Promise<string>((resolve, reject) => { answers.push({ resolve, reject }); }));
  const client = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => useMutation({ mutationFn: send }), { wrapper });
  return { answers, send, result };
}

it("sends the same request once while it is running, and reports its answer once", async () => {
  const { answers, send, result } = setup();
  const done = vi.fn();
  act(() => { result.current.mutate({ name: "Acme" }, { onSuccess: done }); result.current.mutate({ name: "Acme" }, { onSuccess: done }); });
  await waitFor(() => expect(send).toHaveBeenCalled());
  await act(async () => { answers[0]!.resolve("created"); });
  await waitFor(() => expect(result.current.data).toBe("created"));
  expect([send.mock.calls.length, done.mock.calls.length]).toEqual([1, 1]);
});

it("sends two different requests, two files of the same form included", async () => {
  const { send, result } = setup();
  act(() => { result.current.mutate({ id: 1 }); result.current.mutate({ id: 2 }); });
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  act(() => { result.current.mutate({ file: new File(["a"], "a.csv") }); result.current.mutate({ file: new File(["b"], "b.csv") }); });
  await waitFor(() => expect(send).toHaveBeenCalledTimes(4));
});

it("sends the same request again after an error and after an answer", async () => {
  const { answers, send, result } = setup();
  act(() => result.current.mutate("same"));
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1));
  await act(async () => { answers[0]!.reject(new Error("offline")); });
  await waitFor(() => expect(result.current.isError).toBe(true));
  act(() => result.current.mutate("same"));
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  await act(async () => { answers[1]!.resolve("ok"); });
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  act(() => result.current.mutate("same"));
  await waitFor(() => expect(send).toHaveBeenCalledTimes(3));
});

it("guards every write of the console: nothing else uses TanStack's own hook", () => {
  const src = join(import.meta.dirname, "../../src");
  const direct = readdirSync(src, { recursive: true, encoding: "utf8" }).filter((file) => /\.tsx?$/.test(file)
    && /import \{[^}]*\buseMutation\b[^}]*\} from "@tanstack\/react-query"/.test(readFileSync(join(src, file), "utf8")));
  expect(direct).toEqual([join("lib", "api", "use-mutation.ts")]);
});

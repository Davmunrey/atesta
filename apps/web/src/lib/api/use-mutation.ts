import { type DefaultError, type UseMutationOptions, type UseMutationResult, useMutation as useQueryMutation } from "@tanstack/react-query";
import { useRef } from "react";

/** Every write of the console goes through here instead of TanStack's own hook (issue 667). The same
 *  request sent again while the first is running shares its answer: a double click can arrive before
 *  React disables the button, and would otherwise create a second record. A different request, or the
 *  same one after an answer or an error, is sent as usual. */
export function useMutation<TData = unknown, TError = DefaultError, TVariables = void, TContext = unknown>(
  options: UseMutationOptions<TData, TError, TVariables, TContext> & Required<Pick<UseMutationOptions<TData, TError, TVariables, TContext>, "mutationFn">>,
): UseMutationResult<TData, TError, TVariables, TContext> {
  const running = useRef(new Map<string, Promise<TData>>());
  const { mutationFn } = options;
  return useQueryMutation({
    ...options,
    mutationFn: (variables, context) => {
      const key = JSON.stringify(variables, (_, value: unknown) =>
        value instanceof File ? [value.name, value.size, value.lastModified] : value) ?? "";
      const same = running.current.get(key);
      if (same) return same;
      const sent = mutationFn(variables, context).finally(() => running.current.delete(key));
      running.current.set(key, sent);
      return sent;
    },
  });
}

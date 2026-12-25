/**
 * The API error envelope, shared by every Atesta web app (ADR-017, "API conventions"): an error
 * answers `{"detail": {"code": ...}}`, and the app shows the message it keeps for that code.
 */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string | null,
    /** The field a validation error names (`{"detail": {"code": ..., "field": ...}}`), if any. */
    readonly field: string | null = null,
  ) {
    super(code ?? `HTTP ${status}`);
  }
}

// The last error a person saw, for the message they may write about it: a code, never what they were doing.
const RECENT = 10 * 60_000;
let shown: { code: string; at: number } | null = null;

export function rememberShown(error: unknown): void {
  if (error instanceof ApiError) shown = { code: error.code ?? `http_${error.status}`, at: Date.now() };
}

/** The code of the last error shown on this page in the last ten minutes. */
export function shownErrorCode(): string | null {
  return shown && Date.now() - shown.at < RECENT && /^[a-z0-9_.]{1,100}$/.test(shown.code) ? shown.code : null;
}

/** The API's error code from a response body (`{"detail": {"code": ...}}`), if it has one. */
export function errorCode(body: unknown): string | null {
  if (typeof body !== "object" || body === null) return null;
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail !== "object" || detail === null) return null;
  const code = (detail as { code?: unknown }).code;
  return typeof code === "string" ? code : null;
}

/** The field a validation error names, if the body names one. */
export function errorField(body: unknown): string | null {
  const detail = typeof body === "object" && body !== null ? (body as { detail?: unknown }).detail : null;
  const field = typeof detail === "object" && detail !== null ? (detail as { field?: unknown }).field : null;
  return typeof field === "string" ? field : null;
}

type Result<T> = { data?: T; error?: unknown; response: Response };

export async function unwrap<T>(call: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await call;
  if (data === undefined) throw new ApiError(response.status, errorCode(error), errorField(error));
  return data;
}

/** For 204 responses, which carry no body. */
export async function expectOk(call: Promise<{ error?: unknown; response: Response }>): Promise<void> {
  const { error, response } = await call;
  if (!response.ok) throw new ApiError(response.status, errorCode(error), errorField(error));
}

/** Message key for a code: `errors.<code>` when the app's messages (next-intl `useMessages()`)
 *  hold a text for it, the generic message otherwise; never the raw code. Each app's messages
 *  hold one text per code its API returns (tested in the app). */
export function messageKey(code: string | null, messages: object): string {
  if (code === null) return "errors.unknown";
  // Own properties only, read as descriptors: "constructor" or "__proto__" never resolve.
  const text = code.split(".").reduce<unknown>((node, part) =>
    typeof node === "object" && node !== null ? Object.getOwnPropertyDescriptor(node, part)?.value : undefined,
  Object.getOwnPropertyDescriptor(messages, "errors")?.value);
  return typeof text === "string" ? `errors.${code}` : "errors.unknown";
}

/**
 * Query retry policy (ui-polish spec): a 4xx answer will not change on retry, so it shows at
 * once; a server or network failure is retried once, so an error shows within a few seconds.
 */
export function retryQuery(failures: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status < 500) return false;
  return failures < 1;
}

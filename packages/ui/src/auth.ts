export const LOGOUT_URL = "/auth/logout";

/** Sign-in through the API's BFF (web-shell spec; the operator API's is the same, ADR-017). The API re-checks return_to; this only avoids sending junk.
 *  `via` is the provider to go to. */
export function loginUrl(returnTo: string, via?: string): string {
  const params = new URLSearchParams();
  if (returnTo.startsWith("/") && !returnTo.startsWith("//") && !returnTo.includes("\\")) {
    params.set("return_to", returnTo);
  }
  if (via) params.set("via", via);
  return params.size > 0 ? `/auth/login?${params}` : "/auth/login";
}

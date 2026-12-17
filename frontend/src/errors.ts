/** A message a person can act on. fetch() rejects with a TypeError ("Failed to fetch", "Load failed",
 * "NetworkError…") when the server cannot be reached at all; HTTP errors arrive as our own Error messages. */
export function apiErrorMessage(e: unknown, api: string, fallback = 'The request failed.'): string {
  if (e instanceof TypeError) return `Could not reach the NeurIR API at ${api}. Check that the backend is running, then try again.`;
  if (e instanceof Error && e.message) return e.message;
  return fallback;
}

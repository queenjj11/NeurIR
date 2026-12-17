import type { AdaptiveResponse } from './types';

export async function adaptiveSearch(api: string, params: URLSearchParams, signal?: AbortSignal): Promise<AdaptiveResponse> {
  const r = await fetch(`${api}/api/adaptive/search?${params}`, { signal });
  let body: any = null;
  try { body = await r.json(); } catch { /* non-JSON error page */ }
  if (!r.ok) {
    const detail = body?.detail;
    const err = new Error(typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map((d: any) => d.msg).join('; ')
      : `Adaptive search failed (HTTP ${r.status}).`) as Error & { status?: number };
    err.status = r.status;
    throw err;
  }
  return body as AdaptiveResponse;
}

/** Empty uses the same-origin `/api` proxy. Cross-origin hosts set an absolute URL. */
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "/api";

/** Browser requests stay same-origin. Local SSR reaches the Vite proxy over HTTP. */
export function resolveApiUrl(path: string): string {
  const url = `${API_BASE_URL}${path}`;
  return typeof window === "undefined" ? new URL(url, "http://127.0.0.1:5173").href : url;
}

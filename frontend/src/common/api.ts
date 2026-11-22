import { auth } from "./firebase";

// "" in production: Firebase Hosting forwards /api and /auth to Cloud Run on
// the same origin. Locally the Flask dev server on port 5000.
export const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:5000";

// Fired when the backend refuses a call because the site password is needed
// (app/SiteGate.tsx shows the password page again).
export const SITE_LOCKED_EVENT = "refurbish:site-locked";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = await auth.currentUser?.getIdToken();
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    // Sends the site-lock cookie (backend/app/site_lock.py).
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    if (response.status === 401 && body.error === "site_locked") {
      window.dispatchEvent(new Event(SITE_LOCKED_EVENT));
    }
    throw new ApiError(
      body.error ?? `Request failed (${response.status})`,
      response.status,
    );
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

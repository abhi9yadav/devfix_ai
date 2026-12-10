import { auth } from "@/lib/firebase";
import type { ApiEnvelope } from "@/types/api";

function resolveApiBaseUrl(): string {
  const raw = (import.meta.env.VITE_API_BASE_URL || "")
    .trim()
    .replace(/,$/, "")
    .replace(/^["']|["']$/g, "")
    .replace(/\/+$/, "");

  if (!raw) {
    return "http://localhost:8000/api/v1";
  }
  return raw.endsWith("/api/v1") ? raw : `${raw}/api/v1`;
}

export const API_BASE_URL = resolveApiBaseUrl();

export function isMisconfiguredProductionApi(): boolean {
  if (typeof window === "undefined") return false;
  const host = window.location.hostname;
  const isLocalHost = host === "localhost" || host === "127.0.0.1";
  return !isLocalHost && /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?\b/i.test(API_BASE_URL);
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function getAuthToken(forceRefresh = false): Promise<string | null> {
  if (!auth?.currentUser) return null;
  return auth.currentUser.getIdToken(forceRefresh);
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  if (isMisconfiguredProductionApi()) {
    throw new ApiError(
      "VITE_API_BASE_URL was not set when this frontend build was created (still pointing to localhost:8000). Set VITE_API_BASE_URL in Vercel Environment Variables and trigger a fresh Redeploy.",
      0
    );
  }
  const send = async (forceRefresh: boolean) => {
    const token = await getAuthToken(forceRefresh);
    const headers = new Headers(options.headers || {});
    if (!headers.has("Content-Type") && options.body) {
      headers.set("Content-Type", "application/json");
    }
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    return fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
    });
  };

  let response = await send(false);
  if (response.status === 401 && auth?.currentUser) {
    response = await send(true);
  }

  const text = await response.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = null;
  }

  if (!response.ok) {
    const errObj = parsed as { detail?: string; error?: { message?: string }; message?: string } | null;
    const message =
      errObj?.detail ||
      errObj?.error?.message ||
      errObj?.message ||
      `Request failed with status ${response.status}`;
    throw new ApiError(message, response.status);
  }

  const envelope = parsed as ApiEnvelope<T> | null;
  if (envelope && typeof envelope === "object" && "data" in envelope) {
    return envelope.data;
  }
  return parsed as T;
}

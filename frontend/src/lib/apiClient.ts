import { useAuthStore } from "../stores/authStore";
import type { ApiErrorBody, TokenPairResponse } from "../types/api";

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  "/api/v1";

export class ApiClientError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(message: string, status: number, code = "HTTP_ERROR", details?: unknown) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function friendlyFallbackForStatus(status: number): string {
  if (status === 401) return "Please sign in to continue.";
  if (status === 403) return "You don't have permission to access this.";
  if (status === 404) return "We couldn't find what you were looking for.";
  if (status === 409) return "This item already exists.";
  if (status === 413) return "That file is too large. Please try a smaller one.";
  if (status === 422) return "Please check the fields and try again.";
  if (status === 429) return "Too many requests. Please wait a moment and try again.";
  if (status >= 500) return "Something went wrong on our end. Please try again shortly.";
  return "Something went wrong. Please try again.";
}

// Single-flight refresh lock so concurrent 401 responses trigger ONLY one HttpOnly cookie refresh call
let refreshInFlight: Promise<boolean> | null = null;

async function performTokenRefresh(): Promise<boolean> {
  const { setUser, clearSession } = useAuthStore.getState();
  try {
    const res = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
    if (!res.ok) {
      clearSession();
      return false;
    }
    const data = (await res.json()) as TokenPairResponse;
    if (data.user) {
      setUser(data.user);
    }
    return true;
  } catch {
    return false;
  }
}

export function refreshAccessTokenSingleFlight(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = performTokenRefresh().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

export interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  skipAuth?: boolean;
  isFormData?: boolean;
}

async function parseErrorResponse(res: Response): Promise<ApiClientError> {
  try {
    const json = (await res.json()) as Partial<ApiErrorBody> & { detail?: string };
    if (json.error) {
      const msg =
        res.status >= 500
          ? friendlyFallbackForStatus(res.status)
          : json.error.message || friendlyFallbackForStatus(res.status);
      return new ApiClientError(
        msg,
        res.status,
        json.error.code || "HTTP_ERROR",
        res.status < 500 ? json.error.details : undefined,
      );
    }
    if (typeof json.detail === "string" && res.status < 500) {
      return new ApiClientError(json.detail, res.status);
    }
  } catch {
    // non-JSON response body
  }
  return new ApiClientError(friendlyFallbackForStatus(res.status), res.status);
}

export async function apiFetch<T>(
  path: string,
  options: RequestOptions = {},
  _retried = false,
): Promise<T> {
  const { body, skipAuth = false, isFormData = false, headers: rawHeaders, ...rest } = options;
  const headers = new Headers(rawHeaders);

  if (!isFormData && body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...rest,
      credentials: "include",
      headers,
      body: isFormData
        ? (body as FormData)
        : body !== undefined
          ? JSON.stringify(body)
          : undefined,
    });
  } catch {
    throw new ApiClientError("Couldn't reach the server. Check your connection and try again.", 0, "NETWORK_ERROR");
  }

  if (res.status === 401 && !skipAuth && !_retried && !path.includes("/auth/refresh")) {
    const refreshed = await refreshAccessTokenSingleFlight();
    if (refreshed) {
      return apiFetch<T>(path, options, true);
    }
  }

  if (!res.ok) {
    throw await parseErrorResponse(res);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return (await res.json()) as T;
}

export interface SseEventHandlers {
  onStatus?: (message: string) => void;
  onMeta?: (meta: { mode: string; note_id?: string }) => void;
  onChunk?: (text: string) => void;
  onDone?: (payload: { note: unknown }) => void;
  onError?: (err: { code: string; message: string }) => void;
}

async function consumeSseStream(
  res: Response,
  onEvent: (eventName: string, parsed: Record<string, unknown>) => void,
): Promise<void> {
  if (!res.body) return;
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";

    for (const block of blocks) {
      const lines = block.split("\n");
      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of lines) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length === 0) continue;
      try {
        const parsed = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
        onEvent(eventName, parsed);
      } catch {
        // ignore keep-alive fragments
      }
    }
  }
}

export async function streamAiAssist(
  questionId: string,
  payload: Record<string, unknown>,
  handlers: SseEventHandlers,
  signal?: AbortSignal,
  _retried = false,
): Promise<void> {
  const headers = new Headers({
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  });

  let res: Response;
  try {
    res = await fetch(`${API_BASE}/ai/questions/${questionId}/assist`, {
      method: "POST",
      credentials: "include",
      headers,
      body: JSON.stringify(payload),
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") return;
    handlers.onError?.({
      code: "NETWORK_ERROR",
      message: "Couldn't reach the study assistant. Please check your connection.",
    });
    return;
  }

  if (res.status === 401 && !_retried) {
    const refreshed = await refreshAccessTokenSingleFlight();
    if (refreshed) {
      return streamAiAssist(questionId, payload, handlers, signal, true);
    }
  }

  if (!res.ok || !res.body) {
    const err = await parseErrorResponse(res);
    handlers.onError?.({ code: err.code, message: err.message });
    return;
  }

  await consumeSseStream(res, (eventName, parsed) => {
    if (eventName === "status") handlers.onStatus?.(String(parsed.message ?? ""));
    else if (eventName === "meta") handlers.onMeta?.(parsed as { mode: string; note_id?: string });
    else if (eventName === "chunk") handlers.onChunk?.(String(parsed.text ?? ""));
    else if (eventName === "done") handlers.onDone?.(parsed as { note: unknown });
    else if (eventName === "error")
      handlers.onError?.({
        code: String(parsed.code ?? "AI_ERROR"),
        message: String(parsed.message ?? "Couldn't generate an explanation right now."),
      });
  });
}

export interface NotificationStreamHandlers {
  onNotification?: (payload: { notification: unknown; unread_count: number }) => void;
  onAiJob?: (payload: {
    job_id: string;
    folder_id: string;
    status: string;
    stage_message: string;
    progress_step: number;
    total_steps: number;
    valid_count: number;
  }) => void;
  onAnkiImport?: (payload: {
    status: string;
    inserted: number;
    total: number;
    folder_id?: string | null;
    message: string;
  }) => void;
  onReady?: () => void;
}

export async function streamNotifications(
  handlers: NotificationStreamHandlers,
  signal: AbortSignal,
): Promise<void> {
  if (!useAuthStore.getState().user) return;
  const res = await fetch(`${API_BASE}/notifications/stream`, {
    method: "GET",
    credentials: "include",
    headers: { Accept: "text/event-stream" },
    signal,
  });

  if (res.status === 401) {
    const refreshed = await refreshAccessTokenSingleFlight();
    if (!refreshed) return;
    throw new Error("AUTH_REFRESHED");
  }

  if (!res.ok || !res.body) {
    throw new Error("STREAM_UNAVAILABLE");
  }

  await consumeSseStream(res, (eventName, parsed) => {
    if (eventName === "ready") handlers.onReady?.();
    else if (eventName === "notification")
      handlers.onNotification?.(parsed as { notification: unknown; unread_count: number });
    else if (eventName === "ai_job")
      handlers.onAiJob?.(
        parsed as {
          job_id: string;
          folder_id: string;
          status: string;
          stage_message: string;
          progress_step: number;
          total_steps: number;
          valid_count: number;
        },
      );
    else if (eventName === "anki_import")
      handlers.onAnkiImport?.(
        parsed as {
          status: string;
          inserted: number;
          total: number;
          folder_id?: string | null;
          message: string;
        },
      );
  });
}

export async function apiFetchBlob(
  path: string,
  options: RequestInit = {},
  _retried = false,
): Promise<{ blob: Blob; filename: string | null }> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...options,
      credentials: "include",
    });
  } catch {
    throw new ApiClientError(
      "Couldn't reach the server. Check your connection and try again.",
      0,
      "NETWORK_ERROR",
    );
  }

  if (res.status === 401 && !_retried) {
    const refreshed = await refreshAccessTokenSingleFlight();
    if (refreshed) {
      return apiFetchBlob(path, options, true);
    }
  }

  if (!res.ok) {
    throw await parseErrorResponse(res);
  }

  const disposition = res.headers.get("content-disposition") || "";
  let filename: string | null = null;
  const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try {
      filename = decodeURIComponent(utf8Match[1].trim().replace(/^["']|["']$/g, ""));
    } catch {
      filename = utf8Match[1].trim();
    }
  } else {
    const asciiMatch = disposition.match(/filename="?([^";]+)"?/i);
    if (asciiMatch?.[1]) {
      filename = asciiMatch[1].trim();
    }
  }

  const blob = await res.blob();
  return { blob, filename };
}

export function resetRefreshLockForTests(): void {
  refreshInFlight = null;
}

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch, resetRefreshLockForTests } from "../lib/apiClient";
import { useAuthStore } from "../stores/authStore";

const SAMPLE_USER = {
  id: "u1",
  name: "Alex",
  email: "alex@example.com",
  role: "user" as const,
  preferences: { theme: "light" as const, reduced_motion: false },
  created_at: new Date().toISOString(),
};

describe("apiClient single-flight cookie refresh lock", () => {
  beforeEach(() => {
    resetRefreshLockForTests();
    useAuthStore.getState().setUser(SAMPLE_USER);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("coalesces 3 concurrent 401 responses into strictly 1 cookie refresh request without Authorization headers", async () => {
    let refreshCalls = 0;
    let refreshed = false;
    const seenCredentials: Array<RequestCredentials | undefined> = [];
    const seenAuthHeaders: Array<string | null> = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      seenCredentials.push(init?.credentials);
      seenAuthHeaders.push(new Headers(init?.headers).get("Authorization"));

      if (url.endsWith("/auth/refresh")) {
        refreshCalls += 1;
        await new Promise((r) => setTimeout(r, 20));
        refreshed = true;
        return new Response(
          JSON.stringify({
            authenticated: true,
            user: SAMPLE_USER,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (refreshed) {
        return new Response(JSON.stringify({ ok: true, url }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ error: { code: "TOKEN_EXPIRED", message: "Expired" } }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      });
    });

    vi.stubGlobal("fetch", fetchMock);

    const results = await Promise.all([
      apiFetch<{ ok: boolean }>("/folders"),
      apiFetch<{ ok: boolean }>("/dashboard"),
      apiFetch<{ ok: boolean }>("/questions"),
    ]);

    expect(refreshCalls).toBe(1);
    expect(results.every((r) => r.ok)).toBe(true);
    expect(seenCredentials.every((c) => c === "include")).toBe(true);
    expect(seenAuthHeaders.every((h) => h === null)).toBe(true);
    expect(useAuthStore.getState().user).toEqual(SAMPLE_USER);
    expect(useAuthStore.getState().authChecked).toBe(true);
  });

  it("clears in-memory session when cookie refresh returns 401", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return new Response(JSON.stringify({ error: { code: "REFRESH_EXPIRED", message: "Expired" } }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ error: { code: "TOKEN_EXPIRED", message: "Expired" } }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      });
    });

    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/folders")).rejects.toThrow();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().authChecked).toBe(true);
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LazyMotion, domAnimation } from "motion/react";
import CreatePage from "../pages/CreatePage";
import LandingPage from "../pages/LandingPage";
import { useAuthStore } from "../stores/authStore";

function makeClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
}

function mockCapabilitiesAndFolders(aiEnabled: boolean) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return new Response(
          JSON.stringify({ status: "ok", ai_enabled: aiEnabled }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/folders")) {
        return new Response(
          JSON.stringify({
            folders: [
              {
                id: "f1",
                name: "Biology",
                parent_id: null,
                ancestors: [],
                path_names: ["Biology"],
                breadcrumb: "Biology",
                depth: 0,
                color: null,
                stats: {
                  direct_total: 0,
                  direct_due: 0,
                  direct_practiced: 0,
                  subtree_total: 0,
                  subtree_due: 0,
                  subtree_practiced: 0,
                },
                created_at: new Date().toISOString(),
                updated_at: new Date().toISOString(),
              },
            ],
            tree: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 200 });
    }),
  );
}

describe("AI feature gating when Gemini key is absent", () => {
  beforeEach(() => {
    useAuthStore.getState().setUser({
      id: "u1",
      name: "Alex",
      email: "alex@example.com",
      role: "user",
      preferences: { theme: "light", reduced_motion: false },
      created_at: new Date().toISOString(),
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("hides AI Generate tab on CreatePage and falls back from ?tab=ai when ai_enabled=false", async () => {
    mockCapabilitiesAndFolders(false);
    render(
      <QueryClientProvider client={makeClient()}>
        <LazyMotion features={domAnimation}>
          <MemoryRouter initialEntries={["/create?tab=ai"]}>
            <CreatePage />
          </MemoryRouter>
        </LazyMotion>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("tab", { name: /Manual Builder/i })).toBeInTheDocument();
    });
    expect(screen.queryByRole("tab", { name: /AI Generate/i })).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Import Anki/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Manual Builder/i })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText(/import JSON and Anki decks\./i)).toBeInTheDocument();
  });

  it("shows AI Generate tab on CreatePage when ai_enabled=true", async () => {
    mockCapabilitiesAndFolders(true);
    render(
      <QueryClientProvider client={makeClient()}>
        <LazyMotion features={domAnimation}>
          <MemoryRouter initialEntries={["/create"]}>
            <CreatePage />
          </MemoryRouter>
        </LazyMotion>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("tab", { name: /AI Generate/i })).toBeInTheDocument();
    });
    expect(screen.getByRole("tab", { name: /Import Anki/i })).toBeInTheDocument();
    expect(screen.getByText(/generate with AI/i)).toBeInTheDocument();
  });

  it("hides Study Assistant marketing copy on LandingPage when ai_enabled=false", async () => {
    useAuthStore.getState().clearSession();
    mockCapabilitiesAndFolders(false);
    render(
      <QueryClientProvider client={makeClient()}>
        <LazyMotion features={domAnimation}>
          <MemoryRouter initialEntries={["/"]}>
            <LandingPage />
          </MemoryRouter>
        </LazyMotion>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Two Ways to Create/i)).toBeInTheDocument();
    });
    expect(screen.queryByText(/Built-In Study Assistant/i)).not.toBeInTheDocument();
  });
});

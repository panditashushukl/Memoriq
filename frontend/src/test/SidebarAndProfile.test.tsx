import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LazyMotion, domMax } from "motion/react";
import { ResponsiveAppShell } from "../components/layout/ResponsiveAppShell";
import { SidebarTooltip } from "../components/layout/SidebarTooltip";
import SettingsPage from "../pages/SettingsPage";
import { useAuthStore } from "../stores/authStore";
import { useUiStore } from "../stores/uiStore";

const SAMPLE_USER = {
  id: "u1",
  name: "Ashutosh Shukla",
  email: "ashutosh.shukla@example.com",
  role: "user" as const,
  preferences: { theme: "light" as const, reduced_motion: false },
  created_at: new Date().toISOString(),
};

describe("Sidebar scroll, tooltip clamping, and Profile forgot-password", () => {
  beforeEach(() => {
    useAuthStore.getState().setUser(SAMPLE_USER);
    useUiStore.setState({ sidebarCollapsed: false });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("places nav items and Folders tree inside a single scrollable region when expanded", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/folders")) {
          return new Response(
            JSON.stringify({ folders: [], tree: [] }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/notifications")) {
          return new Response(
            JSON.stringify({ items: [], unread_count: 0, total: 0, page: 1, page_size: 20 }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response("{}", { status: 200 });
      }),
    );

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <LazyMotion features={domMax}>
          <MemoryRouter initialEntries={["/dashboard"]}>
            <ResponsiveAppShell>
              <div>Workspace</div>
            </ResponsiveAppShell>
          </MemoryRouter>
        </LazyMotion>
      </QueryClientProvider>,
    );

    const scrollRegion = screen.getByTestId("sidebar-scroll-region");
    expect(scrollRegion.className).toContain("overflow-y-auto");
    expect(scrollRegion).toContainElement(screen.getByRole("navigation", { name: "App sections" }));
    expect(scrollRegion).toHaveTextContent("Folders");
  });

  it("clamps profile SidebarTooltip inside the viewport without translateY(-50%) collision", async () => {
    const origInnerHeight = window.innerHeight;
    const origInnerWidth = window.innerWidth;
    Object.defineProperty(window, "innerHeight", { value: 600, configurable: true });
    Object.defineProperty(window, "innerWidth", { value: 900, configurable: true });

    const { container } = render(
      <LazyMotion features={domMax}>
        <SidebarTooltip
          label="Ashutosh Shukla"
          subtitle="ashutosh.shukla@example.com"
          enabled
        >
          <button type="button">AS</button>
        </SidebarTooltip>
      </LazyMotion>,
    );

    const anchor = container.firstElementChild as HTMLElement;
    vi.spyOn(anchor, "getBoundingClientRect").mockReturnValue({
      top: 548,
      bottom: 592,
      left: 16,
      right: 60,
      width: 44,
      height: 44,
      x: 16,
      y: 548,
      toJSON: () => ({}),
    });

    fireEvent.mouseEnter(anchor);

    const tooltip = await screen.findByRole("tooltip");
    expect(tooltip).toHaveTextContent("Ashutosh Shukla");
    expect(tooltip).toHaveTextContent("ashutosh.shukla@example.com");
    expect(tooltip.style.transform).not.toContain("translateY(-50%)");
    const topValue = parseFloat(tooltip.style.top);
    expect(topValue).toBeGreaterThanOrEqual(8);
    expect(topValue + 52).toBeLessThanOrEqual(600 - 8);

    Object.defineProperty(window, "innerHeight", { value: origInnerHeight, configurable: true });
    Object.defineProperty(window, "innerWidth", { value: origInnerWidth, configurable: true });
  });

  it("sends a password reset link from Profile Settings when clicking Forgot password?", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => {
      return new Response(
        JSON.stringify({ message: "If an account exists for that email, a reset link has been sent." }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <LazyMotion features={domMax}>
        <MemoryRouter initialEntries={["/settings"]}>
          <SettingsPage />
        </MemoryRouter>
      </LazyMotion>,
    );

    fireEvent.click(screen.getByTestId("profile-forgot-password-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("profile-reset-link-sent")).toHaveTextContent(
        SAMPLE_USER.email,
      );
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [calledUrl, calledInit] = fetchMock.mock.calls[0];
    expect(String(calledUrl)).toMatch(/\/auth\/forgot-password$/);
    expect(JSON.parse(String(calledInit?.body))).toEqual({ email: SAMPLE_USER.email });
  });
});

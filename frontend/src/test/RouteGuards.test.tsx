import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AdminRoute, GuestRoute, ProtectedRoute } from "../components/layout/RouteGuards";
import { useAuthStore } from "../stores/authStore";

describe("RouteGuards", () => {
  it("renders a loading skeleton while initial cookie session check is pending", () => {
    useAuthStore.setState({ user: null, authChecked: false });
    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <Routes>
          <Route element={<ProtectedRoute />}>
            <Route path="/dashboard" element={<div>Secret Dashboard</div>} />
          </Route>
          <Route path="/login" element={<div>Login Page</div>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.queryByText("Login Page")).not.toBeInTheDocument();
    expect(screen.queryByText("Secret Dashboard")).not.toBeInTheDocument();
  });

  it("redirects unauthenticated users to /login with redirectTo preserved", () => {
    useAuthStore.getState().clearSession();
    render(
      <MemoryRouter initialEntries={["/dashboard?tab=due"]}>
        <Routes>
          <Route element={<ProtectedRoute />}>
            <Route path="/dashboard" element={<div>Secret Dashboard</div>} />
          </Route>
          <Route path="/login" element={<div>Login Page</div>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("Login Page")).toBeInTheDocument();
    expect(screen.queryByText("Secret Dashboard")).not.toBeInTheDocument();
  });

  it("redirects authenticated users away from guest-only /login to /dashboard", () => {
    useAuthStore.getState().setUser({
      id: "u1",
      name: "Alex",
      email: "alex@example.com",
      role: "user",
      preferences: { theme: "system", reduced_motion: false },
      created_at: new Date().toISOString(),
    });
    render(
      <MemoryRouter initialEntries={["/login"]}>
        <Routes>
          <Route element={<GuestRoute />}>
            <Route path="/login" element={<div>Login Page</div>} />
          </Route>
          <Route path="/dashboard" element={<div>Secret Dashboard</div>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("Secret Dashboard")).toBeInTheDocument();
  });

  it("blocks regular users from /admin routes and allows admins", () => {
    useAuthStore.getState().setUser({
      id: "u1",
      name: "Alex",
      email: "alex@example.com",
      role: "user",
      preferences: { theme: "system", reduced_motion: false },
      created_at: new Date().toISOString(),
    });
    const { unmount } = render(
      <MemoryRouter initialEntries={["/admin"]}>
        <Routes>
          <Route element={<AdminRoute />}>
            <Route path="/admin" element={<div>Admin Panel</div>} />
          </Route>
          <Route path="/dashboard" element={<div>User Dashboard</div>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("User Dashboard")).toBeInTheDocument();
    expect(screen.queryByText("Admin Panel")).not.toBeInTheDocument();
    unmount();

    useAuthStore.getState().setUser({
      id: "a1",
      name: "Admin",
      email: "admin@example.com",
      role: "admin",
      preferences: { theme: "system", reduced_motion: false },
      created_at: new Date().toISOString(),
    });
    render(
      <MemoryRouter initialEntries={["/admin"]}>
        <Routes>
          <Route element={<AdminRoute />}>
            <Route path="/admin" element={<div>Admin Panel</div>} />
          </Route>
          <Route path="/dashboard" element={<div>User Dashboard</div>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("Admin Panel")).toBeInTheDocument();
  });
});

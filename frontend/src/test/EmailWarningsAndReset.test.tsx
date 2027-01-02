import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { LazyMotion, domAnimation } from "motion/react";
import SignupPage from "../pages/SignupPage";
import SettingsPage from "../pages/SettingsPage";
import ResetPasswordPage from "../pages/ResetPasswordPage";
import { useAuthStore } from "../stores/authStore";

describe("Authentic email warnings & reset password page", () => {
  it("shows authentic email warning on SignupPage", () => {
    render(
      <LazyMotion features={domAnimation}>
        <MemoryRouter initialEntries={["/signup"]}>
          <SignupPage />
        </MemoryRouter>
      </LazyMotion>,
    );
    expect(screen.getByTestId("authentic-email-warning")).toHaveTextContent(
      /real, authentic email address/i,
    );
  });

  it("shows authentic email warning on SettingsPage email update form", () => {
    useAuthStore.getState().setUser({
      id: "u1",
      name: "Alex",
      email: "alex@example.com",
      role: "user",
      preferences: { theme: "light", reduced_motion: false },
      created_at: new Date().toISOString(),
    });
    render(
      <LazyMotion features={domAnimation}>
        <MemoryRouter initialEntries={["/settings"]}>
          <SettingsPage />
        </MemoryRouter>
      </LazyMotion>,
    );
    const warnings = screen.getAllByTestId("authentic-email-warning");
    expect(warnings).toHaveLength(1);
    expect(warnings[0]).toHaveTextContent(/real, authentic email address/i);
  });

  it("renders password fields on ResetPasswordPage when token query param is present", () => {
    render(
      <LazyMotion features={domAnimation}>
        <MemoryRouter initialEntries={["/reset-password?token=valid_test_token_12345"]}>
          <ResetPasswordPage />
        </MemoryRouter>
      </LazyMotion>,
    );
    expect(screen.getByTestId("reset-pw-new")).toBeInTheDocument();
    expect(screen.getByTestId("reset-pw-confirm")).toBeInTheDocument();
  });

  it("prompts user to request a new link when token is missing on ResetPasswordPage", () => {
    render(
      <LazyMotion features={domAnimation}>
        <MemoryRouter initialEntries={["/reset-password"]}>
          <ResetPasswordPage />
        </MemoryRouter>
      </LazyMotion>,
    );
    expect(screen.getByText(/Request new reset link/i)).toBeInTheDocument();
  });
});

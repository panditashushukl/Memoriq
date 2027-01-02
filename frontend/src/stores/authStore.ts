import { create } from "zustand";
import type { UserOut } from "../types/api";

interface AuthState {
  user: UserOut | null;
  authChecked: boolean;
  setUser: (user: UserOut | null) => void;
  setAuthChecked: (checked: boolean) => void;
  clearSession: () => void;
}

/**
 * In-memory authenticated user state only.
 * Both access and refresh tokens live strictly in HttpOnly cookies managed by the API.
 */
export const useAuthStore = create<AuthState>()((set) => ({
  user: null,
  authChecked: false,
  setUser: (user) => set({ user, authChecked: true }),
  setAuthChecked: (authChecked) => set({ authChecked }),
  clearSession: () => set({ user: null, authChecked: true }),
}));

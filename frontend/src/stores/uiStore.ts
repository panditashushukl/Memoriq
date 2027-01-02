import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { ThemePreference } from "../types/api";

export interface ToastAction {
  label: string;
  to: string;
}

export interface ToastMessage {
  id: string;
  title: string;
  description?: string;
  variant: "info" | "success" | "warning" | "error";
  action?: ToastAction;
}

interface UiState {
  theme: ThemePreference;
  reducedMotion: boolean;
  sidebarCollapsed: boolean;
  mobileFolderDrawerOpen: boolean;
  notificationsDrawerOpen: boolean;
  toasts: ToastMessage[];
  setTheme: (theme: ThemePreference) => void;
  setReducedMotion: (val: boolean) => void;
  toggleSidebar: () => void;
  setMobileFolderDrawerOpen: (open: boolean) => void;
  setNotificationsDrawerOpen: (open: boolean) => void;
  pushToast: (toast: Omit<ToastMessage, "id">) => void;
  dismissToast: (id: string) => void;
}

export function applyThemeToDom(theme: ThemePreference): void {
  if (typeof document === "undefined") return;
  const prefersDark =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  const isDark = theme === "dark" || (theme === "system" && prefersDark);
  document.documentElement.classList.toggle("dark", isDark);
}

export const useUiStore = create<UiState>()(
  persist(
    (set) => ({
      theme: "system",
      reducedMotion: false,
      sidebarCollapsed: false,
      mobileFolderDrawerOpen: false,
      notificationsDrawerOpen: false,
      toasts: [],
      setTheme: (theme) => {
        applyThemeToDom(theme);
        set({ theme });
      },
      setReducedMotion: (reducedMotion) => set({ reducedMotion }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      setMobileFolderDrawerOpen: (mobileFolderDrawerOpen) =>
        set({ mobileFolderDrawerOpen }),
      setNotificationsDrawerOpen: (notificationsDrawerOpen) =>
        set({ notificationsDrawerOpen }),
      pushToast: (toast) => {
        const id = `t_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
        set((s) => ({ toasts: [...s.toasts.slice(-3), { ...toast, id }] }));
        if (typeof window !== "undefined") {
          window.setTimeout(() => {
            set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
          }, toast.action ? 7000 : 4200);
        }
      },
      dismissToast: (id) =>
        set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
    }),
    {
      name: "memoriq-ui",
      partialize: (state) => ({
        theme: state.theme,
        reducedMotion: state.reducedMotion,
        sidebarCollapsed: state.sidebarCollapsed,
      }),
    },
  ),
);

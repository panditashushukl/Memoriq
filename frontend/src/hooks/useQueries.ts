import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../lib/apiClient";
import { useAuthStore } from "../stores/authStore";
import type {
  AdminOverviewOut,
  AdminQuestionListResponse,
  AdminUserFoldersResponse,
  AdminUserListResponse,
  AiNoteListResponse,
  DashboardOut,
  FolderListResponse,
  NotificationListResponse,
  QuestionListResponse,
  SessionHydratedResponse,
} from "../types/api";

export function useAppCapabilitiesQuery() {
  return useQuery({
    queryKey: ["app-capabilities"],
    queryFn: () =>
      apiFetch<{ status: string; ai_enabled: boolean }>("/health", {
        skipAuth: true,
      }),
    staleTime: 60 * 1000,
    gcTime: 10 * 60 * 1000,
    retry: 1,
    refetchOnWindowFocus: false,
  });
}

/** Fail-closed AI availability check driven by backend Gemini key presence. */
export function useAiEnabled(): boolean {
  const { data } = useAppCapabilitiesQuery();
  return data?.ai_enabled === true;
}

export function useFoldersQuery() {
  const user = useAuthStore((s) => s.user);
  return useQuery({
    queryKey: ["folders"],
    queryFn: () => apiFetch<FolderListResponse>("/folders"),
    enabled: Boolean(user),
    staleTime: 5 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
    refetchOnWindowFocus: false,
  });
}

export function useDashboardQuery() {
  const user = useAuthStore((s) => s.user);
  return useQuery({
    queryKey: ["dashboard"],
    queryFn: () => apiFetch<DashboardOut>("/dashboard"),
    enabled: Boolean(user),
    staleTime: 2 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
    refetchOnWindowFocus: false,
  });
}

export interface QuestionsQueryParams {
  folderId?: string;
  includeSubfolders?: boolean;
  practicedOnly?: boolean;
  dueOnly?: boolean;
  type?: "mcq" | "qa" | "";
  lastRating?: "again" | "hard" | "medium" | "easy" | "";
  search?: string;
  page?: number;
  pageSize?: number;
}

export function useQuestionsQuery(params: QuestionsQueryParams, enabled = true) {
  const user = useAuthStore((s) => s.user);
  const sp = new URLSearchParams();
  if (params.folderId) sp.set("folder_id", params.folderId);
  if (params.includeSubfolders) sp.set("include_subfolders", "true");
  if (params.practicedOnly) sp.set("practiced_only", "true");
  if (params.dueOnly) sp.set("due_only", "true");
  if (params.type) sp.set("type", params.type);
  if (params.lastRating) sp.set("last_rating", params.lastRating);
  if (params.search?.trim()) sp.set("search", params.search.trim());
  sp.set("page", String(params.page ?? 1));
  sp.set("page_size", String(params.pageSize ?? 25));

  return useQuery({
    queryKey: ["questions", params],
    queryFn: () => apiFetch<QuestionListResponse>(`/questions?${sp.toString()}`),
    enabled: Boolean(user) && enabled,
    staleTime: 2 * 60 * 1000,
    gcTime: 15 * 60 * 1000,
    refetchOnWindowFocus: false,
  });
}

export function useActiveSessionQuery(enabled = true) {
  const user = useAuthStore((s) => s.user);
  return useQuery({
    queryKey: ["activeSession"],
    queryFn: () => apiFetch<SessionHydratedResponse | null>("/sessions/active?batch_size=20"),
    enabled: Boolean(user) && enabled,
    staleTime: 30 * 1000,
    refetchOnWindowFocus: false,
  });
}

export function useQuestionAiNotesQuery(questionId: string | null | undefined, enabled = true) {
  const user = useAuthStore((s) => s.user);
  return useQuery({
    queryKey: ["question-ai-notes", questionId],
    queryFn: () => apiFetch<AiNoteListResponse>(`/ai/questions/${questionId}/notes`),
    enabled: Boolean(user && questionId && enabled),
    staleTime: 10 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
    refetchOnWindowFocus: false,
  });
}

export function useNotificationsQuery(page = 1, limit = 20) {
  const user = useAuthStore((s) => s.user);
  return useQuery({
    queryKey: ["notifications", page, limit],
    queryFn: () => apiFetch<NotificationListResponse>(`/notifications?page=${page}&limit=${limit}`),
    enabled: Boolean(user),
    staleTime: 30 * 1000,
    refetchOnWindowFocus: false,
  });
}

/* ---------- Admin Queries (strictly gated on admin role) ---------- */

export function useAdminOverviewQuery(enabled = true) {
  const user = useAuthStore((s) => s.user);
  return useQuery({
    queryKey: ["admin", "overview"],
    queryFn: () => apiFetch<AdminOverviewOut>("/admin/overview"),
    enabled: Boolean(user?.role === "admin" && enabled),
    staleTime: 60 * 1000,
  });
}

export function useAdminUsersQuery(params: { search?: string; page?: number; limit?: number }) {
  const user = useAuthStore((s) => s.user);
  const sp = new URLSearchParams();
  if (params.search?.trim()) sp.set("search", params.search.trim());
  sp.set("page", String(params.page ?? 1));
  sp.set("limit", String(params.limit ?? 20));
  return useQuery({
    queryKey: ["admin", "users", params],
    queryFn: () => apiFetch<AdminUserListResponse>(`/admin/users?${sp.toString()}`),
    enabled: Boolean(user?.role === "admin"),
    staleTime: 30 * 1000,
  });
}

export function useAdminUserFoldersQuery(userId: string | undefined) {
  const user = useAuthStore((s) => s.user);
  return useQuery({
    queryKey: ["admin", "user-folders", userId],
    queryFn: () => apiFetch<AdminUserFoldersResponse>(`/admin/users/${userId}/folders`),
    enabled: Boolean(user?.role === "admin" && userId),
    staleTime: 30 * 1000,
  });
}

export function useAdminUserFolderQuestionsQuery(
  userId: string | undefined,
  folderId: string | undefined,
  page = 1,
) {
  const user = useAuthStore((s) => s.user);
  return useQuery({
    queryKey: ["admin", "user-folder-questions", userId, folderId, page],
    queryFn: () =>
      apiFetch<AdminQuestionListResponse>(
        `/admin/users/${userId}/folders/${folderId}/questions?page=${page}&limit=25`,
      ),
    enabled: Boolean(user?.role === "admin" && userId && folderId),
    staleTime: 30 * 1000,
  });
}

export function useAdminQuestionsQuery(params: {
  search?: string;
  type?: "" | "mcq" | "qa";
  userId?: string;
  page?: number;
  limit?: number;
}) {
  const user = useAuthStore((s) => s.user);
  const sp = new URLSearchParams();
  if (params.search?.trim()) sp.set("search", params.search.trim());
  if (params.type) sp.set("type", params.type);
  if (params.userId?.trim()) sp.set("user_id", params.userId.trim());
  sp.set("page", String(params.page ?? 1));
  sp.set("limit", String(params.limit ?? 25));
  return useQuery({
    queryKey: ["admin", "questions", params],
    queryFn: () => apiFetch<AdminQuestionListResponse>(`/admin/questions?${sp.toString()}`),
    enabled: Boolean(user?.role === "admin"),
    staleTime: 30 * 1000,
  });
}

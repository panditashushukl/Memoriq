import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { MotionConfig } from "motion/react";
import CreatePage from "../pages/CreatePage";
import FoldersPage from "../pages/FoldersPage";
import SettingsPage from "../pages/SettingsPage";
import { useAuthStore } from "../stores/authStore";
import { useUiStore } from "../stores/uiStore";
import * as apiClient from "../lib/apiClient";
import * as ankiExport from "../lib/ankiExport";
import type { AnkiImportPreviewResponse, FolderOut } from "../types/api";

const mockFolder: FolderOut = {
  id: "folder_1",
  name: "Algorithms",
  parent_id: null,
  ancestors: [],
  path_names: ["Algorithms"],
  breadcrumb: "Algorithms",
  depth: 0,
  color: null,
  stats: {
    direct_total: 2,
    direct_due: 2,
    direct_practiced: 0,
    subtree_total: 2,
    subtree_due: 2,
    subtree_practiced: 0,
  },
  created_at: new Date().toISOString(),
  updated_at: new Date().toISOString(),
};

const mockPreview: AnkiImportPreviewResponse = {
  preview_token: "ankiprev_abc123",
  expires_at: new Date(Date.now() + 1_800_000).toISOString(),
  source_filename: "dsa.apkg",
  root_folder_names: ["DSA"],
  folders: [
    {
      key: "fld_root",
      name: "DSA",
      parent_key: null,
      path_names: ["DSA"],
      breadcrumb: "DSA",
      depth: 0,
      direct_card_count: 2,
      subtree_card_count: 2,
    },
  ],
  tree: [
    {
      key: "fld_root",
      name: "DSA",
      parent_key: null,
      path_names: ["DSA"],
      breadcrumb: "DSA",
      depth: 0,
      direct_card_count: 2,
      subtree_card_count: 2,
      children: [],
    },
  ],
  cards: [
    {
      key: "c_1",
      folder_key: "fld_root",
      type: "qa",
      front: "What is Big-O?",
      back: "Asymptotic upper bound",
      source_kind: "basic",
      warnings: [],
    },
    {
      key: "c_2",
      folder_key: "fld_root",
      type: "mcq",
      question_text: "BFS uses a ___ structure.",
      options: [
        { id: "o1", text: "Queue", is_correct: true, explanation: "FIFO order." },
        { id: "o2", text: "Stack", is_correct: false, explanation: "" },
      ],
      source_kind: "roundtrip_mcq",
      warnings: [],
    },
  ],
  total_folders: 1,
  total_cards: 2,
  qa_count: 1,
  mcq_count: 1,
  skipped_cards_count: 0,
  skipped_media_count: 1,
  warnings: ["1 image or audio reference(s) were skipped because only text cards are imported."],
};

function renderWithProviders(ui: React.ReactElement, initialRoute = "/create") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return {
    qc,
    ...render(
      <MotionConfig reducedMotion="user">
        <QueryClientProvider client={qc}>
          <MemoryRouter initialEntries={[initialRoute]}>{ui}</MemoryRouter>
        </QueryClientProvider>
      </MotionConfig>,
    ),
  };
}

describe("Anki import & export UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({
      user: {
        id: "u1",
        name: "Learner",
        email: "learner@example.com",
        role: "user",
        preferences: { theme: "light", reduced_motion: true },
        created_at: new Date().toISOString(),
      },
      authChecked: true,
    });
    useUiStore.setState({ toasts: [] });
  });

  it("allows opening Import Anki tab even with zero folders and completes preview → exclude → commit", async () => {
    const user = userEvent.setup();
    const apiSpy = vi.spyOn(apiClient, "apiFetch").mockImplementation(async (path: string) => {
      if (path === "/health") return { status: "ok", ai_enabled: false };
      if (path === "/folders") return { folders: [], tree: [] };
      if (path === "/anki/import/preview") return mockPreview;
      if (path === "/anki/import/commit") {
        return {
          created_folders_count: 1,
          merged_folders_count: 0,
          imported_questions_count: 1,
          skipped_questions_count: 1,
          root_folder_ids: ["new_root_1"],
          primary_folder_id: "new_root_1",
          primary_folder_name: "DSA",
          folder_deltas: [{ folder_id: "new_root_1", total_delta: 1, due_delta: 1, practiced_delta: 0 }],
          notification_created: false,
        };
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { container } = renderWithProviders(<CreatePage />, "/create?tab=anki");

    expect(await screen.findByText(/Drop your Anki/i)).toBeInTheDocument();
    // Ensure zero internal jargon leaks in UI copy
    const lowered = container.textContent?.toLowerCase() ?? "";
    for (const term of ["sqlite", "zstd", "anki21b", "genanki"]) {
      expect(lowered).not.toContain(term);
    }

    const input = screen.getByTestId("anki-file-input");
    const file = new File([new Uint8Array([80, 75, 3, 4])], "dsa.apkg", {
      type: "application/octet-stream",
    });
    await user.upload(input, file);

    expect(await screen.findByTestId("anki-preview-screen")).toBeInTheDocument();
    expect(screen.getByText("What is Big-O?")).toBeInTheDocument();
    expect(screen.getByText("FIFO order.")).toBeInTheDocument();

    // Uncheck the first card to exclude it
    const card1Checkbox = screen.getByTestId("anki-preview-card-c_1").querySelector("input[type='checkbox']") as HTMLInputElement;
    await user.click(card1Checkbox);

    await user.click(screen.getByTestId("anki-commit-button"));

    expect(await screen.findByTestId("anki-import-success")).toBeInTheDocument();
    expect(apiSpy).toHaveBeenCalledWith(
      "/anki/import/commit",
      expect.objectContaining({
        method: "POST",
        body: expect.objectContaining({
          preview_token: "ankiprev_abc123",
          excluded_card_keys: ["c_1"],
        }),
      }),
    );
  });

  it("exposes folder export menu with include subfolders toggle and full library export", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "apiFetch").mockImplementation(async (path: string) => {
      if (path === "/health") return { status: "ok", ai_enabled: false };
      if (path === "/folders") return { folders: [mockFolder], tree: [{ ...mockFolder, children: [] }] };
      throw new Error(`Unexpected path: ${path}`);
    });
    const exportFolderSpy = vi
      .spyOn(ankiExport, "exportFolderToAnki")
      .mockResolvedValue("Algorithms.apkg");
    const exportAllSpy = vi
      .spyOn(ankiExport, "exportLibraryToAnki")
      .mockResolvedValue("memoriq-full-library.apkg");

    renderWithProviders(<FoldersPage />, "/folders");

    const allBtn = await screen.findByTestId("export-all-anki-btn");
    await user.click(allBtn);
    await waitFor(() => expect(exportAllSpy).toHaveBeenCalledTimes(1));

    await user.click(screen.getByLabelText("Actions for Algorithms"));
    const checkbox = screen.getByLabelText("Include subfolders") as HTMLInputElement;
    expect(checkbox.checked).toBe(true);
    await user.click(screen.getByRole("menuitem", { name: /Export Anki Deck/i }));
    await waitFor(() => expect(exportFolderSpy).toHaveBeenCalledWith("folder_1", true));
  });

  it("renders Export Full Library button in Settings → Data & Portability", async () => {
    const user = userEvent.setup();
    const exportAllSpy = vi
      .spyOn(ankiExport, "exportLibraryToAnki")
      .mockResolvedValue("memoriq-full-library.apkg");

    renderWithProviders(<SettingsPage />, "/settings");

    expect(screen.getByTestId("data-portability-section")).toBeInTheDocument();
    await user.click(screen.getByTestId("settings-export-all-anki"));
    await waitFor(() => expect(exportAllSpy).toHaveBeenCalledTimes(1));
  });

  it("pre-selects subfolder destination when navigating to /create?tab=anki&folderId=...", async () => {
    const subFolder: FolderOut = {
      ...mockFolder,
      id: "sub_1",
      name: "Graphs",
      parent_id: "folder_1",
      ancestors: ["folder_1"],
      path_names: ["Algorithms", "Graphs"],
      breadcrumb: "Algorithms > Graphs",
      depth: 1,
    };
    vi.spyOn(apiClient, "apiFetch").mockImplementation(async (path: string) => {
      if (path === "/health") return { status: "ok", ai_enabled: false };
      if (path === "/folders") return { folders: [mockFolder, subFolder], tree: [] };
      throw new Error(`Unexpected path: ${path}`);
    });

    renderWithProviders(<CreatePage />, "/create?tab=anki&folderId=sub_1");

    expect(await screen.findByTestId("anki-destination-label")).toHaveTextContent(
      "Algorithms > Graphs",
    );
    expect(screen.getByTestId("anki-preupload-destination")).toHaveValue("sub_1");
  });

  it("supports moving a folder (filtering descendants) and bulk moving cards inside a subfolder", async () => {
    const user = userEvent.setup();
    const subFolder: FolderOut = {
      ...mockFolder,
      id: "sub_1",
      name: "Graphs",
      parent_id: "folder_1",
      ancestors: ["folder_1"],
      path_names: ["Algorithms", "Graphs"],
      breadcrumb: "Algorithms > Graphs",
      depth: 1,
    };
    const otherFolder: FolderOut = {
      ...mockFolder,
      id: "other_1",
      name: "Systems",
      breadcrumb: "Systems",
      path_names: ["Systems"],
    };
    const sampleCards = [
      {
        id: "q_1",
        folder_id: "folder_1",
        type: "qa" as const,
        front: "Card One",
        back: "Ans One",
        srs: {
          next_due_at: new Date().toISOString(),
          last_rating: null,
          times_practiced: 0,
          last_practiced_at: null,
          is_practiced: false,
        },
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
      {
        id: "q_2",
        folder_id: "folder_1",
        type: "qa" as const,
        front: "Card Two",
        back: "Ans Two",
        srs: {
          next_due_at: new Date().toISOString(),
          last_rating: null,
          times_practiced: 0,
          last_practiced_at: null,
          is_practiced: false,
        },
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
    ];

    const apiSpy = vi.spyOn(apiClient, "apiFetch").mockImplementation(async (path: string) => {
      if (path === "/health") return { status: "ok", ai_enabled: false };
      if (path === "/folders") {
        return {
          folders: [mockFolder, subFolder, otherFolder],
          tree: [
            { ...mockFolder, children: [{ ...subFolder, children: [] }] },
            { ...otherFolder, children: [] },
          ],
        };
      }
      if (path.startsWith("/questions?")) {
        return { items: sampleCards, total: 2, page: 1, page_size: 50, total_pages: 1 };
      }
      if (path === "/folders/folder_1") {
        return { ...mockFolder, parent_id: "other_1", breadcrumb: "Systems > Algorithms" };
      }
      if (path === "/questions/move") {
        return { moved_count: 2, skipped_count: 0, target_folder_id: "other_1", folder_deltas: [] };
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <MotionConfig reducedMotion="user">
        <QueryClientProvider client={qc}>
          <MemoryRouter initialEntries={["/folders/folder_1"]}>
            <Routes>
              <Route path="/folders/:folderId" element={<FoldersPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      </MotionConfig>,
    );

    // Subfolder Import Anki link carries folderId
    const importLink = await screen.findByTestId("folder-import-anki-link");
    expect(importLink).toHaveAttribute("href", "/create?tab=anki&folderId=folder_1");

    // Move folder dialog hides self & descendant (sub_1)
    await user.click(screen.getByTestId("header-move-folder-btn"));
    expect(await screen.findByTestId("move-to-folder-dialog")).toBeInTheDocument();
    expect(screen.queryByTestId("move-dest-folder_1")).not.toBeInTheDocument();
    expect(screen.queryByTestId("move-dest-sub_1")).not.toBeInTheDocument();
    await user.click(screen.getByTestId("move-dest-other_1"));
    await user.click(screen.getByTestId("move-confirm-btn"));
    await waitFor(() =>
      expect(apiSpy).toHaveBeenCalledWith(
        "/folders/folder_1",
        expect.objectContaining({
          method: "PATCH",
          body: { parent_id: "other_1" },
        }),
      ),
    );

    // Bulk select both cards and move to Systems
    await user.click(screen.getByLabelText("Select all"));
    expect(screen.getByTestId("bulk-selection-bar")).toBeInTheDocument();
    await user.click(screen.getByTestId("bulk-move-cards-btn"));
    await user.click(await screen.findByTestId("move-dest-other_1"));
    await user.click(screen.getByTestId("move-confirm-btn"));
    await waitFor(() =>
      expect(apiSpy).toHaveBeenCalledWith(
        "/questions/move",
        expect.objectContaining({
          method: "POST",
          body: { question_ids: ["q_1", "q_2"], target_folder_id: "other_1" },
        }),
      ),
    );
  });
});

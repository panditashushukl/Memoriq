import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { FileJson, FolderPlus, PackagePlus, PenSquare, Sparkles } from "lucide-react";
import { SeoHead } from "../components/seo/SeoHead";
import { ManualQuestionForm } from "../components/create/ManualQuestionForm";
import { JsonImportPanel } from "../components/create/JsonImportPanel";
import { AnkiImportPanel } from "../components/create/AnkiImportPanel";
import { AiBatchGeneratorPanel } from "../components/create/AiBatchGeneratorPanel";
import { useAiEnabled, useFoldersQuery } from "../hooks/useQueries";

type CreateTab = "manual" | "json" | "anki" | "ai";

const ALL_TABS: { id: CreateTab; label: string; icon: typeof PenSquare; requiresAi?: boolean }[] = [
  { id: "manual", label: "Manual Builder", icon: PenSquare },
  { id: "json", label: "JSON Import", icon: FileJson },
  { id: "anki", label: "Import Anki", icon: PackagePlus },
  { id: "ai", label: "AI Generate (0–20)", icon: Sparkles, requiresAi: true },
];

export default function CreatePage() {
  const [params, setParams] = useSearchParams();
  const aiEnabled = useAiEnabled();
  const initialTab = (params.get("tab") as CreateTab) || "manual";
  const defaultFolderId = params.get("folderId") || "";
  const [tab, setTab] = useState<CreateTab>(
    ["manual", "json", "anki", "ai"].includes(initialTab) ? initialTab : "manual",
  );

  useEffect(() => {
    const paramTab = params.get("tab") as CreateTab | null;
    if (paramTab && ["manual", "json", "anki", "ai"].includes(paramTab)) {
      setTab(paramTab);
    }
  }, [params]);

  const { data: foldersData } = useFoldersQuery();
  const folders = foldersData?.folders ?? [];

  const visibleTabs = ALL_TABS.filter((t) => !t.requiresAi || aiEnabled);
  const activeTab: CreateTab = !aiEnabled && tab === "ai" ? "manual" : tab;

  const switchTab = (next: CreateTab) => {
    setTab(next);
    const sp = new URLSearchParams(params);
    sp.set("tab", next);
    setParams(sp, { replace: true });
  };

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6 p-4 sm:p-6 lg:p-8">
      <SeoHead
        title="Create Cards — Memoriq"
        description={
          aiEnabled
            ? "Add multiple-choice or Q/A flashcards manually, import from JSON or Anki decks, or generate study sets with AI."
            : "Add multiple-choice or Q/A flashcards manually or import from JSON and Anki decks."
        }
        noIndex
      />

      <div>
        <h1 className="font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
          Create Studio
        </h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          {aiEnabled
            ? "Build quiz and flashcard sets manually, import JSON or Anki decks, or generate with AI."
            : "Build quiz and flashcard sets manually or import JSON and Anki decks."}
        </p>
      </div>

      <div className="surface-card overflow-hidden">
        <div
          role="tablist"
          aria-label="Creation workflows"
          className={`grid gap-1 border-b border-[var(--border-subtle)] bg-[var(--bg-muted)]/40 p-1.5 ${
            visibleTabs.length === 4 ? "grid-cols-2 sm:grid-cols-4" : "grid-cols-3"
          }`}
        >
          {visibleTabs.map(({ id, label, icon: Icon }) => {
            const active = activeTab === id;
            return (
              <button
                key={id}
                role="tab"
                type="button"
                aria-selected={active}
                onClick={() => switchTab(id)}
                className={`touch-target flex items-center justify-center gap-2 rounded-xl px-2 py-2.5 text-xs font-bold transition sm:text-sm ${
                  active
                    ? "bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-xs"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{label}</span>
              </button>
            );
          })}
        </div>

        <div className="p-5 sm:p-7">
          {activeTab === "anki" ? (
            <AnkiImportPanel folders={folders} defaultFolderId={defaultFolderId} />
          ) : folders.length === 0 ? (
            <div className="py-6 text-center">
              <FolderPlus className="mx-auto mb-3 h-8 w-8 text-[var(--brand)]" />
              <h2 className="text-base font-bold">Create a folder first</h2>
              <p className="mt-1 text-sm text-[var(--text-secondary)]">
                Every card lives inside a folder — or switch to <strong>Import Anki</strong> to create folders automatically from a deck.
              </p>
              <div className="mt-4 flex flex-wrap justify-center gap-2">
                <Link
                  to="/folders"
                  className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-2.5 text-sm font-bold text-white"
                >
                  Go to Folders
                </Link>
                <button
                  type="button"
                  onClick={() => switchTab("anki")}
                  className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-5 py-2.5 text-sm font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-muted)]"
                >
                  <PackagePlus className="h-4 w-4" aria-hidden="true" />
                  Import Anki Deck
                </button>
              </div>
            </div>
          ) : (
            <>
              {activeTab === "manual" && (
                <ManualQuestionForm folders={folders} defaultFolderId={defaultFolderId} />
              )}
              {activeTab === "json" && (
                <JsonImportPanel folders={folders} defaultFolderId={defaultFolderId} />
              )}
              {activeTab === "ai" && aiEnabled && (
                <AiBatchGeneratorPanel folders={folders} defaultFolderId={defaultFolderId} />
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

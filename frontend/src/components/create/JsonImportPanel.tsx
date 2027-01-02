import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { BookOpen, CheckCircle2, FileUp, Upload } from "lucide-react";
import { JsonGuideDrawer } from "./JsonGuideDrawer";
import { ApiClientError, apiFetch } from "../../lib/apiClient";
import { patchFolderAndDashboardDeltas } from "../../lib/cachePatch";
import { JSON_SCHEMA_EXAMPLE_TEXT } from "../../lib/jsonGuide";
import { useUiStore } from "../../stores/uiStore";
import type {
  BulkCreateResponse,
  FolderOut,
  ItemValidationError,
} from "../../types/api";

export function JsonImportPanel({
  folders,
  defaultFolderId,
}: {
  folders: FolderOut[];
  defaultFolderId: string;
}) {
  const queryClient = useQueryClient();
  const pushToast = useUiStore((s) => s.pushToast);

  const [folderId, setFolderId] = useState(defaultFolderId);
  const [rawJson, setRawJson] = useState("");
  const [guideOpen, setGuideOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [itemErrors, setItemErrors] = useState<ItemValidationError[]>([]);
  const [successCount, setSuccessCount] = useState<number | null>(null);

  const selectedFolder = folderId || folders[0]?.id || "";

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setRawJson(text);
    setErrorMsg(null);
    setItemErrors([]);
  };

  const handleImport = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setItemErrors([]);
    setSuccessCount(null);

    if (!selectedFolder) {
      setErrorMsg("Please select a target folder.");
      return;
    }
    if (!rawJson.trim()) {
      setErrorMsg("Paste JSON content or upload a .json file.");
      return;
    }

    const formData = new FormData();
    formData.append("folder_id", selectedFolder);
    formData.append("raw_json", rawJson);

    setSubmitting(true);
    try {
      const res = await apiFetch<BulkCreateResponse>("/questions/import-json", {
        method: "POST",
        body: formData,
        isFormData: true,
      });
      patchFolderAndDashboardDeltas(queryClient, res.folder_deltas, {
        directFolderId: selectedFolder,
      });
      void queryClient.invalidateQueries({ queryKey: ["questions"] });
      setSuccessCount(res.inserted_count);
      setRawJson("");
      pushToast({
        title: `Imported ${res.inserted_count} card(s)`,
        variant: "success",
      });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
        if (Array.isArray(err.details)) {
          setItemErrors(err.details as ItemValidationError[]);
        }
      } else {
        setErrorMsg("Import failed.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-[var(--text-primary)]">
            Bulk JSON Import
          </h2>
          <p className="text-xs text-[var(--text-muted)]">
            Every card is checked carefully before saving to your folder.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setGuideOpen(true)}
          className="touch-target inline-flex items-center gap-2 rounded-xl border border-indigo-400/40 bg-indigo-500/10 px-4 py-2 text-xs font-bold text-indigo-700 transition hover:bg-indigo-500/20 dark:text-indigo-200"
        >
          <BookOpen className="h-4 w-4" aria-hidden="true" />
          JSON Format &amp; AI Prompt Guide
        </button>
      </div>

      <form onSubmit={handleImport} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Target Folder
            </span>
            <select
              value={selectedFolder}
              onChange={(e) => setFolderId(e.target.value)}
              className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm text-[var(--text-primary)] focus:border-[var(--brand)] focus:outline-none"
            >
              {folders.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.breadcrumb}
                </option>
              ))}
            </select>
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Upload `.json` File
            </span>
            <div className="flex min-h-[44px] items-center gap-2 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3.5">
              <FileUp className="h-4 w-4 shrink-0 text-[var(--text-muted)]" aria-hidden="true" />
              <input
                type="file"
                accept=".json,application/json"
                onChange={(e) => void handleFileChange(e)}
                className="w-full text-xs text-[var(--text-secondary)] file:mr-2 file:rounded-lg file:border-0 file:bg-[var(--brand-soft)] file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-[var(--brand-text)]"
              />
            </div>
          </label>
        </div>

        <label className="block space-y-1.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Raw JSON Payload
            </span>
            <button
              type="button"
              onClick={() => setRawJson(JSON_SCHEMA_EXAMPLE_TEXT)}
              className="text-xs font-semibold text-[var(--brand)] hover:underline"
            >
              Load example
            </button>
          </div>
          <textarea
            rows={10}
            value={rawJson}
            onChange={(e) => setRawJson(e.target.value)}
            placeholder={JSON_SCHEMA_EXAMPLE_TEXT}
            className="thin-scroll w-full rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 font-mono text-xs leading-relaxed text-[var(--text-primary)] placeholder:text-[var(--text-muted)]/60 focus:border-[var(--brand)] focus:outline-none"
          />
        </label>

        {successCount !== null && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm font-semibold text-emerald-800 dark:text-emerald-200">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            Successfully imported {successCount} question(s) into the folder.
          </div>
        )}

        {errorMsg && (
          <div
            role="alert"
            className="space-y-2 rounded-2xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-800 dark:text-rose-200"
          >
            <p className="font-semibold">{errorMsg}</p>
            {itemErrors.length > 0 && (
              <ul className="space-y-1 text-xs">
                {itemErrors.map((e, i) => (
                  <li key={i} className="font-mono">
                    Item #{e.index + 1} [{e.field}]: {e.message}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <button
          type="submit"
          disabled={submitting || !selectedFolder}
          className="touch-target inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-6 py-3 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:opacity-50 sm:w-auto"
        >
          <Upload className="h-4 w-4" aria-hidden="true" />
          {submitting ? "Validating & importing…" : "Validate & Import Questions"}
        </button>
      </form>

      <JsonGuideDrawer open={guideOpen} onClose={() => setGuideOpen(false)} />
    </div>
  );
}

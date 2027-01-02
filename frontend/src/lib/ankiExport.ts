import { apiFetchBlob } from "./apiClient";

function triggerBrowserDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function exportFolderToAnki(
  folderId: string,
  includeSubfolders = true,
  fallbackName = "memoriq-deck.apkg",
): Promise<string> {
  const qs = includeSubfolders ? "true" : "false";
  const { blob, filename } = await apiFetchBlob(
    `/anki/export/folder/${encodeURIComponent(folderId)}?include_subfolders=${qs}`,
    { method: "GET" },
  );
  const resolved = filename || fallbackName;
  triggerBrowserDownload(blob, resolved);
  return resolved;
}

export async function exportLibraryToAnki(): Promise<string> {
  const { blob, filename } = await apiFetchBlob("/anki/export/all", {
    method: "GET",
  });
  const resolved = filename || "memoriq-full-library.apkg";
  triggerBrowserDownload(blob, resolved);
  return resolved;
}

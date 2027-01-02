import { apiFetch } from "./apiClient";
import type { ImageOut, ImageSearchResponse, ImageSearchResult } from "../types/api";

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  "/api/v1";

const API_ORIGIN = /^https?:\/\//i.test(API_BASE)
  ? API_BASE.replace(/\/api\/v1$/i, "")
  : "";

export const SAFE_IMAGE_PATH_RE = /^\/api\/v1\/images\/[0-9a-f]{24}$/;
export const MARKDOWN_IMAGE_GLOBAL_RE = /!\[([^\]]*)\]\((\/api\/v1\/images\/[0-9a-f]{24})\)/g;

export interface ParsedImageToken {
  fullMatch: string;
  alt: string;
  path: string;
  id: string;
}

export function resolveImageUrl(path: string): string | null {
  const trimmed = path.trim();
  if (!SAFE_IMAGE_PATH_RE.test(trimmed)) return null;
  return API_ORIGIN ? `${API_ORIGIN}${trimmed}` : trimmed;
}

export function extractImageTokens(text: string | null | undefined): ParsedImageToken[] {
  if (!text) return [];
  const results: ParsedImageToken[] = [];
  const re = new RegExp(MARKDOWN_IMAGE_GLOBAL_RE.source, "g");
  let match: RegExpExecArray | null;
  while ((match = re.exec(text)) !== null) {
    results.push({
      fullMatch: match[0],
      alt: match[1] || "image",
      path: match[2],
      id: match[2].slice("/api/v1/images/".length),
    });
  }
  return results;
}

export function stripImageMarkdown(text: string | null | undefined): string {
  if (!text) return "";
  return text.replace(MARKDOWN_IMAGE_GLOBAL_RE, "").replace(/\s{2,}/g, " ").trim();
}

export function appendImageMarkdown(currentText: string, markdown: string): string {
  const trimmed = currentText.trimEnd();
  if (!trimmed) return markdown;
  return `${trimmed}\n\n${markdown}`;
}

export function removeImageToken(currentText: string, fullMatch: string): string {
  return currentText
    .replace(fullMatch, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export function isAcceptedImageFile(file: File): boolean {
  return ["image/png", "image/jpeg", "image/webp", "image/gif"].includes(file.type);
}

export async function uploadImageFile(file: File, altText?: string): Promise<ImageOut> {
  const formData = new FormData();
  formData.append("file", file);
  if (altText?.trim()) {
    formData.append("alt_text", altText.trim().slice(0, 120));
  }
  return apiFetch<ImageOut>("/images/upload", {
    method: "POST",
    body: formData,
    isFormData: true,
  });
}

export async function searchPublicImages(
  query: string,
  limit = 6,
): Promise<ImageSearchResponse> {
  const params = new URLSearchParams({ q: query.trim(), limit: String(limit) });
  return apiFetch<ImageSearchResponse>(`/images/search?${params.toString()}`);
}

export async function embedImageFromSearchResult(
  result: ImageSearchResult,
  altText?: string,
): Promise<ImageOut> {
  return apiFetch<ImageOut>("/images/embed-url", {
    method: "POST",
    body: {
      image_url: result.image_url,
      alt_text: (altText || result.title || "image").slice(0, 120),
      source_page_url: result.source_page_url ?? null,
      attribution: result.attribution ?? null,
    },
  });
}

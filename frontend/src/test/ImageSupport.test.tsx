import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MotionConfig } from "motion/react";
import { BlankText } from "../components/study/BlankText";
import { QaFlashcard } from "../components/study/QaFlashcard";
import MarkdownRenderer from "../components/study/MarkdownRenderer";
import { ImageFieldToolbar } from "../components/common/ImageFieldToolbar";
import * as apiClient from "../lib/apiClient";
import type { QuestionOut } from "../types/api";

const SAMPLE_ID = "677f1234567890abcdef1234";
const SAMPLE_MD = `![Heart Diagram](/api/v1/images/${SAMPLE_ID})`;

describe("Image support UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders inline images alongside fill-in-the-blank slots and ignores unsafe external URLs", () => {
    render(
      <MotionConfig reducedMotion="user">
        <BlankText
          text={`Look at ${SAMPLE_MD} and fill ___ now. ![Evil](https://evil.example/x.png)`}
        />
      </MotionConfig>,
    );

    const img = screen.getByRole("img", { name: "Heart Diagram" });
    expect(img).toBeInTheDocument();
    expect(img.getAttribute("src")).toContain(`/api/v1/images/${SAMPLE_ID}`);
    expect(screen.getByTestId("fill-blank-slot")).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: "Evil" })).not.toBeInTheDocument();
  });

  it("opens image zoom lightbox on click without flipping QaFlashcard", async () => {
    const user = userEvent.setup();
    const onFlip = vi.fn();
    const question: QuestionOut = {
      id: "q1",
      folder_id: "f1",
      type: "qa",
      front: `Identify this ${SAMPLE_MD}`,
      back: "Human Heart",
      image_ids: [SAMPLE_ID],
      srs: {
        next_due_at: new Date().toISOString(),
        last_rating: null,
        times_practiced: 0,
        last_practiced_at: null,
        is_practiced: false,
      },
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };

    render(
      <MotionConfig reducedMotion="user">
        <QaFlashcard question={question} isFlipped={false} onFlip={onFlip} />
      </MotionConfig>,
    );

    const img = screen.getByRole("img", { name: "Heart Diagram" });
    await user.click(img);

    expect(onFlip).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog", { name: /Image preview: Heart Diagram/i })).toBeInTheDocument();
  });

  it("renders only verified same-origin API images inside MarkdownRenderer", () => {
    render(
      <MarkdownRenderer
        content={`Here is the diagram:\n\n${SAMPLE_MD}\n\n![Blocked](https://evil.example/bad.png)`}
      />,
    );

    expect(screen.getByRole("img", { name: "Heart Diagram" })).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: "Blocked" })).not.toBeInTheDocument();
  });

  it("uploads an image and searches Wikimedia Commons without generation", async () => {
    const user = userEvent.setup();
    let value = "Heart question";
    const onChange = vi.fn((next: string) => {
      value = next;
    });

    vi.spyOn(apiClient, "apiFetch").mockImplementation(async (path: string) => {
      if (path === "/images/upload") {
        return {
          id: SAMPLE_ID,
          url: `/api/v1/images/${SAMPLE_ID}`,
          markdown: SAMPLE_MD,
          content_type: "image/png",
          ext: "png",
          size_bytes: 68,
          original_filename: "heart.png",
          source: "upload",
          created_at: new Date().toISOString(),
        };
      }
      if (path.startsWith("/images/search")) {
        return {
          query: "heart",
          results: [
            {
              title: "Heart Anatomy",
              image_url: "https://upload.wikimedia.org/wikipedia/commons/heart.png",
              thumbnail_url: "https://upload.wikimedia.org/wikipedia/commons/heart.png",
              content_type: "image/png",
              attribution: "Author - CC BY 4.0",
            },
          ],
        };
      }
      if (path === "/images/embed-url") {
        return {
          id: SAMPLE_ID,
          url: `/api/v1/images/${SAMPLE_ID}`,
          markdown: SAMPLE_MD,
          content_type: "image/png",
          ext: "png",
          size_bytes: 68,
          original_filename: "heart.png",
          source: "web_search",
          created_at: new Date().toISOString(),
        };
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    render(
      <MotionConfig reducedMotion="user">
        <ImageFieldToolbar value={value} onChange={onChange} label="front image" />
      </MotionConfig>,
    );

    const fileInput = screen.getByLabelText("Upload front image");
    const pngFile = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], "heart.png", {
      type: "image/png",
    });
    await user.upload(fileInput, pngFile);

    await waitFor(() => {
      expect(onChange).toHaveBeenCalledWith(`Heart question\n\n${SAMPLE_MD}`);
    });

    await user.click(screen.getByRole("button", { name: /Search image/i }));
    expect(screen.getByText(/no image generation/i)).toBeInTheDocument();

    const searchInput = screen.getByPlaceholderText(/human heart diagram/i);
    await user.type(searchInput, "heart");
    await user.click(screen.getByRole("button", { name: /^Search$/i }));

    const resultBtn = await screen.findByRole("button", { name: /Heart Anatomy/i });
    await user.click(resultBtn);

    await waitFor(() => {
      expect(apiClient.apiFetch).toHaveBeenCalledWith(
        "/images/embed-url",
        expect.objectContaining({ method: "POST" }),
      );
    });
  });
});

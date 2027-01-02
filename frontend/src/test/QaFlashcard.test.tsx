import { useState } from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { LazyMotion, domAnimation } from "motion/react";
import { QaFlashcard } from "../components/study/QaFlashcard";
import type { QuestionOut } from "../types/api";

const sampleQa: QuestionOut = {
  id: "qa_1",
  folder_id: "f_1",
  folder_breadcrumb: "Web > HTTP",
  type: "qa",
  front: "What HTTP status code means Created?",
  back: "201 Created",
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

function StatefulQa() {
  const [flipped, setFlipped] = useState(false);
  return (
    <LazyMotion features={domAnimation}>
      <QaFlashcard
        question={sampleQa}
        isFlipped={flipped}
        onFlip={() => setFlipped((f) => !f)}
      />
    </LazyMotion>
  );
}

describe("QaFlashcard", () => {
  it("flips bi-directionally on click and Space key", async () => {
    const user = userEvent.setup();
    render(<StatefulQa />);

    const cardButton = screen.getByRole("button", { name: /flip card/i });
    expect(cardButton).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByTestId("qa-front")).toHaveTextContent("What HTTP status code means Created?");
    expect(screen.getByTestId("qa-back")).toHaveTextContent("201 Created");

    // Flip to back
    await user.click(cardButton);
    expect(cardButton).toHaveAttribute("aria-pressed", "true");

    // Flip back to front via Space key
    await user.keyboard(" ");
    expect(cardButton).toHaveAttribute("aria-pressed", "false");
  });
});

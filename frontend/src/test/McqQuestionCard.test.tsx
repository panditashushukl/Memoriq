import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { LazyMotion, domAnimation } from "motion/react";
import { McqQuestionCard } from "../components/study/McqQuestionCard";
import type { McqCardState } from "../stores/sessionStore";
import type { McqOption, QuestionOut } from "../types/api";

function makeMcq(options: McqOption[], questionText = "In MongoDB, ___ enforces uniqueness."): QuestionOut {
  return {
    id: "q_1",
    folder_id: "f_1",
    folder_breadcrumb: "CS > DBMS",
    type: "mcq",
    question_text: questionText,
    options,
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
}

function StatefulMcqWrapper({
  question,
  onAskWhyWrong,
}: {
  question: QuestionOut;
  onAskWhyWrong?: (id: string) => void;
}) {
  const [state, setState] = useState<McqCardState>("unanswered");
  const [selected, setSelected] = useState<string | null>(null);
  const [wrongIds, setWrongIds] = useState<string[]>([]);

  return (
    <LazyMotion features={domAnimation}>
      <McqQuestionCard
        question={question}
        state={state}
        selectedOptionId={selected}
        wrongOptionIds={wrongIds}
        onAskWhyWrong={onAskWhyWrong}
        onStateChange={(patch) => {
          setState(patch.mcqState);
          if (patch.selectedOptionId !== undefined) setSelected(patch.selectedOptionId);
          if (patch.wrongOptionIds !== undefined) setWrongIds(patch.wrongOptionIds);
        }}
      />
    </LazyMotion>
  );
}

describe("McqQuestionCard", () => {
  it.each([2, 3, 4, 5, 6])("renders %i options cleanly", (count) => {
    const opts: McqOption[] = Array.from({ length: count }, (_, i) => ({
      id: `o${i}`,
      text: `Choice ${i + 1}`,
      is_correct: i === 0,
      explanation: `Exp ${i + 1}`,
    }));
    render(<StatefulMcqWrapper question={makeMcq(opts)} />);
    expect(screen.getAllByTestId(/^mcq-option-/)).toHaveLength(count);
    expect(screen.getByText(`MCQ · ${count} options`)).toBeInTheDocument();
  });

  it("handles Case A (correct pick) and fills ___ blank slot", async () => {
    const user = userEvent.setup();
    const q = makeMcq([
      { id: "a", text: "A unique index", is_correct: true, explanation: "Rejects duplicates." },
      { id: "b", text: "A foreign key", is_correct: false, explanation: "Not native in MongoDB." },
    ]);
    render(<StatefulMcqWrapper question={q} />);

    expect(screen.getByTestId("fill-blank-slot")).not.toHaveTextContent("A unique index");
    await user.click(screen.getByTestId("mcq-option-0"));

    expect(screen.getByTestId("mcq-card")).toHaveAttribute("data-state", "resolved");
    expect(screen.getByTestId("mcq-option-0")).toHaveAttribute("data-correct", "true");
    await waitFor(() => {
      expect(screen.getByTestId("fill-blank-slot")).toHaveTextContent("A unique index");
    });
    expect(screen.getByTestId("mcq-explanation-a")).toHaveTextContent("Rejects duplicates.");
    expect(screen.getByTestId("mcq-explanation-b")).toHaveTextContent("Not native in MongoDB.");
  });

  it("handles Case B1 (wrong -> Try Again -> Correct) without premature reveal", async () => {
    const user = userEvent.setup();
    const onWhyWrong = vi.fn();
    const q = makeMcq([
      { id: "a", text: "Correct option", is_correct: true, explanation: "Right explanation." },
      { id: "b", text: "Wrong option", is_correct: false, explanation: "Wrong explanation." },
    ]);
    render(<StatefulMcqWrapper question={q} onAskWhyWrong={onWhyWrong} />);

    await user.click(screen.getByTestId("mcq-option-1"));
    expect(screen.getByTestId("mcq-card")).toHaveAttribute("data-state", "wrong_attempt");
    expect(screen.queryByTestId("mcq-explanations")).not.toBeInTheDocument();
    expect(screen.getByTestId("mcq-option-0")).not.toHaveAttribute("data-correct");

    await user.click(screen.getByRole("button", { name: /why was my choice wrong/i }));
    expect(onWhyWrong).toHaveBeenCalledWith("b");

    // Retake resets to unanswered without revealing
    await user.click(screen.getByRole("button", { name: /try again/i }));
    expect(screen.getByTestId("mcq-card")).toHaveAttribute("data-state", "unanswered");
    expect(screen.queryByTestId("mcq-explanations")).not.toBeInTheDocument();

    // Now pick correct
    await user.click(screen.getByTestId("mcq-option-0"));
    expect(screen.getByTestId("mcq-card")).toHaveAttribute("data-state", "resolved");
    expect(screen.getByTestId("mcq-explanations")).toBeInTheDocument();
  });

  it("handles Case B2 (wrong -> Reveal Answer) keeping wrong pick red and correct green", async () => {
    const user = userEvent.setup();
    const q = makeMcq([
      { id: "a", text: "Right", is_correct: true, explanation: "Because right." },
      { id: "b", text: "Wrong", is_correct: false, explanation: "Because wrong." },
    ]);
    render(<StatefulMcqWrapper question={q} />);

    await user.click(screen.getByTestId("mcq-option-1"));
    await user.click(screen.getByRole("button", { name: /reveal answer/i }));

    expect(screen.getByTestId("mcq-card")).toHaveAttribute("data-state", "resolved");
    expect(screen.getByTestId("mcq-option-0")).toHaveAttribute("data-correct", "true");
    expect(screen.getByTestId("mcq-option-1")).toHaveAttribute("data-wrong", "true");
    expect(screen.getByTestId("mcq-explanation-a")).toBeInTheDocument();
    expect(screen.getByTestId("mcq-explanation-b")).toBeInTheDocument();
  });

  it("strictly enforces the empty-explanation rule (renders nothing for null/empty/whitespace)", async () => {
    const user = userEvent.setup();
    const mixed = makeMcq([
      { id: "a", text: "Opt A", is_correct: true, explanation: "Only real explanation." },
      { id: "b", text: "Opt B", is_correct: false, explanation: null },
      { id: "c", text: "Opt C", is_correct: false, explanation: "" },
      { id: "d", text: "Opt D", is_correct: false, explanation: "   " },
    ]);
    const { unmount } = render(<StatefulMcqWrapper question={mixed} />);
    await user.click(screen.getByTestId("mcq-option-0"));

    expect(screen.getByTestId("mcq-explanation-a")).toBeInTheDocument();
    expect(screen.queryByTestId("mcq-explanation-b")).not.toBeInTheDocument();
    expect(screen.queryByTestId("mcq-explanation-c")).not.toBeInTheDocument();
    expect(screen.queryByTestId("mcq-explanation-d")).not.toBeInTheDocument();
    expect(screen.queryByText(/no explanation/i)).not.toBeInTheDocument();
    unmount();

    const noneAtAll = makeMcq([
      { id: "x", text: "Opt X", is_correct: true, explanation: null },
      { id: "y", text: "Opt Y", is_correct: false, explanation: "  " },
    ]);
    render(<StatefulMcqWrapper question={noneAtAll} />);
    await user.click(screen.getByTestId("mcq-option-0"));
    expect(screen.queryByTestId("mcq-explanations")).not.toBeInTheDocument();
  });
});

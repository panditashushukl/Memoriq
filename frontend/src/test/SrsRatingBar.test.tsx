import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { LazyMotion, domAnimation } from "motion/react";
import { SrsRatingBar } from "../components/study/SrsRatingBar";

describe("SrsRatingBar", () => {
  it("displays exact server-calculated randomized durations", () => {
    render(
      <LazyMotion features={domAnimation}>
        <SrsRatingBar
          scheduleOptions={{
            again: { seconds: 42, label: "42s" },
            hard: { seconds: 435, label: "7m 15s" },
            medium: { seconds: 66600, label: "18h 30m" },
            easy: { seconds: 352800, label: "4d 2h" },
          }}
          onRate={vi.fn()}
        />
      </LazyMotion>,
    );
    expect(screen.getByTestId("srs-interval-again")).toHaveTextContent("42s");
    expect(screen.getByTestId("srs-interval-hard")).toHaveTextContent("7m 15s");
    expect(screen.getByTestId("srs-interval-medium")).toHaveTextContent("18h 30m");
    expect(screen.getByTestId("srs-interval-easy")).toHaveTextContent("4d 2h");
  });

  it("never displays raw range labels even when server options are omitted", () => {
    render(
      <LazyMotion features={domAnimation}>
        <SrsRatingBar onRate={vi.fn()} />
      </LazyMotion>,
    );
    for (const rating of ["again", "hard", "medium", "easy"]) {
      const txt = screen.getByTestId(`srs-interval-${rating}`).textContent ?? "";
      expect(txt).not.toContain("–");
      expect(txt.length).toBeGreaterThan(0);
    }
  });

  it("fires rating callbacks via click and hotkeys 1-4", async () => {
    const user = userEvent.setup();
    const onRate = vi.fn();
    render(
      <LazyMotion features={domAnimation}>
        <SrsRatingBar onRate={onRate} />
      </LazyMotion>,
    );

    await user.click(screen.getByTestId("srs-rate-hard"));
    expect(onRate).toHaveBeenLastCalledWith("hard");

    await user.keyboard("4");
    expect(onRate).toHaveBeenLastCalledWith("easy");

    await user.keyboard("1");
    expect(onRate).toHaveBeenLastCalledWith("again");
  });
});

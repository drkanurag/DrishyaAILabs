import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { AnimatedCard } from "../components/ui/AnimatedCard";
import { AnimatedCounter } from "../components/ui/AnimatedCounter";

describe("Drishya UI Components", () => {
  it("renders AnimatedCard children", () => {
    render(
      <AnimatedCard>
        <span>Pump P-204</span>
      </AnimatedCard>
    );
    expect(screen.getByText("Pump P-204")).toBeDefined();
  });

  it("renders AnimatedCounter with suffix", () => {
    render(<AnimatedCounter value={24} suffix="%" />);
    expect(screen.getByText("24%")).toBeDefined();
  });
});

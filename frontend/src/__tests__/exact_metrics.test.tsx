import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { AnimatedCounter } from "@/components/ui/AnimatedCounter";

afterEach(cleanup);

describe("Exact operational KPI counter", () => {
  it("renders exact integer values immediately with no interpolated intermediates", () => {
    render(<AnimatedCounter value={1247} />);
    expect(screen.getByText("1,247")).toBeDefined();
  });

  it("renders Not available for non-finite values instead of zero", () => {
    render(<AnimatedCounter value={Number.NaN} />);
    expect(screen.getByText("Not available")).toBeDefined();
    expect(screen.queryByText("0")).toBeNull();
  });
});

import { cleanup, render, screen } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import PredictiveIntelligencePage from "@/app/predictions/page";

vi.mock("@/components/ui/Workspace", () => ({
  useData: (path: string) => {
    if (path.startsWith("models/registry")) {
      return { data: { selected_version: null } };
    }
    return { data: { items: [] } };
  },
  Empty: ({ loaded }: { loaded: boolean }) => (
    <div>{loaded ? "No records for this scope." : "Loading…"}</div>
  ),
}));

vi.mock("@/services/api", () => ({
  api: {
    predictChattering: vi.fn(),
    predictNextAlarm: vi.fn(),
    submitFeedback: vi.fn(),
  },
  hours: 24,
  environment: "SIMULATION",
}));

afterEach(() => {
  cleanup();
});

describe("Predictions page", () => {
  it("shows disabled state and no validated forecast banner when no sequence version is selected", () => {
    render(<PredictiveIntelligencePage />);
    expect(screen.getByText(/No validated forecast is available/i)).toBeDefined();
    expect(screen.getByText(/Next-alarm sequence disabled/i)).toBeDefined();
    const predictBtn = screen.getByRole("button", {
      name: /Predict Next-Alarm Distribution/i,
    }) as HTMLButtonElement;
    expect(predictBtn.disabled).toBe(true);
    expect(screen.getByText("No records for this scope.")).toBeDefined();
  });
});

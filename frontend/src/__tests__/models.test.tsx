import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import ModelPerformancePage from "@/app/models/page";
import { api } from "@/services/api";

beforeAll(() => {
  if (!globalThis.ResizeObserver) {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver;
  }
});

vi.mock("@/components/ui/Workspace", () => ({
  useData: () => ({ data: null }),
  Facts: () => <div data-testid="facts" />,
}));

vi.mock("@/services/api", () => ({
  api: {
    getModelRegistry: vi.fn(),
    getModelDrift: vi.fn(),
  },
  role: "operator",
  post: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("Models page", () => {
  it("shows loading state while registry and drift requests are in flight", () => {
    vi.mocked(api.getModelRegistry).mockReturnValue(new Promise(() => {}));
    vi.mocked(api.getModelDrift).mockReturnValue(new Promise(() => {}));

    render(<ModelPerformancePage />);
    expect(screen.getByText(/Loading model registry/i)).toBeDefined();
    expect(screen.getAllByText(/Loading…/i).length).toBeGreaterThan(0);
  });

  it("renders error alert with retry and recovers when registry succeeds", async () => {
    vi.mocked(api.getModelRegistry)
      .mockRejectedValueOnce(new Error("down"))
      .mockResolvedValueOnce({
        updated_at: "2026-12-19T00:00:00Z",
        models: [
          {
            model_name: "chattering_early_warning",
            model_version: "2.0.0",
            algorithm: "gradient_boosting",
            training_dataset: "data/feature_engineered_alarm_data.csv",
            deployment_status: "RETIRED",
            artifact_verified: true,
            dataset_verified: true,
            limitations: "Disabled for forecasting.",
          },
        ],
      });
    vi.mocked(api.getModelDrift).mockResolvedValue({
      drift_status: "MODEL_DISABLED",
      false_alert_feedback_ratio: null,
      total_events_stored: 0,
      retraining_policy: "Manual review required.",
    });

    render(<ModelPerformancePage />);
    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeDefined();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Retry$/i }));
    await waitFor(() => {
      expect(screen.getByText("chattering_early_warning")).toBeDefined();
    });
    expect(screen.getByText(/v2\.0\.0 · RETIRED/)).toBeDefined();
    expect(screen.getByText(/MODEL_DISABLED/i)).toBeDefined();
  });
});

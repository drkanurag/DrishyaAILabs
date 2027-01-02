import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ModelEvaluationPage from "@/app/models/page";
import { api } from "@/services/api";

vi.mock("@/components/layout/SessionGate", () => ({
  useSession: () => ({ siteId: "plant-a", role: "engineer", user: null, environment: "SIMULATION", hours: 24, change: vi.fn() }),
}));

const MOCK_EVAL = {
  dataset_version: "SAGD-IM009B",
  protocol: null,
  recommended_model: "decision_tree",
  deployment_allowed: false,
  chattering_classification: {
    models: [
      {
        id: "decision_tree",
        name: "Decision Tree",
        validation: { recall: 0.6304, precision: 0.1074, specificity: 0.7776, balanced_accuracy: 0.704, f1: 0.183, roc_auc: 0.75, pr_auc: 0.21 },
        test_sheet_overlapping: { recall: 0.955 },
        threshold_selection: {},
        recommended_experimental: true,
        deployment_eligible: false,
      },
    ],
    data_quality: null,
    duplicate_findings: null,
    midterm_comparison: {
      note: "Midterm 87.1% vs end-term 63.0% grouped validation.",
      overlapping_test_sheet_warning: "Overlapping test sheet shares 1,485 predictor rows.",
    },
    chb_profile: null,
  },
  flood_forecast_research: {
    status: "PRESENTATION_REPORTED_NOT_REPRODUCED",
    models_evaluated: ["Logistic Regression", "Random Forest", "XGBoost"],
    recorded_xgboost_test_recall: 0.533,
    recorded_xgboost_detected: "153 of 287 recorded flood targets",
    operational_enabled: false,
    note: "Presentation reported only.",
  },
  next_alarm_category: {
    status: "BELOW_TARGET_EXPERIMENTAL_ONLY",
    target_accuracy: 0.75,
    operational_enabled: false,
    end_term_presentation_comparison: [
      { model: "Markov Chain", accuracy: 0.664, notes: "Ties persistence" },
      { model: "Persistence Baseline", accuracy: 0.664, notes: "Repeat" },
    ],
    earlier_chronological_note: "Earlier protocol kept separate.",
    note: "Separate protocols.",
  },
  audit_summary: null,
  source_artifacts: [],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Model Evaluation page (3 tabs)", () => {
  it("renders Chattering tab with DT confusion matrix and switches to Flood and Next Alarm tabs", async () => {
    vi.spyOn(api, "historicalModelEvaluation").mockResolvedValue(MOCK_EVAL as never);
    vi.spyOn(api, "historicalKpis").mockResolvedValue({
      site_id: "plant-a",
      items: [
        {
          id: "chattering-detection",
          title: "Chattering Detection",
          formula: "TP/(TP+FN)",
          baseline: "random",
          target: 0.9,
          actual: 0.6304,
          measurement_window: "grouped",
          source: "model_comparison.json",
          status: "NOT_ACHIEVED",
          definition: "Recall >= 90%",
          limitation: "Not met",
        },
      ],
    } as never);

    render(<ModelEvaluationPage />);

    await waitFor(() => expect(screen.getByText("Decision Tree")).toBeTruthy());
    expect(screen.getByText("TP = 87")).toBeTruthy();
    expect(screen.getByText("TN = 2,528")).toBeTruthy();
    expect(screen.getByText(/NO_ACCEPTABLE_THRESHOLD/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "Flood Forecast Research" }));
    expect(screen.getByText("PRESENTATION_REPORTED_NOT_REPRODUCED")).toBeTruthy();
    expect(screen.getByText("53.3%")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "Next Alarm Category Prediction" }));
    expect(screen.getByText("Markov Chain")).toBeTruthy();
    expect(screen.getByText("Persistence Baseline")).toBeTruthy();
  });

  it("shows error alert with retry and recovers", async () => {
    vi.spyOn(api, "historicalModelEvaluation")
      .mockRejectedValueOnce(new Error("eval offline"))
      .mockResolvedValueOnce(MOCK_EVAL as never);
    vi.spyOn(api, "historicalKpis").mockResolvedValue({ site_id: "plant-a", items: [] } as never);

    render(<ModelEvaluationPage />);
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getByText("Decision Tree")).toBeTruthy());
  });
});

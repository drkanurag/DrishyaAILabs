import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import NextAlarmPredictionPage from "@/app/predictions/page";
import { api } from "@/services/api";

vi.mock("@/components/layout/SessionGate", () => ({
  useSession: () => ({ siteId: "plant-a", role: "engineer", user: null, environment: "SIMULATION", hours: 24, change: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Next Alarm Category Prediction page", () => {
  it("shows only the 5 canonical categories, No evidence for empty rows, and experimental banner", async () => {
    vi.spyOn(api, "datasetStatus").mockResolvedValue({
      site_id: "plant-a",
      historical: { active_revision_id: "rev-1", records: 100, unique_tags: 5, coverage_start: null, coverage_end: null, coverage_end_exclusive: null, source: "H" },
      operational: { events: 0, latest_event_at: null, source: "O" },
      latest_import: null,
    } as never);
    vi.spyOn(api, "historicalModelEvaluation").mockResolvedValue({
      next_alarm_category: {
        end_term_presentation_comparison: [
          { model: "Markov Chain", accuracy: 0.664, notes: "Ties persistence" },
          { model: "Persistence Baseline", accuracy: 0.664, notes: "Repeat" },
          { model: "Majority Baseline", accuracy: 0.324, notes: "Always Level" },
        ],
      },
    } as never);
    vi.spyOn(api, "historicalMarkov").mockResolvedValue({
      available: true,
      types: ["Others", "Level", "Flow", "Pressure", "Temperature"],
      counts: { Level: { Level: 2, Flow: 1 }, Flow: {}, Pressure: {}, Temperature: {}, Others: {} },
      probabilities: { Level: { Level: 0.6667, Flow: 0.3333 }, Flow: {}, Pressure: {}, Temperature: {}, Others: {} },
      row_transition_counts: { Level: 3, Flow: 0, Pressure: 0, Temperature: 0, Others: 0 },
      chronological_live: {
        scope: "Overall",
        max_gap_minutes: 120,
        counts: { Level: { Level: 2, Flow: 1 }, Flow: {}, Pressure: {}, Temperature: {}, Others: {} },
        probabilities: { Level: { Level: 0.6667, Flow: 0.3333 }, Flow: {}, Pressure: {}, Temperature: {}, Others: {} },
        row_transition_counts: { Level: 3, Flow: 0, Pressure: 0, Temperature: 0, Others: 0 },
        excluded_equal_timestamps: 4,
        excluded_large_gaps: 2,
        eligible_transitions: 3,
      },
      chronological_evaporator: {
        scope: "Evaporator",
        max_gap_minutes: 120,
        counts: { Level: {}, Flow: {}, Pressure: {}, Temperature: {}, Others: {} },
        probabilities: { Level: {}, Flow: {}, Pressure: {}, Temperature: {}, Others: {} },
        row_transition_counts: { Level: 0, Flow: 0, Pressure: 0, Temperature: 0, Others: 0 },
        excluded_equal_timestamps: 0,
        excluded_large_gaps: 0,
        eligible_transitions: 0,
      },
    } as never);

    render(<NextAlarmPredictionPage />);
    await waitFor(() =>
      expect(screen.getByText(/Excluded equal-timestamp ties:/i)).toBeTruthy(),
    );
    expect(screen.getByText(/KPI 3 NOT ACHIEVED/i)).toBeTruthy();
    expect(screen.getAllByText("No evidence").length).toBe(4);

    fireEvent.click(screen.getByRole("button", { name: "Flow" }));
    await waitFor(() =>
      expect(screen.getByText(/Insufficient evidence — zero eligible outgoing transitions/i)).toBeTruthy(),
    );
  });
});

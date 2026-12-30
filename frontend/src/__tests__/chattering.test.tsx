import { cleanup, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ChatteringAnalysisPage from "@/app/chattering/page";
import { api } from "@/services/api";

vi.mock("@/components/layout/SessionGate", () => ({
  useSession: () => ({ siteId: "plant-a", role: "engineer", user: null, environment: "SIMULATION", hours: 24, change: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Chattering Analysis page", () => {
  it("displays primary 60s rule, 4-way distinction, and separate 30-min supporting section", async () => {
    vi.spyOn(api, "datasetStatus").mockResolvedValue({
      site_id: "plant-a",
      historical: { active_revision_id: "rev-1", records: 10, unique_tags: 2, coverage_start: null, coverage_end: null, coverage_end_exclusive: null, source: "H" },
      operational: { events: 0, latest_event_at: null, source: "O" },
      latest_import: null,
    } as never);
    const chatSpy = vi.spyOn(api, "historicalChattering").mockResolvedValue({
      rule: {
        min_repeats: 3,
        window_minutes: 1,
        definition: "observations",
        case_definition: "3 in 60s",
        recurrence_definition: "3 in 1m",
      },
      tags: [
        {
          tag_name: "PI-301",
          alarm_group: "Evap 3",
          alarm_type: "Pressure",
          raw_record_count: 15,
          distinct_pattern_count: 5,
          repeated_record_count: 10,
          peak_60_second_count: 4,
          case_chattering_proxy: true,
          peak_30_minute_count: 8,
          recurring_30_minute: true,
          avg_repeat_gap_seconds: 12.5,
        },
      ],
      identity_count: 1,
      case_proxy_count: 1,
      recurring_30_minute_count: 1,
      confirmed_lifecycle_chattering: { available: false, reason: "no lifecycle" },
      retrospective_chb: { available: true, counts: [{ sheet: "Training Data 20000", label: 1, count: 4566 }] },
      note: "proxy",
    } as never);
    vi.spyOn(api, "historicalModelEvaluation").mockResolvedValue({
      chattering_classification: { chb_profile: null },
    } as never);

    render(<ChatteringAnalysisPage />);
    await waitFor(() => expect(screen.getAllByText("PI-301").length).toBeGreaterThan(0));
    expect(chatSpy.mock.calls[0]?.[0]).toContain("window_minutes=1");
    expect(screen.getByText(/1. 60-Second Proxy \(Primary\)/i)).toBeTruthy();
    expect(screen.getByText(/Supporting Analysis: 30-Minute Recurrence/i)).toBeTruthy();
    expect(screen.getByText("Yes (≥3/60s)")).toBeTruthy();
  });
});

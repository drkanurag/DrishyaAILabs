import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import OverviewPage from "@/app/page";
import { api, request } from "@/services/api";

beforeAll(() => {
  if (!globalThis.ResizeObserver) {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver;
  }
});

let mockSession = {
  user: null,
  siteId: "plant-a",
  role: "engineer",
  environment: "SIMULATION",
  hours: 24,
  change: vi.fn(),
};

vi.mock("@/components/layout/SessionGate", () => ({
  useSession: () => mockSession,
}));

const makeStatus = (siteId: string, revId = "rev-1") => ({
  site_id: siteId,
  historical: {
    active_revision_id: revId,
    records: 100,
    unique_tags: 12,
    coverage_start: "2018-01-12 01:02:00",
    coverage_end: "2020-12-11 23:59:00",
    coverage_end_exclusive: "2020-12-12 00:00:00",
    source: "HISTORICAL CASE DATA",
  },
  operational: { events: 0, latest_event_at: null, source: "LIVE OPERATIONAL DATA" },
  latest_import: null,
});

const makeOverview = (records: number) => ({
  range: { first_at: "2018-01-12 01:02:00", last_at: "2020-12-11 23:59:00", timezone: "naive" },
  totals: {
    records,
    unique_tags: 12,
    alarm_groups: 6,
    three_k_series: 0,
    evaporator_records: records,
    miscellaneous_records: 0,
  },
  severity: [],
  alarm_types: [{ alarm_type: "Level", count: records }],
  plant_area: [{ plant_area: "Evaporator", count: records }],
  note: "test",
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  mockSession = { ...mockSession, siteId: "plant-a" };
});

describe("Historical-first Overview page", () => {
  it("defaults to Evaporators 1–4, shows 3 primary KPIs, and toggles to Overall Plant", async () => {
    vi.spyOn(api, "datasetStatus").mockResolvedValue(makeStatus("plant-a") as never);
    const ovSpy = vi
      .spyOn(api, "historicalOverview")
      .mockResolvedValue(makeOverview(27329) as never);
    vi.spyOn(api, "historicalTimeline").mockResolvedValue({
      bucket: "month",
      points: [{ bucket: "2020-12", count: 772 }],
      range: { first_at: "2018-01-12", last_at: "2020-12-11" },
    } as never);
    vi.spyOn(api, "historicalTags").mockResolvedValue({
      tags: [],
      groups: [],
      tag_count: 12,
    } as never);
    vi.spyOn(api, "historicalFloods").mockResolvedValue({
      rule: { window_minutes: 10, threshold: 10, definition: "x", scope: "Evaporator" },
      episodes: [],
      episode_count: 5,
      monthly: [],
      time_in_flood_seconds: 0,
      monitored_time_seconds: null,
      time_in_flood_percent: null,
      status: "NOT_MEASURED_COVERAGE_UNKNOWN",
      records: 27329,
      note: "x",
    } as never);
    vi.spyOn(api, "historicalChattering").mockResolvedValue({
      rule: { min_repeats: 3, window_minutes: 1, definition: "x", case_definition: "x", recurrence_definition: "x" },
      tags: [],
      identity_count: 12,
      case_proxy_count: 3,
      recurring_30_minute_count: 4,
      confirmed_lifecycle_chattering: { available: false, reason: "no lifecycle" },
      retrospective_chb: { available: false },
      note: "x",
    } as never);
    vi.spyOn(api, "historicalKpis").mockResolvedValue({
      site_id: "plant-a",
      items: [
        {
          id: "chattering-detection",
          title: "Chattering Detection",
          formula: "TP / (TP + FN)",
          baseline: "random",
          target: 0.9,
          actual: 0.6304,
          measurement_window: "grouped",
          source: "model_comparison.json",
          status: "NOT_ACHIEVED",
          definition: "Recall >= 90%",
          limitation: "Not met",
        },
        {
          id: "alarm-flood-reduction",
          title: "Alarm Flood Reduction",
          formula: "delta / baseline",
          baseline: "unknown",
          target: 0.25,
          actual: null,
          measurement_window: "8w",
          source: "workbook",
          status: "NOT_YET_MEASURABLE",
          definition: "25% fewer",
          limitation: "Coverage unknown",
        },
        {
          id: "next-alarm-category-accuracy",
          title: "Next Alarm Category Accuracy",
          formula: "correct / eligible",
          baseline: "persistence",
          target: 0.75,
          actual: null,
          presentation_reported_accuracy: 0.664,
          measurement_window: "holdout",
          source: "end-term",
          status: "NOT_ACHIEVED",
          definition: "Top-1 >= 75%",
          limitation: "Ties persistence",
        },
      ],
    } as never);
    vi.spyOn(api, "caseStudy").mockResolvedValue({
      available: true,
      date: "2020-12-11",
      day_records: 772,
      day_unique_tag_names: 38,
      first_shift_records: 368,
      first_shift_unique_tag_names: 15,
      narrative_reported_unique_alarms: 39,
      source: "workbook",
    } as never);

    render(<OverviewPage />);

    await waitFor(() => expect(screen.getByText("27,329")).toBeTruthy());
    expect(ovSpy.mock.calls[0]?.[0]).toContain("plant_area=Evaporator");
    expect(screen.getByText("Chattering Detection")).toBeTruthy();
    expect(screen.getByText("Alarm Flood Reduction")).toBeTruthy();
    expect(screen.getByText("Next Alarm Category Accuracy")).toBeTruthy();
    expect(screen.getByText("38 vs 39")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Overall Plant" }));
    await waitFor(() => {
      const lastCall = ovSpy.mock.calls.at(-1)?.[0] ?? "";
      expect(lastCall).not.toContain("plant_area=Evaporator");
    });
  });

  it("does not emit global api-failure on deliberate AbortError", async () => {
    const failed = vi.fn();
    window.addEventListener("api-failure", failed);
    const controller = new AbortController();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new DOMException("Aborted", "AbortError")),
    );
    controller.abort();

    await expect(
      request("/api/v1/historical/overview", { signal: controller.signal }),
    ).rejects.toThrow();
    expect(failed).not.toHaveBeenCalled();
    window.removeEventListener("api-failure", failed);
  });
});

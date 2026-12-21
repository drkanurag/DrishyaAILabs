import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import HistoricalAlarmAnalyticsPage from "@/app/historical/page";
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

const makeStatus = (siteId: string, revId: string, end = "2026-01-10 08:00:00") => ({
  site_id: siteId,
  historical: {
    active_revision_id: revId,
    records: revId === "rev-a" ? 10 : 25,
    unique_tags: 3,
    coverage_start: "2026-01-01 00:00:00",
    coverage_end: end,
    coverage_end_exclusive: end + ".000001",
    source: "HISTORICAL CASE DATA",
  },
  operational: { events: 0, latest_event_at: null, source: "LIVE OPERATIONAL DATA" },
  latest_import: null,
});

const makeOverview = (records: number) => ({
  range: { first_at: "2026-01-01 00:00:00", last_at: "2026-01-10 08:00:00", timezone: "naive" },
  totals: {
    records,
    unique_tags: 3,
    alarm_groups: 1,
    three_k_series: 0,
    evaporator_records: records,
    miscellaneous_records: 0,
  },
  severity: [],
  alarm_types: [],
  plant_area: [],
  note: "test",
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  mockSession = { ...mockSession, siteId: "plant-a" };
});

describe("Historical non-disruptive revision switching", () => {
  it("shows banner when revision B arrives, keeps page and export pinned to A, then switches to B on click", async () => {
    const statusSpy = vi
      .spyOn(api, "datasetStatus")
      .mockResolvedValueOnce(makeStatus("plant-a", "rev-a") as never)
      .mockResolvedValueOnce(makeStatus("plant-a", "rev-b", "2026-01-12 08:00:00") as never);

    const ovSpy = vi
      .spyOn(api, "historicalOverview")
      .mockImplementation((query) => {
        if ((query ?? "").includes("rev-b")) return Promise.resolve(makeOverview(25) as never);
        return Promise.resolve(makeOverview(10) as never);
      });
    vi.spyOn(api, "historicalTimeline").mockResolvedValue({
      bucket: "month",
      points: [],
      range: { first_at: null, last_at: null },
    } as never);
    vi.spyOn(api, "historicalTags").mockResolvedValue({
      tags: [],
      groups: [],
      tag_count: 0,
    } as never);
    const eventsSpy = vi.spyOn(api, "historicalEvents").mockResolvedValue({
      total: 10,
      limit: 50,
      offset: 0,
      sort_by: "occurred_at",
      order: "asc",
      items: [],
    } as never);

    render(<HistoricalAlarmAnalyticsPage />);
    await waitFor(() =>
      expect(screen.getByText(/revision rev-a/i)).toBeTruthy(),
    );
    const exportBefore = screen.getByRole("link", { name: /Export CSV/i });
    expect(exportBefore.getAttribute("href")).toContain("revision_id=rev-a");
    expect(ovSpy).toHaveBeenCalledTimes(1);

    // Simulate focus polling discovering rev-b
    fireEvent.focus(window);
    await waitFor(() =>
      expect(screen.getByText(/New dataset revision available \(rev-b\)/i)).toBeTruthy(),
    );
    // Page and export MUST stay pinned to rev-a before clicking Switch revision
    expect(ovSpy).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("link", { name: /Export CSV/i }).getAttribute("href")).toContain(
      "revision_id=rev-a",
    );
    expect(statusSpy).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole("button", { name: "Switch revision" }));
    await waitFor(() =>
      expect(screen.getByText(/revision rev-b/i)).toBeTruthy(),
    );
    expect(ovSpy.mock.calls.at(-1)?.[0]).toContain("revision_id=rev-b");
    expect(eventsSpy.mock.calls.at(-1)?.[0]).toContain("revision_id=rev-b");
    expect(eventsSpy.mock.calls.at(-1)?.[2]).toBe(0);
    expect(screen.getByRole("link", { name: /Export CSV/i }).getAttribute("href")).toContain(
      "revision_id=rev-b",
    );
  });

  it("keeps pinned revision A intact when a metadata poll fails", async () => {
    vi.spyOn(api, "datasetStatus")
      .mockResolvedValueOnce(makeStatus("plant-a", "rev-a") as never)
      .mockRejectedValueOnce(new Error("Status 503"));
    vi.spyOn(api, "historicalOverview").mockResolvedValue(makeOverview(10) as never);
    vi.spyOn(api, "historicalTimeline").mockResolvedValue({
      bucket: "month",
      points: [],
      range: { first_at: null, last_at: null },
    } as never);
    vi.spyOn(api, "historicalTags").mockResolvedValue({
      tags: [],
      groups: [],
      tag_count: 0,
    } as never);
    vi.spyOn(api, "historicalEvents").mockResolvedValue({
      total: 10,
      limit: 50,
      offset: 0,
      sort_by: "occurred_at",
      order: "asc",
      items: [],
    } as never);

    render(<HistoricalAlarmAnalyticsPage />);
    await waitFor(() =>
      expect(screen.getByText(/revision rev-a/i)).toBeTruthy(),
    );

    fireEvent.focus(window);
    await waitFor(() =>
      expect(screen.getByText(/Revision metadata check failed \(Status 503\)/i)).toBeTruthy(),
    );
    expect(screen.getByText(/HISTORICAL CASE DATA · revision rev-a/i)).toBeTruthy();
  });
});

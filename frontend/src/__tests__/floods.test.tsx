import { cleanup, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import AlarmFloodsPage from "@/app/floods/page";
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

vi.mock("@/services/api", () => ({
  api: {
    getFloods: vi.fn(),
    getOverview: vi.fn(),
  },
  site: "plant-a",
  hours: 24,
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("Floods page", () => {
  it("shows loading state while requests are pending", () => {
    vi.mocked(api.getFloods).mockReturnValue(new Promise(() => {}));
    vi.mocked(api.getOverview).mockReturnValue(new Promise(() => {}));

    render(<AlarmFloodsPage />);
    expect(screen.getAllByText(/Loading flood windows/i).length).toBeGreaterThan(0);
    expect(screen.queryByText(/No rolling 10-minute windows reached/i)).toBeNull();
  });

  it("shows empty message when no flood windows are detected", async () => {
    vi.mocked(api.getFloods).mockResolvedValue({
      site_id: "plant-a",
      total_floods: 0,
      flood_windows: [],
      isa18_threshold_per_10m: 10,
    });
    vi.mocked(api.getOverview).mockResolvedValue({
      console_workload: [],
    } as never);

    render(<AlarmFloodsPage />);
    await waitFor(() => {
      expect(screen.getByText(/No rolling 10-minute windows reached/i)).toBeDefined();
    });
  });

  it("shows error alert and never claims zero floods when API fails", async () => {
    vi.mocked(api.getFloods).mockRejectedValue(new Error("Floods API unavailable"));
    vi.mocked(api.getOverview).mockResolvedValue({ console_workload: [] } as never);

    render(<AlarmFloodsPage />);
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("Floods API unavailable");
    });
    expect(screen.queryByText(/No rolling 10-minute windows reached/i)).toBeNull();
  });

  it("keeps successful flood windows visible even when overview fails", async () => {
    vi.mocked(api.getFloods).mockResolvedValue({
      site_id: "plant-a",
      total_floods: 1,
      isa18_threshold_per_10m: 10,
      flood_windows: [
        {
          active: true,
          affected_assets: ["PUMP-1"],
          affected_tags: ["PT-101"],
          alarm_count: 12,
          console_id: "C1",
          duration_minutes: 10,
          end_time: "2026-01-01T10:10:00Z",
          entry: 10,
          episode: 1,
          exit_count: 5,
          peak_10m_rate: 12,
          priorities: { HIGH: 12 },
          repeated_alarm_contribution_pct: 50,
          start_time: "2026-01-01T10:00:00Z",
          window_start: "2026-01-01T10:00:00Z",
        },
      ],
    });
    vi.mocked(api.getOverview).mockRejectedValue(new Error("Overview down"));

    render(<AlarmFloodsPage />);
    await waitFor(() => {
      expect(screen.getByText(/PUMP-1/)).toBeDefined();
    });
    expect(screen.getByRole("alert").textContent).toContain("Overview down");
  });
});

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

vi.mock("@/components/layout/SessionGate", () => ({
  useSession: () => mockSession,
}));

let mockSession = {
  user: null,
  siteId: "plant-a",
  role: "engineer",
  environment: "SIMULATION",
  hours: 24,
  change: vi.fn(),
};

const makeOverview = (siteId: string, active: number) => ({
  site_id: siteId,
  environment: "SIMULATION",
  last_updated: new Date().toISOString(),
  kpis: {
    active_alarms: active,
    critical_alarms: 1,
    unacknowledged_alarms: active,
    flood_windows: 0,
    chattering_tags: 0,
    open_incidents: 0,
  },
  priority_distribution: {
    CRITICAL: { count: 1, pct: 100 },
  },
  timeline: [],
  console_workload: [],
  plant_risk_score: 20,
  risk_contributions: {},
  previous_activations: 0,
  activations: active,
  risk_explanation: "test",
  plant_risk_level: "Nominal",
  is_simulation: true,
  unresolved_unack_total: active,
  unresolved_unack: [],
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  mockSession = { ...mockSession, siteId: "plant-a", hours: 24 };
});

describe("Scoped overview resilience and isolation", () => {
  it("renders overview independently when bad-actors returns 500", async () => {
    vi.spyOn(api, "getOverview").mockResolvedValue(makeOverview("plant-a", 7) as never);
    vi.spyOn(api, "getBadActors").mockRejectedValue(new Error("Bad actors 500"));

    render(<OverviewPage />);

    await waitFor(() => {
      expect(screen.getByText("Operations overview")).toBeTruthy();
    });
    expect(screen.getByText(/Recurring alarm summary unavailable/i)).toBeTruthy();
    expect(screen.getByText(/Panel error: Bad actors 500/i)).toBeTruthy();
  });

  it("preserves same-scope data with stale warning on refresh failure and recovers on retry", async () => {
    const ovSpy = vi
      .spyOn(api, "getOverview")
      .mockResolvedValueOnce(makeOverview("plant-a", 9) as never)
      .mockRejectedValueOnce(new Error("Transient 503"))
      .mockResolvedValueOnce(makeOverview("plant-a", 12) as never);
    vi.spyOn(api, "getBadActors").mockResolvedValue({
      site_id: "plant-a",
      bad_actors: [],
    } as never);

    render(<OverviewPage />);
    await waitFor(() => expect(screen.getByText("Operations overview")).toBeTruthy());

    fireEvent.click(screen.getByLabelText("Refresh metrics"));
    await waitFor(() =>
      expect(screen.getByText(/Showing last good overview data for plant-a/i)).toBeTruthy(),
    );
    expect(ovSpy).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(screen.queryByText(/Showing last good overview data/i)).toBeNull(),
    );
    expect(ovSpy).toHaveBeenCalledTimes(3);
  });

  it("discards delayed Plant A response after switching to Plant B", async () => {
    let resolveA!: (v: unknown) => void;
    vi.spyOn(api, "getOverview").mockImplementation((siteId) => {
      if (siteId === "plant-a") {
        return new Promise((resolve) => {
          resolveA = resolve;
        }) as never;
      }
      return Promise.resolve(makeOverview("plant-b", 3) as never);
    });
    vi.spyOn(api, "getBadActors").mockResolvedValue({
      site_id: "plant-b",
      bad_actors: [],
    } as never);

    const { rerender } = render(<OverviewPage />);
    mockSession = { ...mockSession, siteId: "plant-b" };
    rerender(<OverviewPage />);

    await waitFor(() => expect(screen.getByText("Operations overview")).toBeTruthy());
    resolveA(makeOverview("plant-a", 99));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText("99")).toBeNull();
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
      request("/api/v1/metrics/overview", { signal: controller.signal }),
    ).rejects.toThrow();
    expect(failed).not.toHaveBeenCalled();
    window.removeEventListener("api-failure", failed);
  });
});

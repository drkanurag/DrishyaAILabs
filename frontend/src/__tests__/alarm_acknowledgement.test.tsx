import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import OverviewPage from "@/app/page";
import { api, ApiError } from "@/services/api";

vi.mock("@/components/layout/SessionGate", () => ({
  useSession: () => ({
    siteId: "site-a",
    hours: 24,
    role: "operator",
    environment: "SIMULATION",
  }),
}));

vi.mock("recharts", () => ({
  ResponsiveContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  AreaChart: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  Area: () => null,
  CartesianGrid: () => null,
  XAxis: () => null,
  YAxis: () => null,
  Tooltip: () => null,
  PieChart: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  Pie: () => null,
  Cell: () => null,
}));

const overviewFixture = {
  environment: "SIMULATION",
  last_updated: "2026-12-28T10:00:00Z",
  kpis: {
    active_alarms: 1,
    critical_alarms: 1,
    unacknowledged_alarms: 1,
    flood_windows: 0,
    chattering_tags: 0,
    open_incidents: 0,
  },
  activations: 1,
  previous_activations: 0,
  timeline: [],
  priority_distribution: {},
  plant_risk_score: 12,
  plant_risk_level: "LOW",
  risk_contributions: {},
  risk_explanation: "Synthetic fixture",
  console_workload: [],
  unresolved_unack_total: 1,
  unresolved_unack: [
    {
      instance_id: "inst-1",
      event_id: "evt-1",
      tag_name: "PI-204A",
      asset_id: "P-204",
      priority: "CRITICAL",
      message: "High pressure",
      state: "ACTIVE",
      occurred_at: "2026-12-28T09:59:00Z",
      acknowledged_at: null,
      provenance: "SIMULATION",
    },
  ],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Overview acknowledgement reliability", () => {
  it("disables submit while pending and reports confirmed server acknowledgement", async () => {
    vi.spyOn(api, "getOverview").mockResolvedValue(overviewFixture as never);
    vi.spyOn(api, "getBadActors").mockResolvedValue({ bad_actors: [] } as never);

    let resolveAck!: (val: {
      status: string;
      acknowledged_by: string;
      acknowledged_at: string;
    }) => void;
    const ackSpy = vi.spyOn(api, "acknowledgeAlarm").mockReturnValue(
      new Promise((resolve) => {
        resolveAck = resolve;
      }),
    );

    render(<OverviewPage />);
    const btn = (await screen.findByRole("button", {
      name: "Acknowledge",
    })) as HTMLButtonElement;
    fireEvent.click(btn);
    expect(btn.disabled).toBe(true);
    expect(ackSpy).toHaveBeenCalledTimes(1);

    resolveAck({
      status: "ACKNOWLEDGED",
      acknowledged_by: "operator",
      acknowledged_at: "2026-12-28T10:01:00Z",
    });

    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toContain(
        "Acknowledged by operator",
      );
    });
  });

  it("distinguishes 409 conflict and 504 uncertain outcome", async () => {
    vi.spyOn(api, "getOverview").mockResolvedValue(overviewFixture as never);
    vi.spyOn(api, "getBadActors").mockResolvedValue({ bad_actors: [] } as never);
    vi.spyOn(api, "acknowledgeAlarm")
      .mockRejectedValueOnce(new ApiError("conflict", 409))
      .mockRejectedValueOnce(new ApiError("timeout", 504));

    render(<OverviewPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Acknowledge" }));
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("already acknowledged");
    });

    fireEvent.click(await screen.findByRole("button", { name: "Acknowledge" }));
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("uncertain");
    });
  });
});

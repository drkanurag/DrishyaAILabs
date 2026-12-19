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
    expect(screen.getByText(/Loading flood windows/i)).toBeDefined();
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

  it("shows error alert when API fails", async () => {
    vi.mocked(api.getFloods).mockRejectedValue(new Error("Floods API unavailable"));
    vi.mocked(api.getOverview).mockResolvedValue({ console_workload: [] } as never);

    render(<AlarmFloodsPage />);
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("Floods API unavailable");
    });
  });
});

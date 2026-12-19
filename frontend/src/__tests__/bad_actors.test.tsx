import { cleanup, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import BadActorsPage from "@/app/bad-actors/page";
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
    getBadActors: vi.fn(),
  },
  site: "plant-a",
  hours: 24,
  csv: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("Bad Actors page", () => {
  it("shows loading state while fetching bad actors", () => {
    vi.mocked(api.getBadActors).mockReturnValue(new Promise(() => {}));

    render(<BadActorsPage />);
    expect(screen.getByText(/Loading bad actors/i)).toBeDefined();
  });

  it("shows empty state when no bad actors exist", async () => {
    vi.mocked(api.getBadActors).mockResolvedValue({
      site_id: "plant-a",
      bad_actors: [],
    });

    render(<BadActorsPage />);
    await waitFor(() => {
      expect(screen.getByText(/No bad actor tags found/i)).toBeDefined();
    });
  });

  it("renders error alert when API fails", async () => {
    vi.mocked(api.getBadActors).mockRejectedValue(new Error("Bad actors timeout"));

    render(<BadActorsPage />);
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("Bad actors timeout");
    });
  });

  it("renders bad actor rows when populated", async () => {
    vi.mocked(api.getBadActors).mockResolvedValue({
      site_id: "plant-a",
      bad_actors: [
        {
          tag_name: "PI-101",
          asset_id: "PUMP-1",
          console_id: "C1",
          alarm_type: "HI",
          occurrences: 14,
          previous: 6,
          repeats: 10,
          repeat_ratio: 0.71,
          closed_minutes: 12,
          since_implementation: null,
          volume_pct: 40,
          cumulative_pct: 40,
          avg_recurrence_interval_min: 3.5,
          high_priority_count: 8,
          priorities: { HIGH: 8, MEDIUM: 6 },
          recurrence_rate_per_hour: 0.58,
          flood_contributor: true,
        },
      ],
    });

    render(<BadActorsPage />);
    await waitFor(() => {
      expect(screen.getByText("PI-101")).toBeDefined();
    });
    expect(screen.getByText("PUMP-1")).toBeDefined();
  });
});

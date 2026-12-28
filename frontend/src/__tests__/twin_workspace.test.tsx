import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ImportJobIndicator } from "@/components/animation/ImportJobIndicator";
import { TwinWorkspace } from "@/components/twin/TwinWorkspace";
import * as apiModule from "@/services/api";
import type { TwinSnapshot } from "@/types/twin";

vi.mock("@/components/layout/SessionGate", () => ({
  useSession: () => ({
    user: null,
    siteId: "plant-a",
    role: "operator",
    environment: "SIMULATION",
    hours: 24,
    change: vi.fn(),
  }),
}));

vi.mock("@/components/twin/AssetTiming", () => ({
  AssetTiming: ({ asset }: { asset: string }) => <div>Timing for {asset}</div>,
}));

const makeSnap = (siteId: string, name: string, truncated = false): TwinSnapshot => ({
  site_id: siteId,
  environment: "SIMULATION",
  generated_at: "2026-12-28T10:00:00+00:00",
  source: "OPERATIONAL_ACTIVATION_PROJECTION",
  total: 1,
  limit: 24,
  offset: 0,
  assets: [
    {
      asset_id: "P-204",
      unit_id: "unit-evap",
      name,
      asset_type: "Pump",
      criticality: "HIGH",
      active_count: 2,
      unacknowledged_count: 1,
      critical_count: 1,
      high_count: 0,
    },
  ],
  relationships: [
    {
      relationship_id: "rel-1",
      source_asset_id: "P-204",
      target_asset_id: "HX-03",
      relationship_type: "DISCHARGES_TO",
      provenance: "DEMO_FIXTURE",
    },
  ],
  relationships_truncated: truncated,
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("TwinWorkspace resilience and accessibility", () => {
  it("disables 3D cleanly when WebGL2 is unavailable and keeps list/inspector usable", async () => {
    vi.spyOn(apiModule, "request").mockResolvedValue(
      makeSnap("plant-a", "Pump P-204", true) as never,
    );
    render(<TwinWorkspace siteId="plant-a" />);

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Pump P-204/ })).toBeTruthy(),
    );
    expect(
      (screen.getByRole("button", { name: "Open 3D schematic" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    expect(screen.getByText(/WebGL unavailable/)).toBeTruthy();
    expect(screen.getByText(/Relationships truncated at 500 entries/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open 2D asset graph" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Pump P-204/ }));
    expect(screen.getByRole("region", { name: "Selected equipment inspector" })).toBeTruthy();
    expect(screen.getByText("Timing for P-204")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Inspect alarm history" }).getAttribute("href")).toBe(
      "/alarms?asset=P-204",
    );
  });

  it("discards delayed Plant A response after switching to Plant B", async () => {
    let resolveA!: (v: TwinSnapshot) => void;
    vi.spyOn(apiModule, "request").mockImplementation((path) => {
      if (String(path).includes("plant-a")) {
        return new Promise((resolve) => {
          resolveA = resolve;
        }) as never;
      }
      return Promise.resolve(makeSnap("plant-b", "Plant B Vessel") as never);
    });

    const { rerender } = render(<TwinWorkspace siteId="plant-a" />);
    rerender(<TwinWorkspace siteId="plant-b" />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Plant B Vessel/ })).toBeTruthy(),
    );
    resolveA(makeSnap("plant-a", "Stale Plant A Pump"));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText(/Stale Plant A Pump/)).toBeNull();
  });

  it("keeps last known counts labeled on refresh failure and supports retry", async () => {
    const req = vi
      .spyOn(apiModule, "request")
      .mockResolvedValueOnce(makeSnap("plant-a", "Pump P-204") as never)
      .mockRejectedValueOnce(new Error("Transient 503"))
      .mockResolvedValueOnce(makeSnap("plant-a", "Pump P-204") as never);

    render(<TwinWorkspace siteId="plant-a" />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Pump P-204/ })).toBeTruthy(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Refresh snapshot" }));
    await waitFor(() =>
      expect(screen.getByText(/Last known: Critical activation/)).toBeTruthy(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(screen.queryByText(/Last known:/)).toBeNull(),
    );
    expect(req).toHaveBeenCalledTimes(3);
  });
});

describe("ImportJobIndicator status labels", () => {
  it("supports backend PENDING status and renders static text without animation by default", () => {
    render(<ImportJobIndicator status="PENDING" progress={25} jobId="job-1" />);
    expect(screen.getByRole("status").textContent).toBe("Import queued");
    expect(screen.getByLabelText("Server-reported import progress").getAttribute("value")).toBe(
      "25",
    );
  });

  it("renders failed and completed labels explicitly", () => {
    const { rerender } = render(
      <ImportJobIndicator status="FAILED" progress={0} jobId="job-2" />,
    );
    expect(screen.getByRole("status").textContent).toBe("Import failed");
    rerender(
      <ImportJobIndicator status="COMPLETED" progress={100} jobId="job-2" />,
    );
    expect(screen.getByRole("status").textContent).toBe("Import completed");
  });
});

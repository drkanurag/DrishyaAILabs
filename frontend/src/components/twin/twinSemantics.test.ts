import { describe, expect, it } from "vitest";
import type { TwinAsset } from "@/types/twin";
import { modelKind, recordedAlarmState } from "./twinSemantics";

const base: TwinAsset = {
  asset_id: "synthetic-01",
  unit_id: null,
  name: "Synthetic equipment",
  asset_type: null,
  criticality: null,
  active_count: 0,
  unacknowledged_count: 0,
  critical_count: 0,
  high_count: 0,
};

describe("observational asset states", () => {
  it("does not infer health from zero recorded activations", () => {
    expect(recordedAlarmState(base).label).toBe("No open activations");
    expect(recordedAlarmState(base).color).toBe("#8094a3");
  });

  it("neutralizes stale colors without falsifying last known counts", () => {
    const result = recordedAlarmState(
      { ...base, active_count: 1, critical_count: 1 },
      true,
    );
    expect(result.color).toBe("#657282");
    expect(result.label).toBe("Last known: Critical activation");
  });

  it("does not express a forecast or infer state from registry criticality", () => {
    expect(recordedAlarmState({ ...base, criticality: "CRITICAL" }).label).toBe(
      "No open activations",
    );
  });

  it("maps only explicit registry asset types to schematic silhouettes", () => {
    expect(modelKind("Centrifugal Pump")).toBe("pump");
    expect(modelKind("Gas Compressor")).toBe("compressor");
    expect(modelKind("Heat Exchanger")).toBe("exchanger");
    expect(modelKind("Surge Tank")).toBe("vessel");
    expect(modelKind("Control Valve")).toBe("valve");
    expect(modelKind("Steam Wellhead")).toBe("well");
    expect(modelKind(null)).toBe("generic");
    expect(modelKind("Unknown device")).toBe("generic");
  });
});

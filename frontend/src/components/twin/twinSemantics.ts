import type { TwinAsset } from "@/types/twin";

export type EquipmentModelKind =
  | "pump"
  | "compressor"
  | "vessel"
  | "exchanger"
  | "valve"
  | "well"
  | "generic";

/** Registry-based model selection; never infer equipment type from alarm tag text. */
export function modelKind(assetType: string | null): EquipmentModelKind {
  const value = (assetType ?? "").toLowerCase().trim();
  if (value.includes("pump")) return "pump";
  if (value.includes("compressor")) return "compressor";
  if (value.includes("exchanger")) return "exchanger";
  if (value.includes("tank") || value.includes("vessel") || value.includes("evaporator")) {
    return "vessel";
  }
  if (value.includes("valve")) return "valve";
  if (value.includes("well")) return "well";
  return "generic";
}

/**
 * Derive an observational display label and marker color strictly from
 * recorded open activation counts. Zero open activations does NOT assert health,
 * and registry criticality never implies an active alarm.
 */
export function recordedAlarmState(asset: TwinAsset, stale = false) {
  const label =
    asset.critical_count > 0
      ? "Critical activation"
      : asset.high_count > 0
        ? "High-priority activation"
        : asset.active_count > 0
          ? "Open activation"
          : "No open activations";
  const color = stale
    ? "#657282"
    : asset.critical_count > 0
      ? "#f05d70"
      : asset.high_count > 0
        ? "#ff875f"
        : asset.active_count > 0
          ? "#ffb547"
          : "#8094a3";
  return {
    label: stale ? `Last known: ${label}` : label,
    color,
  };
}

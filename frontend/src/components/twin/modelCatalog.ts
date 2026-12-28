import type { EquipmentModelKind } from "./twinSemantics";

export interface ModelCatalogEntry {
  kind: EquipmentModelKind;
  url: `/models/twin/${string}.glb`;
  author: string;
  source: "spline" | "blender";
  license: string;
  sha256: string;
  triangles: number;
  bytes: number;
}

/**
 * Verified local GLB catalog. Empty by default because neither Spline MCP nor
 * Blender was used to export external GLBs in this build; TwinCanvas renders
 * original procedural Three.js geometry for every equipment family.
 */
export const VERIFIED_TWIN_MODELS: Readonly<
  Partial<Record<EquipmentModelKind, ModelCatalogEntry>>
> = {};

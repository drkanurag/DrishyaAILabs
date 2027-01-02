export interface TwinAsset {
  asset_id: string;
  unit_id: string | null;
  name: string;
  asset_type: string | null;
  criticality: string | null;
  active_count: number;
  unacknowledged_count: number;
  critical_count: number;
  high_count: number;
}

export interface TwinRelation {
  relationship_id: string;
  source_asset_id: string;
  target_asset_id: string;
  relationship_type: string;
  provenance: string | null;
}

export interface TwinSnapshot {
  site_id: string;
  environment: string;
  generated_at: string;
  source: string;
  total: number;
  limit: number;
  offset: number;
  assets: TwinAsset[];
  relationships: TwinRelation[];
  relationships_truncated?: boolean;
}

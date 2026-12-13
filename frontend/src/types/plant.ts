import type { components } from "./generated-api";

export type OverviewMetrics = components["schemas"]["OverviewResponse"];
export type AlarmEvent = components["schemas"]["AlarmEventResponse"];
export type EventPage = components["schemas"]["EventPage"];
export type BadActor = components["schemas"]["BadActor"];
export type BadActorsResponse = components["schemas"]["BadActorsResponse"];
export type FloodWindow = components["schemas"]["FloodWindow"];
export type FloodsResponse = components["schemas"]["FloodsResponse"];
export type ChatteringResponse = components["schemas"]["ChatteringResponse"];

export interface ChatteringPrediction {
  tag_name: string;
  asset_id: string;
  prediction: string;
  is_chattering_predicted: boolean;
  confidence: number | null;
  threshold: number;
  prediction_horizon: string;
  contributing_features: Array<{ feature: string; value: number }>;
  historical_evidence: {
    repeat_10m: number;
    repeat_30m: number;
    repeat_60m: number;
    minutes_since_previous: number;
  };
  model_version: string;
  data_freshness_minutes: number | null;
  limitations: string;
}

export interface NextAlarmPrediction {
  current_alarm_type: string;
  scope_used: string;
  training_transitions: number;
  model_version: string;
  predicted_next_alarm_type: string;
  confidence: number;
  top_k: Array<{ alarm_type: string; probability: number }>;
  switch_candidates: Array<{ alarm_type: string; probability: number }>;
  limitations: string;
}

export interface IncidentRecord {
  incident_id: string;
  site_id: string;
  title: string;
  summary: string | null;
  severity: string;
  status: string;
  asset_id: string | null;
  assigned_to: string | null;
  created_at: string;
  updated_at: string;
}

export interface InvestigationRecord {
  investigation_id: string;
  site_id: string;
  question: string;
  answer: string;
  relevant_assets?: string[];
  relevant_alarms?: string[];
  citations: Array<{
    source_type: string;
    reference_id: string;
    excerpt: string;
  }>;
  confidence: string;
  created_at: string;
}

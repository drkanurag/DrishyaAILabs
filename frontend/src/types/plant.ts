export interface OverviewMetrics {
  activations: number;
  previous_activations: number;
  risk_contributions?: Record<string, number>;
  site_id: string;
  environment: string;
  last_updated: string;
  kpis: {
    critical_alarms?: number;
    active_alarms: number;
    flood_windows: number;
    chattering_tags: number;
    open_incidents: number;
  };
  priority_distribution: Record<string, { count: number; pct: number }>;
  timeline: Array<{
    time: string;
    total: number;
    high: number;
    medium: number;
    low: number;
  }>;
  console_workload: Array<{
    console_id: string;
    total_alarms: number;
    alarms_per_hour: number;
    isa18_status: string;
  }>;
  plant_risk_score: number;
  risk_explanation?: string;
  plant_risk_level: string;
  is_simulation?: boolean;
}

export interface AlarmEvent {
  event_id: string;
  source_event_id: string;
  site_id: string;
  asset_id: string | null;
  console_id: string | null;
  tag_name: string;
  alarm_type: string;
  state: "ACTIVE" | "CLEARED" | "ACKNOWLEDGED";
  priority: string | null;
  message: string | null;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  occurred_at: string;
  received_at: string;
  provenance: string;
}

export interface BadActor {
  previous: number;
  repeats: number;
  repeat_ratio: number;
  since_implementation: number | null;
  closed_minutes: number | null;
  tag_name: string;
  asset_id: string | null;
  console_id: string | null;
  alarm_type: string;
  occurrences: number;
  volume_pct: number;
  cumulative_pct: number;
  recurrence_rate_per_hour: number;
  avg_recurrence_interval_min: number;
  flood_contributor: boolean;
  high_priority_count: number;
}

export interface FloodWindow {
  active: boolean;
  window_start: string;
  episode: number;
  priorities: Record<string, number>;
  console_id: string;
  start_time: string;
  end_time: string;
  duration_minutes: number;
  alarm_count: number;
  peak_10m_rate: number;
  affected_assets: string[];
  repeated_alarm_contribution_pct: number;
}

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

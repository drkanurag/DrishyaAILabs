export interface UserProfile {
  user_id: string;
  username: string;
  full_name: string;
  role: "operator" | "engineer" | "admin";
  site_ids: string[];
}

export interface SiteRecord {
  site_id: string;
  name: string;
  region: string | null;
  timezone: string;
  environment: string;
  flood_entry_threshold: number;
  flood_exit_threshold: number;
  chattering_min_repeats_30m: number;
}

export interface RiskFactor {
  factor: string;
  count: number;
  weight: number;
  contribution: number;
}

export interface OverviewMetrics {
  site_id: string;
  environment: string;
  window_hours: number;
  last_updated: string;
  kpis: {
    total_events: number;
    active_alarms: number;
    critical_alarms: number;
    flood_windows: number;
    chattering_tags: number;
    open_incidents: number;
    plant_risk_score: number;
  };
  risk_assessment: {
    risk_score: number;
    risk_level: string;
    contributing_factors: RiskFactor[];
    timestamp: string;
    explanation: string;
  };
  priority_distribution: Record<string, number>;
  console_workload: Array<{ console_id: string; alarms: number }>;
  hourly_timeline: Array<{ time: string; total: number; high: number; medium: number; low: number }>;
  top_bad_actors: BadActor[];
}

export interface AlarmEvent {
  event_id: string;
  stream_seq?: number;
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
  tag_name: string;
  asset_id: string | null;
  console_id: string | null;
  occurrences: number;
  repeated_occurrences: number;
  repeat_ratio: number;
  volume_pct: number;
  cumulative_pct: number;
  priority_distribution: Record<string, number>;
  active_span_minutes: number;
  avg_interval_minutes: number;
}

export interface FloodWindow {
  console_id: string;
  start_time: string;
  end_time: string;
  duration_minutes: number;
  alarm_count: number;
  peak_10m_rate: number;
  affected_assets: string[];
  repeated_alarm_contribution_pct: number;
  severity_distribution?: Record<string, number>;
  operator_workload_alarms_per_min?: number;
  is_active?: boolean;
}

export interface ChatteringPrediction {
  tag_name: string;
  asset_id: string;
  prediction: string;
  is_chattering_predicted: boolean;
  probability?: number;
  confidence: number;
  measured_test_roc_auc?: number | null;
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
  is_reliable: boolean;
  confidence_level: string;
  top_k: Array<{ alarm_type: string; probability: number }>;
  limitations: string;
}

export interface EvidenceItem {
  source_id: string;
  source_type: "SOP" | "ALARM" | "INCIDENT" | "ASSET" | "REPORT" | "INVESTIGATION";
  title: string;
  excerpt: string;
  relevance_score: number;
}

export interface InvestigationRecord {
  investigation_id: string;
  site_id: string;
  incident_id?: string | null;
  question: string;
  answer: string;
  confidence: "HIGH" | "MEDIUM" | "LOW";
  status: "ANSWERED" | "INSUFFICIENT_EVIDENCE" | "LLM_UNAVAILABLE";
  llm_mode?: string;
  citations: EvidenceItem[];
  recommended_actions: string[];
  hypotheses?: Array<Record<string, unknown>>;
  created_by?: string;
  created_at: string;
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
  root_cause_status?: string;
  confirmed_root_cause?: string | null;
  created_at: string;
  updated_at: string;
}

export interface NotificationRecord {
  notification_id: string;
  site_id: string;
  category: string;
  priority: string;
  title: string;
  message: string;
  resource_type: string | null;
  resource_id: string | null;
  is_read: boolean;
  created_at: string;
}

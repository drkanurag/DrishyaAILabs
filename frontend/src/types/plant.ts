export interface AssistantCitation {
  source_id: string;
  source_type: string;
  reference_id: string;
  title?: string;
  excerpt: string;
  relevance_score?: number;
}

export interface AssistantContext {
  section?: string | null;
  revision_id?: string | null;
  plant_area?: string | null;
  alarm_group?: string | null;
  alarm_type?: string | null;
  tag_name?: string | null;
  date_start?: string | null;
  date_end?: string | null;
}

export type AssistantResponseStatus =
  | "ANSWERED"
  | "OUT_OF_SCOPE"
  | "INSUFFICIENT_EVIDENCE"
  | "SAFETY_RESTRICTED"
  | "PROVIDER_UNAVAILABLE";

export interface InvestigationRecord {
  investigation_id: string;
  site_id: string;
  question: string;
  answer: string;
  status?: AssistantResponseStatus;
  provider_mode?: "GEMINI" | "LOCAL_EVIDENCE" | "GUARDRAIL";
  mode?: "GEMINI" | "LOCAL_EVIDENCE" | "GUARDRAIL";
  summary?: string;
  verified_findings?: string[];
  suggested_review_steps?: string[];
  limitations?: string[];
  related_dashboard_section?: string | null;
  citations: AssistantCitation[];
  confidence: string;
  created_at: string;
}

export interface AssistantStatus {
  name?: string;
  enabled: boolean;
  external_evidence_approved: boolean;
  gemini_available: boolean;
  model: string | null;
  provider_mode: "GEMINI" | "LOCAL_EVIDENCE";
  reason: string;
}

export interface HistoricalKpiItem {
  id: string;
  title: string;
  formula: string;
  baseline: string;
  target: number;
  actual: number | null;
  actual_specificity?: number | null;
  specificity_guardrail?: number;
  flood_time_guideline?: number;
  presentation_reported_accuracy?: number;
  holdout_transitions?: number;
  baseline_actual?: number | null;
  operational_prediction_enabled?: boolean;
  measurement_window: string;
  source: string;
  status: string;
  definition: string;
  limitation: string;
}

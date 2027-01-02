export type Profile = {
  user_id: string;
  username: string;
  full_name: string;
  role: string;
  site_id: string;
  expires: number;
  engineer_review?: boolean;
  sites: { site_id: string; name: string; role: string; environment: string }[];
};

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

let contextGeneration = 0;
export function getContextGeneration() {
  return contextGeneration;
}
export function invalidateContext() {
  contextGeneration += 1;
}

export let site = "";
export let profile: Profile;
export let hours = 24;
export let role = "";
export let username = "";
export let environment = "";

export function activate(user: Profile, range = hours) {
  if (site !== user.site_id || profile?.user_id !== user.user_id) {
    invalidateContext();
  }
  profile = user;
  site = user.site_id;
  role = user.role;
  username = user.username;
  hours = range;
  environment = user.sites.find((s) => s.site_id === site)?.environment || "";
}

export function deactivate() {
  invalidateContext();
  profile = undefined as unknown as Profile;
  site = "";
  role = "";
  username = "";
  environment = "";
}

export function scoped(path: string) {
  const url = new URL(path, location.origin);
  if (
    site &&
    !url.pathname.match(/auth\/(login|csrf)$/) &&
    !url.searchParams.has("site_id")
  ) {
    url.searchParams.set("site_id", site);
  }
  return url.pathname + url.search;
}

export type RequestOptions = RequestInit & {
  suppressGlobalError?: boolean;
  failureScope?: "local" | "global";
  timeoutMs?: number;
};

export async function request<T>(
  path: string,
  init: RequestOptions = {},
): Promise<T> {
  const {
    suppressGlobalError = false,
    failureScope = "global",
    timeoutMs = 15_000,
    ...fetchInit
  } = init;
  const headers = new Headers(fetchInit.headers);
  if (fetchInit.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (fetchInit.method && fetchInit.method !== "GET") {
    const csrf = document.cookie.match(/(?:^|;\s*)drishya_csrf=([^;]+)/)?.[1];
    if (csrf) headers.set("X-CSRF-Token", decodeURIComponent(csrf));
  }
  const active = site;
  const requestGeneration = getContextGeneration();
  const stillCurrent = () =>
    requestGeneration === getContextGeneration() && active === site;
  const controller = new AbortController();
  let timedOut = false;
  const cancel = () => controller.abort();
  if (fetchInit.signal?.aborted) cancel();
  else fetchInit.signal?.addEventListener("abort", cancel, { once: true });
  const timer = setTimeout(() => {
    timedOut = true;
    cancel();
  }, timeoutMs);
  try {
    const res = await fetch(scoped(path), {
      ...fetchInit,
      credentials: "include",
      headers,
      signal: controller.signal,
      cache: "no-store",
    });
    const body =
      res.status === 204 ? undefined : await res.json().catch(() => null);
    if (!res.ok) {
      throw new ApiError(
        typeof body?.detail === "string"
          ? body.detail
          : "Request failed (" + res.status + ")",
        res.status,
      );
    }
    if (body === null) throw new ApiError("Invalid server response", 502);
    return body as T;
  } catch (e) {
    if (fetchInit.signal?.aborted) throw e;
    if (controller.signal.aborted && timedOut) {
      const timeoutError = new ApiError("Request timed out", 504);
      if (stillCurrent() && failureScope === "global" && !suppressGlobalError) {
        window.dispatchEvent(
          new CustomEvent("api-failure", { detail: timeoutError }),
        );
      }
      throw timeoutError;
    }
    const err =
      e instanceof ApiError
        ? e
        : new ApiError("Server unavailable or request timed out", 0);
    if (
      stillCurrent() &&
      !path.includes("/auth/login") &&
      !path.includes("/auth/csrf") &&
      (err.status === 401 ||
        (failureScope === "global" && !suppressGlobalError))
    ) {
      window.dispatchEvent(new CustomEvent("api-failure", { detail: err }));
    }
    throw err;
  } finally {
    clearTimeout(timer);
    fetchInit.signal?.removeEventListener("abort", cancel);
  }
}

export const post = <T = unknown>(path: string, body?: unknown) =>
  request<T>("/api/v1/" + path, { method: "POST", body: JSON.stringify(body) });

export function csv(name: string, rows: object[]) {
  if (!rows.length) return;
  const quote = (cell: unknown) => {
    let s = String(cell ?? "");
    if (/^[\s]*[=+@-]/.test(s)) s = "'" + s;
    return '"' + s.replaceAll('"', '""') + '"';
  };
  const cols = Object.keys(rows[0]);
  const data = [
    cols,
    ...rows.map((row) =>
      cols.map((key) => (row as Record<string, unknown>)[key]),
    ),
  ]
    .map((r) => r.map(quote).join(","))
    .join("\r\n");
  const a = document.createElement("a");
  a.download = name + ".csv";
  a.href = URL.createObjectURL(new Blob([data], { type: "text/csv" }));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

export type DatasetStatus = {
  site_id: string;
  historical: {
    active_revision_id: string | null;
    records: number;
    unique_tags: number;
    coverage_start: string | null;
    coverage_end: string | null;
    coverage_end_exclusive: string | null;
    source: string;
  };
  operational: {
    events: number;
    latest_event_at: string | null;
    source: string;
  };
  latest_import: {
    import_id: string;
    dataset_version: string;
    status: string;
    imported_rows: number;
    coverage_start: string | null;
    coverage_end: string | null;
    completed_at: string | null;
  } | null;
};

export type HistoricalOverview = {
  range: { first_at: string | null; last_at: string | null; timezone: string };
  totals: {
    records: number;
    unique_tags: number;
    alarm_groups: number;
    three_k_series: number;
    evaporator_records: number;
    miscellaneous_records: number;
  };
  severity: { severity: number; count: number }[];
  alarm_types: { alarm_type: string; count: number }[];
  plant_area: { plant_area: string; count: number }[];
  grouping_counts?: { alarm_group: string; count: number }[];
  note: string;
};

export type HistoricalTimeline = {
  bucket: string;
  points: { bucket: string | number; count: number }[];
  shift_totals?: { shift: string; count: number }[];
  range: { first_at: string | null; last_at: string | null };
};

export type HistoricalTags = {
  tags: {
    tag_name: string;
    alarm_group: string;
    alarm_type: string;
    count: number;
    share_pct?: number;
    cum_pct?: number;
    avg_repeat_interval_min?: number | null;
    first_at: string;
    last_at: string;
  }[];
  groups: { alarm_group: string; count: number }[];
  pareto?: {
    total_records: number;
    total_tags: number;
    tags_for_50pct: number;
    tags_for_80pct: number;
    top_10_share_pct: number;
  };
  tag_count: number;
};

export type HistoricalTagHistory = {
  tag_name: string;
  total: number;
  first_at?: string;
  last_at?: string;
  peak_60_second_count: number;
  case_chattering_proxy: boolean;
  peak_30_minute_count: number;
  median_gap_seconds: number | null;
  severity_counts: Record<string, number>;
  groups: string[];
  alarm_types: string[];
  items: {
    record_id: string;
    occurred_at: string;
    severity: number;
    alarm_group: string;
    alarm_type: string;
    plant_area: string;
    source_sheet: string;
    source_row_id: number;
  }[];
};

export type HistoricalEvents = {
  total: number;
  limit: number;
  offset: number;
  sort_by: string;
  order: string;
  items: {
    record_id: string;
    revision_id: string;
    source_sheet: string;
    source_row_id: number;
    occurred_at: string;
    tag_name: string;
    severity: number;
    alarm_group: string;
    alarm_type: string;
    duplicate_fingerprint: string;
    original_values: Record<string, unknown>;
    normalized_values: Record<string, unknown>;
  }[];
};

export type HistoricalFloods = {
  rule: {
    window_minutes: number;
    threshold: number;
    definition: string;
    scope: string;
  };
  episodes: {
    started_at: string;
    ended_at: string;
    duration_seconds: number;
    ongoing: boolean;
    alarm_records: number;
    peak_rolling_alarm_count: number;
    severity_distribution: Record<string, number>;
    alarm_type_distribution?: Record<string, number>;
    affected_tags: string[];
    repeated_record_count: number;
  }[];
  episode_count: number;
  peak_rolling_alarm_count?: number;
  monthly: { month: string; floods: number }[];
  time_in_flood_seconds: number;
  monitored_time_seconds: number | null;
  time_in_flood_percent: number | null;
  status: string;
  records: number;
  note: string;
};

export type HistoricalChattering = {
  rule: {
    min_repeats: number;
    window_minutes: number;
    definition: string;
    case_definition: string;
    recurrence_definition: string;
  };
  tags: {
    tag_name: string;
    alarm_group: string;
    alarm_type: string;
    raw_record_count: number;
    distinct_pattern_count: number;
    repeated_record_count: number;
    peak_60_second_count: number;
    peak_60_second_identity?: number;
    case_chattering_proxy: boolean;
    peak_30_minute_count: number;
    recurring_30_minute: boolean;
    avg_repeat_gap_seconds?: number | null;
  }[];
  identity_count: number;
  case_proxy_count: number;
  recurring_30_minute_count: number;
  confirmed_lifecycle_chattering: { available: boolean; reason: string };
  retrospective_chb: {
    available: boolean;
    reason?: string;
    status?: string;
    counts?: { sheet: string; label: number; count: number }[];
  };
  note: string;
};

export type ChronologicalTransitionMatrix = {
  scope: string;
  max_gap_minutes: number;
  counts: Record<string, Record<string, number>>;
  probabilities: Record<string, Record<string, number>>;
  row_transition_counts: Record<string, number>;
  excluded_equal_timestamps: number;
  excluded_large_gaps: number;
  eligible_transitions: number;
};

export type HistoricalMarkov = {
  available: boolean;
  reason?: string;
  types?: string[];
  counts?: Record<string, Record<string, number>>;
  probabilities?: Record<string, Record<string, number>>;
  most_likely_next?: Record<string, string | null>;
  row_transition_counts?: Record<string, number>;
  ties?: Record<string, string[]>;
  chronological_training_counts?: Record<string, Record<string, number>>;
  chronological_training_probabilities?: Record<string, Record<string, number>>;
  chronological_live?: ChronologicalTransitionMatrix;
  chronological_evaporator?: ChronologicalTransitionMatrix;
  chronological_evaluation?: {
    status: string;
    split_method?: string;
    split_at?: string | null;
    training_transitions?: number;
    holdout_transitions?: number;
    scored_holdout_transitions?: number;
    prediction_coverage?: number | null;
    top1_accuracy?: number | null;
    majority_baseline_accuracy?: number | null;
    release_eligible?: boolean;
    operational_predictions_enabled?: boolean;
    limitations?: string[];
  };
  operational_predictions_enabled?: boolean;
  meaning?: string;
  dataset_version?: string;
};

export type CaseStudy = {
  available: boolean;
  date: string;
  reason?: string;
  revision_id?: string;
  day_records?: number;
  day_unique_tag_names?: number;
  first_shift_records?: number;
  first_shift_unique_tag_names?: number;
  hourly_06_to_14?: { hour: string; records: number }[];
  narrative_reported_unique_alarms?: number;
  narrative_source?: string;
  narrative_discrepancy?: {
    status: string;
    actual_workbook_tag_names: number;
    narrative_reported_unique_alarms: number;
  };
  coverage_warning?: string;
  source: string;
};

export type ModelMetricSet = {
  recall?: number;
  precision?: number;
  specificity?: number;
  f1?: number;
  balanced_accuracy?: number;
  roc_auc?: number;
  pr_auc?: number;
  confusion_matrix?: { tp: number; fn: number; fp: number; tn: number };
  [key: string]: unknown;
};

export type HistoricalModelEvaluation = {
  dataset_version: string | null;
  protocol: Record<string, unknown> | null;
  recommended_model: string;
  deployment_allowed: boolean;
  chattering_classification: {
    models: Array<{
      id: string;
      name: string;
      validation: ModelMetricSet;
      test_sheet_overlapping: ModelMetricSet;
      threshold_selection: Record<string, unknown>;
      recommended_experimental: boolean;
      deployment_eligible: boolean;
    }>;
    data_quality: Record<string, unknown> | null;
    duplicate_findings: Record<string, unknown> | null;
    midterm_comparison: {
      note: string;
      overlapping_test_sheet_warning: string;
    };
    chb_profile: Record<string, unknown> | null;
  };
  flood_forecast_research: {
    status: string;
    models_evaluated: string[];
    recorded_xgboost_test_recall: number;
    recorded_xgboost_detected: string;
    operational_enabled: boolean;
    note: string;
  };
  next_alarm_category: {
    status: string;
    target_accuracy: number;
    operational_enabled: boolean;
    end_term_presentation_comparison: Array<{
      model: string;
      accuracy: number;
      notes: string;
    }>;
    earlier_chronological_note: string;
    note: string;
  };
  audit_summary: Record<string, unknown> | null;
  source_artifacts: string[];
};

export type ImportResult = {
  status: string;
  import_id?: string;
  imported_rows?: number;
  stored_rows?: number;
  rejected_rows?: number;
  duplicate_rows?: number;
  coverage_start?: string;
  coverage_end?: string;
  file_sha256?: string;
  message?: string;
  sheets?: { training_rows: number; test_rows: number; historical_rows: number };
  unique_tags?: number;
  severity_counts?: Record<string, number>;
  alarm_type_counts?: Record<string, number>;
  preview?: {
    source_order: number;
    occurred_at: string;
    tag_name: string;
    severity: number;
    alarm_group: string;
    alarm_type: string;
  }[];
};

export type DatasetImportJob = {
  job_id: string;
  status: "PENDING" | "RUNNING" | "COMPLETED" | "FAILED";
  mode?: "dry_run" | "apply";
  progress?: number;
  result?: ImportResult;
  last_error?: string | null;
};

export type HistoricalDataQuality = {
  available: boolean;
  status?: string;
  reason?: string;
  revision?: {
    import_id: string;
    dataset_version: string;
    status: string;
    source_rows: number;
    imported_rows: number;
    rejected_rows: number;
    duplicate_rows: number;
    coverage_start: string | null;
    coverage_end: string | null;
    source_metadata: Record<string, unknown>;
    quality_report: {
      audit?: Record<string, unknown>;
      chronological_markov?: Record<string, unknown>;
      [key: string]: unknown;
    };
  };
  active_revision?: HistoricalDataQuality["revision"] | null;
  latest_import?: HistoricalDataQuality["revision"] | null;
  limitations?: string[];
  import_errors?: {
    error_id: string;
    error_code: string;
    safe_message: string;
    created_at: string;
  }[];
};

function withSite(path: string, siteId?: string): string {
  if (!siteId) return path;
  const sep = path.includes("?") ? "&" : "?";
  return `${path}${sep}site_id=${encodeURIComponent(siteId)}`;
}

export const api = {
  datasetStatus: (siteId?: string, opts?: RequestOptions) =>
    request<DatasetStatus>(withSite("/api/v1/datasets/status", siteId), opts),
  datasetImports: (limit = 20, siteId?: string, opts?: RequestOptions) =>
    request<{
      items: Array<Record<string, unknown>>;
      jobs: Array<Record<string, unknown>>;
    }>(withSite(`/api/v1/datasets/imports?limit=${limit}`, siteId), opts),
  datasetImportJob: (jobId: string, siteId?: string, opts?: RequestOptions) =>
    request<DatasetImportJob>(
      withSite(`/api/v1/datasets/imports/${encodeURIComponent(jobId)}`, siteId),
      opts,
    ),
  historicalDataQuality: (siteId?: string, opts?: RequestOptions) =>
    request<HistoricalDataQuality>(
      withSite("/api/v1/historical/data-quality", siteId),
      opts,
    ),
  historicalOverview: (query = "", siteId?: string, opts?: RequestOptions) =>
    request<HistoricalOverview>(
      withSite(`/api/v1/historical/overview?${query}`, siteId),
      opts,
    ),
  historicalTimeline: (
    query = "",
    bucket = "month",
    siteId?: string,
    opts?: RequestOptions,
  ) =>
    request<HistoricalTimeline>(
      withSite(`/api/v1/historical/timeline?bucket=${bucket}&${query}`, siteId),
      opts,
    ),
  historicalTags: (
    query = "",
    limit = 10,
    order = "desc",
    siteId?: string,
    opts?: RequestOptions,
  ) =>
    request<HistoricalTags>(
      withSite(
        `/api/v1/historical/tags?limit=${limit}&order=${order}&${query}`,
        siteId,
      ),
      opts,
    ),
  historicalTagHistory: (
    tag: string,
    query = "",
    limit = 100,
    siteId?: string,
    opts?: RequestOptions,
  ) =>
    request<HistoricalTagHistory>(
      withSite(
        `/api/v1/historical/tag-history?tag=${encodeURIComponent(tag)}&limit=${limit}&${query}`,
        siteId,
      ),
      opts,
    ),
  historicalEvents: (
    query = "",
    limit = 50,
    offset = 0,
    sortBy = "occurred_at",
    order = "asc",
    siteId?: string,
    opts?: RequestOptions,
  ) =>
    request<HistoricalEvents>(
      withSite(
        `/api/v1/historical/events?limit=${limit}&offset=${offset}&sort_by=${sortBy}&order=${order}&${query}`,
        siteId,
      ),
      opts,
    ),
  historicalFloods: (query = "", siteId?: string, opts?: RequestOptions) =>
    request<HistoricalFloods>(
      withSite(`/api/v1/historical/floods?${query}`, siteId),
      opts,
    ),
  historicalChattering: (query = "", siteId?: string, opts?: RequestOptions) =>
    request<HistoricalChattering>(
      withSite(`/api/v1/historical/chattering?${query}`, siteId),
      opts,
    ),
  historicalMarkov: (
    siteId?: string,
    opts?: RequestOptions,
    revisionId?: string | null,
  ) =>
    request<HistoricalMarkov>(
      withSite(
        revisionId
          ? `/api/v1/historical/markov?revision_id=${encodeURIComponent(revisionId)}`
          : "/api/v1/historical/markov",
        siteId,
      ),
      opts,
    ),
  historicalKpis: (siteId?: string, opts?: RequestOptions) =>
    request<{ site_id: string; items: import("@/types/plant").HistoricalKpiItem[] }>(
      withSite("/api/v1/historical/kpis", siteId),
      opts,
    ),
  historicalModelEvaluation: (siteId?: string, opts?: RequestOptions) =>
    request<HistoricalModelEvaluation>(
      withSite("/api/v1/historical/model-evaluation", siteId),
      opts,
    ),
  caseStudy: (siteId?: string, opts?: RequestOptions) =>
    request<CaseStudy>(withSite("/api/v1/historical/case-study", siteId), opts),
  uploadDataset: async (
    file: File,
    mode: "dry_run" | "apply",
    version: string,
    replace = false,
    options: {
      signal?: AbortSignal;
      timeoutMs?: number;
      idempotencyKey?: string;
    } = {},
  ): Promise<DatasetImportJob> => {
    const headers = new Headers({ "Content-Type": "application/octet-stream" });
    const csrf = document.cookie.match(/(?:^|;\s*)drishya_csrf=([^;]+)/)?.[1];
    if (csrf) headers.set("X-CSRF-Token", decodeURIComponent(csrf));
    if (options.idempotencyKey) {
      headers.set("Idempotency-Key", options.idempotencyKey);
    }
    const qs = new URLSearchParams({
      mode,
      version,
      replace: String(replace),
      filename: file.name,
    });
    const controller = new AbortController();
    const timeoutMs = options.timeoutMs ?? 60000;
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const onExternalAbort = () => controller.abort();
    options.signal?.addEventListener("abort", onExternalAbort, { once: true });
    if (options.signal?.aborted) controller.abort();
    try {
      const res = await fetch(scoped(`/api/v1/datasets/imports?${qs}`), {
        method: "POST",
        body: file,
        headers,
        credentials: "include",
        cache: "no-store",
        signal: controller.signal,
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        throw new ApiError(
          typeof body?.detail === "string"
            ? body.detail
            : "Import failed (" + res.status + ")",
          res.status,
        );
      }
      return body as DatasetImportJob;
    } catch (error) {
      if (error instanceof ApiError) throw error;
      if (controller.signal.aborted) {
        if (options.signal?.aborted) {
          throw new DOMException("Upload cancelled", "AbortError");
        }
        throw new ApiError(
          "Upload timed out. Check Import jobs before resubmitting.",
          408,
        );
      }
      throw new ApiError("Upload failed", 0);
    } finally {
      clearTimeout(timer);
      options.signal?.removeEventListener("abort", onExternalAbort);
    }
  },
  assistantStatus: (siteId?: string, opts?: RequestOptions) =>
    request<import("@/types/plant").AssistantStatus>(
      withSite("/api/v1/investigations/status", siteId),
      opts,
    ),
  askCopilot: (
    question: string,
    context?: import("@/types/plant").AssistantContext,
    opts?: RequestOptions,
  ) =>
    request<import("@/types/plant").InvestigationRecord>(
      "/api/v1/investigations",
      {
        ...opts,
        method: "POST",
        suppressGlobalError: opts?.suppressGlobalError ?? true,
        timeoutMs: opts?.timeoutMs ?? 30_000,
        body: JSON.stringify({ site_id: site, question, context }),
      },
    ),
  getInvestigations: (siteId?: string, opts?: RequestOptions) =>
    request<{ items: import("@/types/plant").InvestigationRecord[] }>(
      withSite("/api/v1/investigations", siteId),
      opts,
    ),
  clearInvestigations: (siteId?: string, opts?: RequestOptions) =>
    request<{ deleted: number }>(
      withSite("/api/v1/investigations", siteId),
      { ...opts, method: "DELETE", suppressGlobalError: true },
    ),
  submitFeedback: (payload: {
    target_type: string;
    target_id: string;
    feedback_category: string;
    notes?: string;
  }) =>
    request<{ feedback_id: string }>("/api/v1/feedback", {
      method: "POST",
      body: JSON.stringify({ site_id: site, ...payload }),
    }),
  getAdaptersStatus: () =>
    request<{ adapters: Array<Record<string, unknown>> }>(
      "/api/v1/events/adapters/status",
    ),
  getAuditLogs: () =>
    request<{ items: Array<Record<string, unknown>> }>(
      "/api/v1/audit-logs?limit=25",
    ),
  login: (username: string, password: string) =>
    request<{ user: Profile }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
};

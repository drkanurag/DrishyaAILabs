import type { AlarmEvent } from "@/types/plant";

export type Profile = {
  user_id: string;
  username: string;
  full_name: string;
  role: string;
  site_id: string;
  expires: number;
  engineer_review?: boolean;
  sites: {
    site_id: string;
    name: string;
    role: string;
    environment: string;
    timezone?: string | null;
  }[];
};
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
export type UnresolvedAlarm = Pick<
  AlarmEvent,
  | "tag_name"
  | "asset_id"
  | "console_id"
  | "alarm_type"
  | "state"
  | "priority"
  | "message"
  | "occurred_at"
  | "acknowledged_by"
  | "acknowledged_at"
  | "provenance"
> & { alarm_id: string; instance_id: string; repeat_count: number };

export type UnresolvedAlarmPage = {
  items: UnresolvedAlarm[];
  limit: number;
  offset: number;
  next_offset: number | null;
  total_unresolved: number;
  total_critical: number;
  total_unacknowledged: number;
};

const pendingReads = new Map<string, Promise<unknown>>();
let sessionEpoch = 0;
export function clearReadScope() {
  sessionEpoch++;
  pendingReads.clear();
}
export let site = "";
export let profile: Profile;
export let hours = 24;
export let role = "";
export let username = "";
export let environment = "";
export let plantTimezone: string | null = null;
export function activate(user: Profile, range = hours) {
  clearReadScope();
  profile = user;
  site = user.site_id;
  role = user.role;
  username = user.username;
  hours = range;
  const selectedPlant = user.sites.find((s) => s.site_id === site);
  environment = selectedPlant?.environment || "";
  plantTimezone = selectedPlant?.timezone ?? null;
}
export function scoped(path: string) {
  const url = new URL(path, location.origin);
  if (
    site &&
    !url.pathname.match(/auth\/(login|csrf)$/) &&
    !url.searchParams.has("site_id")
  )
    url.searchParams.set("site_id", site);
  return url.pathname + url.search;
}
export async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type"))
    headers.set("Content-Type", "application/json");
  if (init.method && init.method !== "GET") {
    const csrf = document.cookie.match(/(?:^|;\s*)drishya_csrf=([^;]+)/)?.[1];
    if (csrf) headers.set("X-CSRF-Token", decodeURIComponent(csrf));
  }
  const active = sessionEpoch;
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (init.signal?.aborted) abort();
  init.signal?.addEventListener("abort", abort, { once: true });
  const timer = setTimeout(abort, 15000);
  try {
    const res = await fetch(scoped(path), {
      ...init,
      credentials: "include",
      headers,
      signal: controller.signal,
      cache: "no-store",
    });
    const body =
      res.status === 204 ? undefined : await res.json().catch(() => null);
    if (!res.ok)
      throw new ApiError(
        typeof body?.detail === "string"
          ? body.detail
          : "Request failed (" + res.status + ")",
        res.status,
      );
    if (body === null) throw new ApiError("Invalid server response", 502);
    return body as T;
  } catch (e) {
    const err =
      e instanceof ApiError
        ? e
        : new ApiError("Server unavailable or request timed out", 0);
    if (
      !init.signal?.aborted &&
      active === sessionEpoch &&
      !path.includes("/auth/login") &&
      !path.includes("/auth/csrf")
    )
      window.dispatchEvent(new CustomEvent("api-failure", { detail: err }));
    throw err;
  } finally {
    clearTimeout(timer);
    init.signal?.removeEventListener("abort", abort);
  }
}
// Only share simultaneous reads; never cache server responses after resolution.
function dashboardRead<T>(path: string, signal?: AbortSignal): Promise<T> {
  if (signal) return request<T>(path, { signal });
  const key = scoped(path);
  const pending = pendingReads.get(key);
  if (pending) return pending as Promise<T>;
  const read = request<T>(key).finally(() => {
    if (pendingReads.get(key) === read) pendingReads.delete(key);
  });
  pendingReads.set(key, read);
  return read;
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
    records: number;
    unique_tags: number;
    coverage_start: string | null;
    coverage_end: string | null;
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
    first_at: string;
    last_at: string;
  }[];
  groups: { alarm_group: string; count: number }[];
  tag_count: number;
};

export type HistoricalFloods = {
  rule: { window_minutes: number; threshold: number; scope: string };
  episodes: {
    started_at: string;
    ended_at: string;
    alarms: number;
    peak_per_10_min: number | null;
    minutes: number;
  }[];
  episode_count: number;
  monthly: { month: string; floods: number }[];
  time_in_flood_percent: number | null;
  records: number;
  note: string;
};

export type HistoricalChattering = {
  case_rule: {
    window_seconds: number;
    min_occurrences: number;
    definition: string;
    qualifying_tags: number;
  };
  case_tags: {
    tag_name: string;
    case_repetition_episodes: number;
    case_repetition_occurrences: number;
    case_peak_per_minute: number;
  }[];
  rule: { min_repeats: number; definition: string };
  tags: {
    tag_name: string;
    repeated_minutes: number;
    occurrences: number;
    peak_per_minute: number;
  }[];
  tag_count: number;
  note: string;
};

export type HistoricalMarkov = {
  available: boolean;
  reason?: string;
  types?: string[];
  counts?: Record<string, Record<string, number>>;
  probabilities?: Record<string, Record<string, number>>;
  most_likely_next?: Record<string, string>;
  meaning?: string;
  dataset_version?: string;
};

export type CaseStudy = {
  date: string;
  exhibit_1: { hour: string; alarms: number }[];
  first_shift_alarms: number;
  first_shift_unique_tags: number;
  day_alarms: number;
  day_unique_tags: number;
  shifts: { shift: string; hours: string }[];
  operators_per_shift: string;
  source: string;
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
  sheets?: {
    training_rows: number;
    test_rows: number;
    historical_rows: number;
  };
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

export const api = {
  datasetStatus: () => request<DatasetStatus>("/api/v1/datasets/status"),
  datasetImports: (limit = 20) =>
    request<{ items: Array<Record<string, unknown>> }>(
      `/api/v1/datasets/imports?limit=${limit}`,
    ),
  historicalOverview: (query = "") =>
    request<HistoricalOverview>(`/api/v1/historical/overview?${query}`),
  historicalTimeline: (query = "", bucket = "month") =>
    request<HistoricalTimeline>(
      `/api/v1/historical/timeline?bucket=${bucket}&${query}`,
    ),
  historicalTags: (query = "", limit = 10, order = "desc") =>
    request<HistoricalTags>(
      `/api/v1/historical/tags?limit=${limit}&order=${order}&${query}`,
    ),
  historicalFloods: (query = "") =>
    request<HistoricalFloods>(`/api/v1/historical/floods?${query}`),
  historicalChattering: (query = "") =>
    request<HistoricalChattering>(`/api/v1/historical/chattering?${query}`),
  historicalMarkov: () =>
    request<HistoricalMarkov>("/api/v1/historical/markov"),
  caseStudy: () => request<CaseStudy>("/api/v1/historical/case-study"),
  uploadDataset: async (
    file: File,
    mode: "dry_run" | "apply",
    version: string,
    replace = false,
  ): Promise<ImportResult> => {
    const headers = new Headers({ "Content-Type": "application/octet-stream" });
    const csrf = document.cookie.match(/(?:^|;\s*)drishya_csrf=([^;]+)/)?.[1];
    if (csrf) headers.set("X-CSRF-Token", decodeURIComponent(csrf));
    const qs = new URLSearchParams({
      mode,
      version,
      replace: String(replace),
    });
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 240000);
    try {
      const res = await fetch(scoped(`/api/v1/datasets/imports?${qs}`), {
        method: "POST",
        body: file,
        headers,
        credentials: "include",
        signal: controller.signal,
        cache: "no-store",
      });
      const body = await res.json().catch(() => null);
      if (!res.ok)
        throw new ApiError(
          typeof body?.detail === "string"
            ? body.detail
            : "Import failed (" + res.status + ")",
          res.status,
        );
      const jobId: string | undefined = body?.job_id;
      if (!jobId) throw new ApiError("Import job could not be started", 0);
      const statusUrl = scoped(`/api/v1/datasets/imports/jobs/${encodeURIComponent(jobId)}`);
      while (!controller.signal.aborted) {
        const response = await fetch(statusUrl, {
          credentials: "include",
          signal: controller.signal,
          cache: "no-store",
        });
        if (!response.ok)
          throw new ApiError("Could not retrieve import status", response.status);
        const job = await response.json();
        if (job.status === "COMPLETED") return job.result as ImportResult;
        if (job.status === "FAILED")
          throw new ApiError("Workbook import failed. Check the import job history.", 422);
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
      throw new ApiError("Import is still running. Check the dataset status later.", 0);
    } catch (error) {
      if (error instanceof ApiError) throw error;
      throw new ApiError("Upload failed or timed out", 0);
    } finally {
      clearTimeout(timer);
    }
  },
  getOverview: (siteId = site, hours = 24, signal?: AbortSignal) =>
    dashboardRead<import("@/types/plant").OverviewMetrics>(
      `/api/v1/metrics/overview?site_id=${siteId}&hours=${hours}`,
      signal,
    ),
  getUnresolvedAlarms: (siteId = site, offset = 0, limit = 8, signal?: AbortSignal) =>
    dashboardRead<UnresolvedAlarmPage>(
      "/api/v1/alarms/unresolved?" +
        new URLSearchParams({
          site_id: siteId,
          offset: String(offset),
          limit: String(limit),
        }),
      signal,
    ),
  getEvents: (params: Record<string, string | number | undefined> = {}, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return dashboardRead<import("@/types/plant").EventPage>(
      `/api/v1/events?${qs.toString()}`,
      signal,
    );
  },
  simulateEvent: (siteId = site, tagName?: string, count = 1) => {
    const qs = new URLSearchParams({ site_id: siteId, count: String(count) });
    if (tagName) qs.set("tag_name", tagName);
    return request<{ status: string; count: number }>(
      `/api/v1/events/simulate?${qs.toString()}`,
      { method: "POST" },
    );
  },
  acknowledgeAlarm: (alarmId: string) => {
    pendingReads.clear();
    return request<{
      status: string;
      acknowledged_at: string;
      acknowledged_by: string;
    }>(`/api/v1/alarms/${alarmId}/acknowledge`, {
      method: "POST",
    }).finally(() => pendingReads.clear());
  },
  getFloods: (siteId = site, hours = 24) =>
    request<import("@/types/plant").FloodsResponse>(
      `/api/v1/metrics/floods?site_id=${siteId}&hours=${hours}`,
    ),
  getBadActors: (siteId = site, hours = 24, signal?: AbortSignal) =>
    dashboardRead<import("@/types/plant").BadActorsResponse>(
      `/api/v1/metrics/bad-actors?site_id=${siteId}&hours=${hours}`,
      signal,
    ),
  getChatteringTags: (siteId = site, hours = 24) =>
    request<import("@/types/plant").ChatteringResponse>(
      `/api/v1/metrics/chattering?site_id=${siteId}&hours=${hours}`,
    ),
  predictChattering: (
    tag_name: string,
    asset_id: string,
    console_id?: string,
  ) =>
    request<import("@/types/plant").ChatteringPrediction>(
      "/api/v1/predictions/chattering",
      {
        method: "POST",
        body: JSON.stringify({ site_id: site, tag_name, asset_id, console_id }),
      },
    ),
  predictNextAlarm: (current_alarm_type: string, asset_id?: string) => {
    const qs = new URLSearchParams({ current_alarm_type });
    if (asset_id) qs.set("asset_id", asset_id);
    return request<import("@/types/plant").NextAlarmPrediction>(
      `/api/v1/predictions/next-alarm?${qs.toString()}`,
    );
  },
  getModelRegistry: () =>
    request<{ updated_at: string; models: Array<Record<string, unknown>> }>(
      "/api/v1/models/registry",
    ),
  getModelDrift: (siteId = site) =>
    request<Record<string, unknown>>(`/api/v1/models/drift?site_id=${siteId}`),
  getPlantGraph: (siteId = site) =>
    request<{
      nodes: Array<Record<string, unknown>>;
      edges: Array<Record<string, unknown>>;
    }>(`/api/v1/assets/graph?site_id=${siteId}`),
  getIncidents: (siteId = site) =>
    request<{ items: import("@/types/plant").IncidentRecord[] }>(
      `/api/v1/incidents?site_id=${siteId}`,
    ),
  createIncident: (payload: {
    title: string;
    summary: string;
    severity: string;
    asset_id?: string;
    event_ids?: string[];
  }) =>
    request<{ incident_id: string }>("/api/v1/incidents", {
      method: "POST",
      body: JSON.stringify({ site_id: site, ...payload }),
    }),
  runWhatIf: (payload: {
    suppress_chattering_window_minutes: number;
    min_on_delay_seconds: number;
    exclude_tags: string[];
    group_seconds: number;
    baseline_seconds?: number;
    proposed_seconds?: number;
    end?: string;
    hours: number;
  }) =>
    request<Record<string, unknown>>("/api/v1/simulations/what-if", {
      method: "POST",
      body: JSON.stringify({ site_id: site, ...payload }),
    }),
  askCopilot: (question: string) =>
    request<import("@/types/plant").InvestigationRecord>(
      "/api/v1/investigations",
      { method: "POST", body: JSON.stringify({ site_id: site, question }) },
    ),
  getInvestigations: () =>
    request<{ items: import("@/types/plant").InvestigationRecord[] }>(
      "/api/v1/investigations",
    ),
  getShiftReport: (shiftName = "Day Shift (06:00-14:00)", hours = 8) =>
    request<Record<string, unknown>>(
      `/api/v1/reports/shift?shift_name=${encodeURIComponent(shiftName)}&hours=${hours}`,
    ),
  getRationalization: () =>
    request<{ items: Array<Record<string, unknown>> }>(
      "/api/v1/rationalization",
    ),
  proposeRationalization: (payload: {
    tag_name: string;
    current_priority: string;
    proposed_priority: string;
    justification: string;
    impact_analysis?: string;
  }) =>
    request<{ request_id: string }>("/api/v1/rationalization", {
      method: "POST",
      body: JSON.stringify({ site_id: site, ...payload }),
    }),
  reviewRationalization: (
    requestId: string,
    status: string,
    review_note?: string,
  ) =>
    request<{ request_id: string; status: string }>(
      `/api/v1/rationalization/${requestId}`,
      { method: "PATCH", body: JSON.stringify({ status, review_note }) },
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

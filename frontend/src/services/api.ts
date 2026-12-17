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
export let site = "";
export let profile: Profile;
export let hours = 24;
export let role = "";
export let username = "";
export let environment = "";
export function activate(user: Profile, range = hours) {
  profile = user;
  site = user.site_id;
  role = user.role;
  username = user.username;
  hours = range;
  environment = user.sites.find((s) => s.site_id === site)?.environment || "";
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
  const active = site;
  const controller = new AbortController();
  const cancel = () => controller.abort();
  if (init.signal?.aborted) cancel();
  else init.signal?.addEventListener("abort", cancel, { once: true });
  const timer = setTimeout(cancel, 15000);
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
      active === site &&
      !path.includes("/auth/login") &&
      !path.includes("/auth/csrf")
    )
      window.dispatchEvent(new CustomEvent("api-failure", { detail: err }));
    throw err;
  } finally {
    clearTimeout(timer);
    init.signal?.removeEventListener("abort", cancel);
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

export const api = {
  getOverview: (siteId = site, hours = 24, signal?: AbortSignal) =>
    request<import("@/types/plant").OverviewMetrics>(
      `/api/v1/metrics/overview?site_id=${encodeURIComponent(siteId)}&hours=${hours}`,
      { signal },
    ),
  getEvents: (params: Record<string, string | number | undefined> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return request<import("@/types/plant").EventPage>(
      `/api/v1/events?${qs.toString()}`,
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
  acknowledgeAlarm: (alarmId: string) =>
    request<{
      status: string;
      acknowledged_at: string;
      acknowledged_by: string;
    }>(`/api/v1/alarms/${alarmId}/acknowledge`, {
      method: "POST",
    }),
  getFloods: (siteId = site, hours = 24) =>
    request<import("@/types/plant").FloodsResponse>(
      `/api/v1/metrics/floods?site_id=${siteId}&hours=${hours}`,
    ),
  getBadActors: (siteId = site, hours = 24, signal?: AbortSignal) =>
    request<import("@/types/plant").BadActorsResponse>(
      `/api/v1/metrics/bad-actors?site_id=${encodeURIComponent(siteId)}&hours=${hours}`,
      { signal },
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

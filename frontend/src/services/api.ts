const API_BASE = "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = typeof window !== "undefined" ? localStorage.getItem("drishya_token") : null;
  const role = typeof window !== "undefined" ? localStorage.getItem("drishya_role") || "engineer" : "engineer";
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-Drishya-Role": role,
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers, cache: "no-store" });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getOverview: (siteId = "sagd-demo-01", hours = 24) =>
    request<import("@/types/plant").OverviewMetrics>(`/api/v1/metrics/overview?site_id=${siteId}&hours=${hours}`),
  getEvents: (params: Record<string, string | number | undefined> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return request<{ total: number; items: import("@/types/plant").AlarmEvent[] }>(`/api/v1/events?${qs.toString()}`);
  },
  simulateEvent: (siteId = "sagd-demo-01", tagName?: string, count = 1) => {
    const qs = new URLSearchParams({ site_id: siteId, count: String(count) });
    if (tagName) qs.set("tag_name", tagName);
    return request<{ status: string; count: number }>(`/api/v1/events/simulate?${qs.toString()}`, { method: "POST" });
  },
  acknowledgeAlarm: (alarmId: string) =>
    request<{ status: string }>(`/api/v1/alarms/${alarmId}/acknowledge`, { method: "POST" }),
  getFloods: (siteId = "sagd-demo-01", hours = 24) =>
    request<{ isa18_threshold_per_10m: number; flood_windows: import("@/types/plant").FloodWindow[]; total_floods: number }>(
      `/api/v1/metrics/floods?site_id=${siteId}&hours=${hours}`
    ),
  getBadActors: (siteId = "sagd-demo-01", hours = 24) =>
    request<{ bad_actors: import("@/types/plant").BadActor[] }>(`/api/v1/metrics/bad-actors?site_id=${siteId}&hours=${hours}`),
  getChatteringTags: (siteId = "sagd-demo-01", hours = 24) =>
    request<{ chattering_tags: Array<Record<string, unknown>>; count: number }>(`/api/v1/metrics/chattering?site_id=${siteId}&hours=${hours}`),
  predictChattering: (tag_name: string, asset_id: string, console_id?: string) =>
    request<import("@/types/plant").ChatteringPrediction>("/api/v1/predictions/chattering", {
      method: "POST",
      body: JSON.stringify({ site_id: "sagd-demo-01", tag_name, asset_id, console_id }),
    }),
  predictNextAlarm: (current_alarm_type: string, asset_id?: string) => {
    const qs = new URLSearchParams({ current_alarm_type });
    if (asset_id) qs.set("asset_id", asset_id);
    return request<import("@/types/plant").NextAlarmPrediction>(`/api/v1/predictions/next-alarm?${qs.toString()}`);
  },
  getModelRegistry: () => request<{ updated_at: string; models: Array<Record<string, unknown>> }>("/api/v1/models/registry"),
  getModelDrift: (siteId = "sagd-demo-01") => request<Record<string, unknown>>(`/api/v1/models/drift?site_id=${siteId}`),
  getPlantGraph: (siteId = "sagd-demo-01") =>
    request<{ nodes: Array<Record<string, unknown>>; edges: Array<Record<string, unknown>> }>(`/api/v1/assets/graph?site_id=${siteId}`),
  getIncidents: (siteId = "sagd-demo-01") =>
    request<{ items: import("@/types/plant").IncidentRecord[] }>(`/api/v1/incidents?site_id=${siteId}`),
  createIncident: (payload: { title: string; summary: string; severity: string; asset_id?: string }) =>
    request<{ incident_id: string }>("/api/v1/incidents", { method: "POST", body: JSON.stringify({ site_id: "sagd-demo-01", ...payload }) }),
  runWhatIf: (payload: { suppress_chattering_window_minutes: number; min_on_delay_seconds: number; exclude_tags: string[]; hours: number }) =>
    request<Record<string, unknown>>("/api/v1/simulations/what-if", { method: "POST", body: JSON.stringify({ site_id: "sagd-demo-01", ...payload }) }),
  askCopilot: (question: string) =>
    request<import("@/types/plant").InvestigationRecord>("/api/v1/investigations", { method: "POST", body: JSON.stringify({ site_id: "sagd-demo-01", question }) }),
  getInvestigations: () => request<{ items: import("@/types/plant").InvestigationRecord[] }>("/api/v1/investigations?site_id=sagd-demo-01"),
  getShiftReport: (shiftName = "Day Shift (06:00-14:00)", hours = 8) =>
    request<Record<string, unknown>>(`/api/v1/reports/shift?site_id=sagd-demo-01&shift_name=${encodeURIComponent(shiftName)}&hours=${hours}`),
  getRationalization: () => request<{ items: Array<Record<string, unknown>> }>("/api/v1/rationalization?site_id=sagd-demo-01"),
  proposeRationalization: (payload: { tag_name: string; current_priority: string; proposed_priority: string; justification: string; impact_analysis?: string }) =>
    request<{ request_id: string }>("/api/v1/rationalization", { method: "POST", body: JSON.stringify({ site_id: "sagd-demo-01", ...payload }) }),
  reviewRationalization: (requestId: string, status: string, review_note?: string) =>
    request<{ request_id: string; status: string }>(`/api/v1/rationalization/${requestId}`, { method: "PATCH", body: JSON.stringify({ status, review_note }) }),
  submitFeedback: (payload: { target_type: string; target_id: string; feedback_category: string; notes?: string }) =>
    request<{ feedback_id: string }>("/api/v1/feedback", { method: "POST", body: JSON.stringify({ site_id: "sagd-demo-01", ...payload }) }),
  getAdaptersStatus: () => request<{ adapters: Array<Record<string, unknown>> }>("/api/v1/events/adapters/status"),
  getAuditLogs: () => request<{ items: Array<Record<string, unknown>> }>("/api/v1/audit-logs?limit=25"),
  login: (username: string, password: string) =>
    request<{ access_token: string; user: { username: string; full_name: string; role: string } }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
};

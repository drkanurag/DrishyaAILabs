import type {
  AlarmEvent,
  BadActor,
  ChatteringPrediction,
  FloodWindow,
  IncidentRecord,
  InvestigationRecord,
  NextAlarmPrediction,
  NotificationRecord,
  OverviewMetrics,
  SiteRecord,
  UserProfile,
} from "@/types/plant";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function getCsrfToken(): string | undefined {
  if (typeof document === "undefined") {
    return undefined;
  }
  const match = document.cookie.match(/(?:^|; )drishya_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : undefined;
}

export async function apiRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const method = (options.method ?? "GET").toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
    cache: "no-store",
  });

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(body?.detail ?? `Request failed: ${response.status}`, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

export const api = {
  // Auth & Users
  login: (username: string, password: string) =>
    apiRequest<{ access_token: string; csrf_token: string; user: UserProfile }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  logout: () => apiRequest<{ status: string }>("/api/v1/auth/logout", { method: "POST" }),
  me: () => apiRequest<UserProfile>("/api/v1/auth/me"),
  changePassword: (current_password: string, new_password: string) =>
    apiRequest<{ status: string }>("/api/v1/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),
  listUsers: () => apiRequest<{ items: Array<UserProfile & { is_active: boolean }> }>("/api/v1/auth/users"),
  createUser: (payload: {
    username: string;
    full_name: string;
    role_name: string;
    password: string;
    site_ids: string[];
  }) => apiRequest<UserProfile>("/api/v1/auth/users", { method: "POST", body: JSON.stringify(payload) }),
  updateUser: (userId: string, payload: Record<string, unknown>) =>
    apiRequest<UserProfile>(`/api/v1/auth/users/${userId}`, { method: "PATCH", body: JSON.stringify(payload) }),

  // Sites
  getSites: () => apiRequest<{ items: SiteRecord[] }>("/api/v1/sites"),
  updateSiteConfig: (siteId: string, payload: Record<string, unknown>) =>
    apiRequest<SiteRecord>(`/api/v1/sites/${siteId}`, { method: "PATCH", body: JSON.stringify(payload) }),

  // Overview & Metrics
  getOverview: (siteId = "sagd-demo-01", hours = 24) =>
    apiRequest<OverviewMetrics>(`/api/v1/metrics/overview?site_id=${encodeURIComponent(siteId)}&hours=${hours}`),
  getEvents: (params: Record<string, string | number | undefined> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return apiRequest<{ total: number; items: AlarmEvent[] }>(`/api/v1/events?${qs.toString()}`);
  },
  simulateEvent: (siteId = "sagd-demo-01", tagName?: string, count = 1) => {
    const qs = new URLSearchParams({ site_id: siteId, count: String(count) });
    if (tagName) qs.set("tag_name", tagName);
    return apiRequest<{ status: string; count: number }>(`/api/v1/events/simulate?${qs.toString()}`, { method: "POST" });
  },
  acknowledgeAlarm: (alarmId: string) =>
    apiRequest<{ status: string }>(`/api/v1/alarms/${alarmId}/acknowledge`, { method: "POST" }),
  getFloods: (siteId = "sagd-demo-01", hours = 24) =>
    apiRequest<{ isa18_threshold_per_10m: number; exit_threshold_per_10m: number; flood_windows: FloodWindow[]; total_floods: number }>(
      `/api/v1/metrics/floods?site_id=${encodeURIComponent(siteId)}&hours=${hours}`
    ),
  getBadActors: (siteId = "sagd-demo-01", hours = 24) =>
    apiRequest<{ bad_actors: BadActor[] }>(`/api/v1/metrics/bad-actors?site_id=${encodeURIComponent(siteId)}&hours=${hours}`),
  getChatteringTags: (siteId = "sagd-demo-01", hours = 24) =>
    apiRequest<{ chattering_tags: Array<Record<string, unknown>>; count: number }>(
      `/api/v1/metrics/chattering?site_id=${encodeURIComponent(siteId)}&hours=${hours}`
    ),

  // Predictions & Models
  predictChattering: (siteId: string, tag_name: string, asset_id: string, console_id?: string) =>
    apiRequest<ChatteringPrediction>("/api/v1/predictions/chattering", {
      method: "POST",
      body: JSON.stringify({ site_id: siteId, tag_name, asset_id, console_id }),
    }),
  predictNextAlarm: (current_alarm_type: string, asset_id?: string) => {
    const qs = new URLSearchParams({ current_alarm_type });
    if (asset_id) qs.set("asset_id", asset_id);
    return apiRequest<NextAlarmPrediction>(`/api/v1/predictions/next-alarm?${qs.toString()}`);
  },
  getAnomalies: (siteId = "sagd-demo-01", hours = 24) =>
    apiRequest<{ anomalies: Array<Record<string, unknown>>; disclaimer: string }>(
      `/api/v1/predictions/anomalies?site_id=${encodeURIComponent(siteId)}&hours=${hours}`
    ),
  getModelRegistry: () => apiRequest<{ updated_at: string; models: Array<Record<string, unknown>> }>("/api/v1/models/registry"),
  getModelDrift: (siteId = "sagd-demo-01") =>
    apiRequest<Record<string, unknown>>(`/api/v1/models/drift?site_id=${encodeURIComponent(siteId)}`),

  // Assets & Digital Twin
  getAssets: (siteId = "sagd-demo-01") =>
    apiRequest<{ items: Array<Record<string, unknown>> }>(`/api/v1/assets?site_id=${encodeURIComponent(siteId)}`),
  getPlantGraph: (siteId = "sagd-demo-01") =>
    apiRequest<{ nodes: Array<Record<string, unknown>>; edges: Array<Record<string, unknown>> }>(
      `/api/v1/assets/graph?site_id=${encodeURIComponent(siteId)}`
    ),
  getAssetIntelligence: (assetId: string) =>
    apiRequest<Record<string, unknown>>(`/api/v1/assets/${encodeURIComponent(assetId)}/intelligence`),

  // Incidents & What-If
  getIncidents: (siteId = "sagd-demo-01") =>
    apiRequest<{ total: number; items: IncidentRecord[] }>(`/api/v1/incidents?site_id=${encodeURIComponent(siteId)}`),
  createIncident: (siteId: string, payload: { title: string; summary: string; severity: string; asset_id?: string }) =>
    apiRequest<{ incident_id: string }>("/api/v1/incidents", { method: "POST", body: JSON.stringify({ site_id: siteId, ...payload }) }),
  updateIncident: (incidentId: string, payload: Record<string, unknown>) =>
    apiRequest<Record<string, unknown>>(`/api/v1/incidents/${incidentId}`, { method: "PATCH", body: JSON.stringify(payload) }),
  runWhatIf: (siteId: string, payload: { suppress_chattering_window_minutes: number; min_on_delay_seconds: number; exclude_tags: string[]; group_by_asset?: boolean; response_strategy?: string; hours: number }) =>
    apiRequest<Record<string, unknown>>("/api/v1/simulations/what-if", {
      method: "POST",
      body: JSON.stringify({ site_id: siteId, ...payload }),
    }),

  // Copilot & Investigations
  askCopilot: (siteId: string, question: string, incidentId?: string) =>
    apiRequest<InvestigationRecord>("/api/v1/investigations", {
      method: "POST",
      body: JSON.stringify({ site_id: siteId, question, incident_id: incidentId }),
    }),
  getInvestigations: (siteId = "sagd-demo-01") =>
    apiRequest<{ total: number; items: InvestigationRecord[] }>(`/api/v1/investigations?site_id=${encodeURIComponent(siteId)}`),

  // Shift Reports & Handover
  getShiftReport: (siteId = "sagd-demo-01", shiftName = "Day Shift (06:00-14:00)", hours = 8) =>
    apiRequest<Record<string, unknown>>(
      `/api/v1/reports/shift?site_id=${encodeURIComponent(siteId)}&shift_name=${encodeURIComponent(shiftName)}&hours=${hours}`
    ),
  approveShiftHandover: (siteId: string, shift_name: string, hours = 8, approval_note?: string) =>
    apiRequest<Record<string, unknown>>(`/api/v1/reports/shift/approve?site_id=${encodeURIComponent(siteId)}`, {
      method: "POST",
      body: JSON.stringify({ shift_name, hours, approval_note }),
    }),
  getShiftHistory: (siteId = "sagd-demo-01") =>
    apiRequest<{ total: number; items: Array<Record<string, unknown>> }>(`/api/v1/reports/shift/history?site_id=${encodeURIComponent(siteId)}`),

  // Rationalization
  getRationalization: (siteId = "sagd-demo-01") =>
    apiRequest<{ items: Array<Record<string, unknown>> }>(`/api/v1/rationalization?site_id=${encodeURIComponent(siteId)}`),
  proposeRationalization: (siteId: string, payload: { tag_name: string; current_priority: string; proposed_priority: string; justification: string; impact_analysis?: string }) =>
    apiRequest<{ request_id: string }>("/api/v1/rationalization", {
      method: "POST",
      body: JSON.stringify({ site_id: siteId, ...payload }),
    }),
  reviewRationalization: (requestId: string, status: string, review_note?: string) =>
    apiRequest<{ request_id: string; status: string }>(`/api/v1/rationalization/${requestId}`, {
      method: "PATCH",
      body: JSON.stringify({ status, review_note }),
    }),

  // Feedback, Notifications, Health, Audit
  submitFeedback: (siteId: string, payload: { target_type: string; target_id: string; feedback_category: string; notes?: string }) =>
    apiRequest<{ feedback_id: string }>("/api/v1/feedback", { method: "POST", body: JSON.stringify({ site_id: siteId, ...payload }) }),
  getNotifications: (siteId = "sagd-demo-01") =>
    apiRequest<{ total: number; unread_count: number; items: NotificationRecord[] }>(`/api/v1/notifications?site_id=${encodeURIComponent(siteId)}`),
  markNotificationRead: (id: string) =>
    apiRequest<{ notification_id: string; is_read: boolean }>(`/api/v1/notifications/${id}/read`, { method: "POST" }),
  markAllNotificationsRead: (siteId = "sagd-demo-01") =>
    apiRequest<{ status: string }>(`/api/v1/notifications/read-all?site_id=${encodeURIComponent(siteId)}`, { method: "POST" }),
  getAdaptersStatus: () => apiRequest<{ adapters: Array<Record<string, unknown>> }>("/api/v1/events/adapters/status"),
  getAuditLogs: () => apiRequest<{ total: number; items: Array<Record<string, unknown>> }>("/api/v1/audit-logs?limit=25"),
  getHealthReady: () => apiRequest<Record<string, unknown>>("/health/ready"),
  getSystemMetrics: () => apiRequest<Record<string, unknown>>("/metrics"),
};

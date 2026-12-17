import type {
  AlertItem,
  AssetDetail,
  AssetSummary,
  CsvUploadSummary,
  DashboardSummary,
  User,
  WorkOrder,
} from "../types";

const API_BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export function getToken(): string | null {
  return localStorage.getItem("nectar_token");
}

export function setToken(token: string | null): void {
  if (token) {
    localStorage.setItem("nectar_token", token);
  } else {
    localStorage.removeItem("nectar_token");
  }
}

export function getWebSocketUrl(): string {
  if (API_BASE) {
    return `${API_BASE.replace(/^http/, "ws")}/ws/live`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws/live`;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      if (typeof data.detail === "string") {
        detail = data.detail;
      } else if (Array.isArray(data.detail)) {
        detail = data.detail.map((e: { msg?: string }) => e.msg ?? JSON.stringify(e)).join("; ");
      }
    } catch {
      // keep fallback message
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; user: User }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  signup: (email: string, password: string, full_name: string) =>
    request<{ access_token: string; user: User }>("/api/auth/signup", {
      method: "POST",
      body: JSON.stringify({ email, password, full_name }),
    }),
  me: () => request<User>("/api/auth/me"),
  listUsers: () => request<User[]>("/api/auth/users"),
  createUser: (payload: { email: string; password: string; full_name: string; role: string }) =>
    request<User>("/api/auth/users", { method: "POST", body: JSON.stringify(payload) }),
  listTechnicians: () => request<User[]>("/api/auth/technicians"),

  dashboardSummary: () => request<DashboardSummary>("/api/dashboard/summary"),
  listAssets: (assetType?: string, healthBand?: string) => {
    const params = new URLSearchParams();
    if (assetType) params.set("asset_type", assetType);
    if (healthBand) params.set("health_band", healthBand);
    const qs = params.toString();
    return request<AssetSummary[]>(`/api/assets${qs ? `?${qs}` : ""}`);
  },
  getAssetDetail: (assetId: string, limit = 72) =>
    request<AssetDetail>(`/api/assets/${encodeURIComponent(assetId)}?limit=${limit}`),
  createAsset: (payload: {
    id: string;
    name: string;
    asset_type: string;
    location: string;
    make: string;
    model: string;
    capacity: string;
    install_date?: string | null;
  }) => request<AssetSummary>("/api/assets", { method: "POST", body: JSON.stringify(payload) }),

  ingestReading: (asset_id: string, metrics: Record<string, number | null>) =>
    request<{
      reading_id: number;
      data_issue: string;
      validation_notes: string[];
      scored: boolean;
      alert_action: string;
      prediction?: { health_score: number; health_band: string; predicted_fault: string };
    }>("/api/readings", {
      method: "POST",
      body: JSON.stringify({ asset_id, metrics }),
    }),
  uploadCsv: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<CsvUploadSummary>("/api/readings/upload", {
      method: "POST",
      body: form,
    });
  },

  listAlerts: (statusFilter?: string) =>
    request<AlertItem[]>(`/api/alerts${statusFilter ? `?status_filter=${statusFilter}` : ""}`),
  acknowledgeAlert: (id: number) =>
    request<AlertItem>(`/api/alerts/${id}/acknowledge`, { method: "PATCH" }),
  resolveAlert: (id: number) =>
    request<AlertItem>(`/api/alerts/${id}/resolve`, { method: "PATCH" }),

  listWorkOrders: (assignedToMe = false) =>
    request<WorkOrder[]>(`/api/work-orders${assignedToMe ? "?assigned_to_me=true" : ""}`),
  createWorkOrder: (payload: {
    asset_id: string;
    title: string;
    description: string;
    priority: string;
    assigned_to_id?: number | null;
  }) => request<WorkOrder>("/api/work-orders", { method: "POST", body: JSON.stringify(payload) }),
  assignWorkOrder: (id: number, assigned_to_id: number) =>
    request<WorkOrder>(`/api/work-orders/${id}/assign`, {
      method: "PATCH",
      body: JSON.stringify({ assigned_to_id }),
    }),
  updateWorkOrderStatus: (
    id: number,
    payload: { status: "open" | "in_progress" | "closed"; work_done?: string; resolution_notes?: string }
  ) =>
    request<WorkOrder>(`/api/work-orders/${id}/status`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  acknowledgeWorkOrderCompletion: (id: number) =>
    request<WorkOrder>(`/api/work-orders/${id}/acknowledge-completion`, {
      method: "PATCH",
    }),

  simTick: (focusAsset?: string, injectIssues = true) => {
    const params = new URLSearchParams({ inject_issues: String(injectIssues) });
    if (focusAsset) params.set("focus_asset", focusAsset);
    return request<{
      step: number;
      focus_asset: string | null;
      events: Array<{
        asset_id: string;
        data_issue: string;
        scored: boolean;
        health_score: number | null;
        health_band: string | null;
        alert_action: string;
        notify_critical?: boolean;
      }>;
    }>(`/api/simulator/tick?${params.toString()}`, {
      method: "POST",
    });
  },

  retrainModels: () => request<{ status: string; closed_predictive_work_orders_logged: number }>("/api/ml/retrain", {
    method: "POST",
  }),
};

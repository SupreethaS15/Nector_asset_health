export type Role = "admin" | "maintenance_manager" | "technician";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  created_at: string;
}

export interface ExplanationDriver {
  sensor: string;
  label: string;
  value: number;
  baseline_mean: number;
  z_score: number;
  shap_impact: number;
  direction: "above" | "below";
  summary: string;
}

export interface Prediction {
  id: number;
  asset_id: string;
  timestamp: string;
  health_score: number;
  health_band: "Good" | "Watch" | "Critical";
  failure_probability: number;
  rul_hours: number;
  predicted_fault: string;
  fault_confidence: number;
  explanation: ExplanationDriver[];
  recommendation: string;
  recommendation_source: "groq" | "fallback";
}

export interface AssetSummary {
  id: string;
  name: string;
  asset_type: string;
  location: string;
  make: string;
  model: string;
  install_date: string | null;
  capacity: string;
  status: string;
  last_seen_at: string | null;
  telemetry_status: "live" | "delayed" | "no_data";
  health_score: number | null;
  health_band: "Good" | "Watch" | "Critical" | "No Data";
  failure_probability: number | null;
  rul_hours: number | null;
  predicted_fault: string | null;
  open_alerts_count: number;
  open_work_orders_count: number;
}

export interface TrendPoint {
  reading_id: number;
  timestamp: string;
  data_issue: "none" | "missing" | "invalid";
  validation_notes: string[];
  metrics: Record<string, number | null>;
  health_score: number | null;
  health_band: string | null;
  failure_probability: number | null;
  rul_hours: number | null;
  predicted_fault: string | null;
}

export interface MaintenanceHistoryItem {
  id: number;
  asset_id: string;
  work_order_id: number | null;
  date: string;
  maintenance_type: string;
  issue: string;
  action: string;
  performed_by: string | null;
}

export interface AlertItem {
  id: number;
  asset_id: string;
  issue_key: string;
  severity: "watch" | "critical";
  status: "open" | "acknowledged" | "resolved";
  occurrence_count: number;
  first_seen_at: string;
  last_seen_at: string;
  latest_health_score: number;
  message: string;
}

export interface WorkOrder {
  id: number;
  asset_id: string;
  alert_id: number | null;
  assigned_to_id: number | null;
  assigned_to_name: string | null;
  created_by_id: number | null;
  title: string;
  description: string;
  priority: "low" | "medium" | "high" | "critical";
  status: "open" | "in_progress" | "closed";
  work_done: string | null;
  resolution_notes: string | null;
  manager_acknowledged: boolean;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
}

export interface AssetDetail {
  asset: AssetSummary;
  latest_prediction: Prediction | null;
  trend: TrendPoint[];
  maintenance_history: MaintenanceHistoryItem[];
  alerts: AlertItem[];
}

export interface UpcomingFailure {
  asset_id: string;
  name: string;
  asset_type: string;
  location: string;
  health_score: number;
  health_band: string;
  failure_probability: number;
  rul_hours: number;
  predicted_fault: string;
  recommendation: string;
  recommendation_source: string;
}

export interface DashboardSummary {
  total_assets: number;
  health_bands: Record<string, number>;
  delayed_assets: number;
  open_alerts_count: number;
  open_work_orders_count: number;
  upcoming_failures: UpcomingFailure[];
  llm_mode: "groq" | "fallback";
  model_metrics: {
    trained_at: string;
    split_strategy: string;
    asset_types: Record<
      string,
      {
        holdout_asset: string;
        failure_within_7d: { selected: string; metrics: { accuracy: number; f1: number; roc_auc: number } };
        fault_type: { selected: string; metrics: { accuracy: number; macro_f1: number } };
        health_score: { selected: string; metrics: { mae: number; r2: number } };
        rul_hours: { selected: string; metrics: { mae: number; r2: number } };
      }
    >;
  } | null;
}

export interface LiveWsEvent {
  event: string;
  asset_id: string;
  timestamp: string;
  health_score: number;
  health_band: string;
  failure_probability: number;
  rul_hours: number;
  predicted_fault: string;
  data_issue: string;
  alert_action: string;
  alert_id: number | null;
  work_order_id: number | null;
  notify_critical?: boolean;
  performed_by?: string;
  work_done?: string;
}

export interface CsvUploadSummary {
  total_rows: number;
  processed: number;
  clean: number;
  missing_imputed: number;
  invalid_quarantined: number;
  skipped_unknown_asset: number;
  alerts_created: number;
  alerts_grouped: number;
  work_orders_created: number;
  sample_errors: string[];
}

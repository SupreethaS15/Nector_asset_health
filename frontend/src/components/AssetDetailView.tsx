import React, { useEffect, useMemo, useState } from "react";
import { ArrowLeft, History, ShieldAlert, Wrench } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { AssetDetail } from "../types";
import { HealthBandBadge, TelemetryBadge } from "./Badges";

interface AssetDetailViewProps {
  detail: AssetDetail | null;
  loading: boolean;
  error: string | null;
  onBack: () => void;
}

export function AssetDetailView({ detail, loading, error, onBack }: AssetDetailViewProps) {
  const [selectedSensor, setSelectedSensor] = useState<string>("");

  const sensorKeys = useMemo(() => {
    if (!detail) return [];
    const firstValid = detail.trend.find((t) => Object.keys(t.metrics).length > 0);
    return firstValid ? Object.keys(firstValid.metrics) : [];
  }, [detail]);

  useEffect(() => {
    if (sensorKeys.length > 0 && !sensorKeys.includes(selectedSensor)) {
      const preferred =
        sensorKeys.find((k) => k.includes("vibration")) ??
        sensorKeys.find((k) => k.includes("power")) ??
        sensorKeys[0];
      setSelectedSensor(preferred);
    }
  }, [sensorKeys, selectedSensor]);

  if (loading) {
    return <div className="p-10 text-center text-sm text-slate-500">Loading asset details...</div>;
  }
  if (error || !detail) {
    return (
      <div className="space-y-4">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-blue-600 hover:text-blue-700"
        >
          <ArrowLeft className="w-4 h-4" /> Back to Overview
        </button>
        <div className="rounded-xl bg-red-50 border border-red-200 p-4 text-sm text-red-700">
          {error ?? "Asset not found"}
        </div>
      </div>
    );
  }

  const { asset, latest_prediction: pred, trend, maintenance_history: history } = detail;

  const chartData = trend
    .filter((pt) => pt.data_issue !== "invalid")
    .map((pt) => ({
      time: new Date(pt.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
      health_score: pt.health_score,
      sensor_value: selectedSensor ? pt.metrics[selectedSensor] ?? null : null,
    }));

  const dataIssues = trend.filter((t) => t.data_issue !== "none").slice(-10).reverse();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            className="p-2 rounded-lg bg-white border border-slate-200 hover:bg-slate-50 text-slate-600 shadow-sm"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-xl font-semibold text-slate-900">
                {asset.id} — {asset.name}
              </h1>
              <HealthBandBadge band={asset.health_band} />
              <TelemetryBadge status={asset.telemetry_status} />
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              {asset.asset_type.toUpperCase()} • {asset.make} {asset.model} ({asset.capacity}) • {asset.location}
              {asset.install_date ? ` • Installed ${asset.install_date}` : ""}
            </p>
          </div>
        </div>
      </div>

      {/* Prediction, Key Drivers & Recommended Action */}
      {pred ? (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Health &amp; Risk Summary</h2>
              <span className="text-[11px] text-slate-400">
                {new Date(pred.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
                <div className="text-[11px] text-slate-500">Health Score</div>
                <div className="text-2xl font-semibold text-slate-900 tabular-nums">
                  {pred.health_score.toFixed(0)}
                  <span className="text-xs text-slate-400"> / 100</span>
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
                <div className="text-[11px] text-slate-500">7-Day Failure Risk</div>
                <div className="text-2xl font-semibold text-slate-900 tabular-nums">
                  {(pred.failure_probability * 100).toFixed(0)}%
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
                <div className="text-[11px] text-slate-500">Estimated RUL</div>
                <div className="text-lg font-semibold text-slate-900 tabular-nums">{pred.rul_hours} hrs</div>
              </div>
              <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
                <div className="text-[11px] text-slate-500">Condition</div>
                <div className="text-sm font-semibold text-slate-900 mt-1 capitalize truncate">
                  {pred.predicted_fault.replace(/_/g, " ")}
                </div>
              </div>
            </div>
          </div>

          <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm p-5 space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">Primary Sensor Drivers</h2>
            <div className="space-y-2.5">
              {pred.explanation.map((drv) => (
                <div key={drv.sensor} className="rounded-lg bg-slate-50 border border-slate-100 p-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-slate-800">{drv.label}</span>
                    <span className="font-medium text-amber-700 tabular-nums">
                      {drv.z_score >= 0 ? "+" : ""}
                      {drv.z_score}σ
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-500 mt-1">{drv.summary}</div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm p-5 flex flex-col justify-between space-y-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2 mb-2">
                <Wrench className="w-4 h-4 text-blue-600" /> Recommended Action
              </h2>
              <p className="text-sm text-slate-700 leading-relaxed">{pred.recommendation}</p>
            </div>
            <div className="text-xs text-slate-400 pt-3 border-t border-slate-100">
              {asset.health_band === "Watch" && pred.health_score < 40
                ? "Verifying consecutive critical readings before escalating alert."
                : "Updated automatically as new readings arrive."}
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-xl bg-white border border-slate-200 p-6 text-sm text-slate-500 shadow-sm">
          No sensor readings recorded for this asset yet.
        </div>
      )}

      {/* Charts */}
      {chartData.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm p-5">
            <h2 className="text-sm font-semibold text-slate-900 mb-3">Health Score Trend</h2>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                  <YAxis domain={[0, 100]} stroke="#64748b" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#ffffff",
                      borderColor: "#e2e8f0",
                      borderRadius: "8px",
                      color: "#0f172a",
                      fontSize: "12px",
                    }}
                  />
                  <ReferenceLine y={70} stroke="#d97706" strokeDasharray="4 4" label={{ value: "Watch", fill: "#b45309", fontSize: 10 }} />
                  <ReferenceLine y={40} stroke="#dc2626" strokeDasharray="4 4" label={{ value: "Critical", fill: "#b91c1c", fontSize: 10 }} />
                  <Line type="monotone" dataKey="health_score" stroke="#2563eb" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold text-slate-900">Sensor Telemetry</h2>
              <select
                value={selectedSensor}
                onChange={(e) => setSelectedSensor(e.target.value)}
                className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700"
              >
                {sensorKeys.map((k) => (
                  <option key={k} value={k}>
                    {k}
                  </option>
                ))}
              </select>
            </div>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#ffffff",
                      borderColor: "#e2e8f0",
                      borderRadius: "8px",
                      color: "#0f172a",
                      fontSize: "12px",
                    }}
                  />
                  <Line type="monotone" dataKey="sensor_value" stroke="#0f172a" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {/* History & Data Validation Log */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-100 flex items-center gap-2">
            <History className="w-4 h-4 text-slate-600" />
            <h2 className="text-sm font-semibold text-slate-900">Maintenance History</h2>
          </div>
          {history.length === 0 ? (
            <div className="p-5 text-xs text-slate-500">No maintenance history logged yet.</div>
          ) : (
            <div className="divide-y divide-slate-100 max-h-72 overflow-y-auto">
              {history.map((h) => (
                <div key={h.id} className="p-4 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-900 capitalize">{h.issue.replace(/_/g, " ")}</span>
                    <span className="text-slate-400">{new Date(h.date).toLocaleDateString()}</span>
                  </div>
                  <div className="text-slate-600">{h.action}</div>
                  <div className="text-slate-400">
                    {h.maintenance_type} {h.performed_by ? `• ${h.performed_by}` : ""}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-100 flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-amber-600" />
            <h2 className="text-sm font-semibold text-slate-900">Sensor Quality Exceptions</h2>
          </div>
          {dataIssues.length === 0 ? (
            <div className="p-5 text-xs text-slate-500">
              No missing or out-of-range readings in the recent window.
            </div>
          ) : (
            <div className="divide-y divide-slate-100 max-h-72 overflow-y-auto">
              {dataIssues.map((item) => (
                <div key={item.reading_id} className="p-4 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span
                      className={`px-2 py-0.5 rounded font-medium uppercase ${
                        item.data_issue === "invalid"
                          ? "bg-red-50 text-red-700"
                          : "bg-amber-50 text-amber-800"
                      }`}
                    >
                      {item.data_issue}
                    </span>
                    <span className="text-slate-400">{new Date(item.timestamp).toLocaleString()}</span>
                  </div>
                  <ul className="list-disc list-inside text-slate-600">
                    {item.validation_notes.map((n, i) => (
                      <li key={i}>{n}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

import React, { useMemo, useState } from "react";
import { AlertOctagon, AlertTriangle, ChevronRight, Play, SkipForward, Square } from "lucide-react";
import type { AlertItem, AssetSummary, DashboardSummary, Role } from "../types";
import { HealthBandBadge, TelemetryBadge } from "./Badges";

interface DashboardViewProps {
  summary: DashboardSummary | null;
  assets: AssetSummary[];
  alerts: AlertItem[];
  wsConnected: boolean;
  userRole: Role;
  autoStream: boolean;
  simBusy: boolean;
  focusAsset: string;
  onChangeFocusAsset: (assetId: string) => void;
  onToggleAutoStream: () => void;
  onSingleSimTick: () => void;
  onSelectAsset: (assetId: string) => void;
}

export function DashboardView({
  summary,
  assets,
  alerts,
  wsConnected,
  userRole,
  autoStream,
  simBusy,
  focusAsset,
  onChangeFocusAsset,
  onToggleAutoStream,
  onSingleSimTick,
  onSelectAsset,
}: DashboardViewProps) {
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [bandFilter, setBandFilter] = useState<string>("all");

  const filteredAssets = useMemo(() => {
    return assets.filter((a) => {
      if (typeFilter !== "all" && a.asset_type !== typeFilter) return false;
      if (bandFilter !== "all" && a.health_band !== bandFilter) return false;
      return true;
    });
  }, [assets, typeFilter, bandFilter]);

  const criticalIncidents = useMemo(
    () => alerts.filter((a) => a.severity === "critical"),
    [alerts]
  );

  const canSimulate = userRole === "admin" || userRole === "maintenance_manager";

  if (!summary) {
    return <div className="p-10 text-center text-sm text-slate-500">Loading asset overview...</div>;
  }

  return (
    <div className="space-y-6">
      {/* Page Header & Stream Controls */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-semibold text-slate-900 tracking-tight">Asset Health Overview</h1>
            <span
              className={`inline-flex items-center gap-1.5 text-xs px-2 py-0.5 rounded-full font-medium ${
                wsConnected ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"
              }`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${wsConnected ? "bg-emerald-500" : "bg-slate-400"}`} />
              {wsConnected ? "Connected" : "Offline"}
            </span>
          </div>
          <p className="text-sm text-slate-500 mt-0.5">
            {summary.total_assets} monitored assets across plant facilities
            {summary.delayed_assets > 0 ? ` • ${summary.delayed_assets} delayed` : ""}
          </p>
        </div>

        {canSimulate && (
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={focusAsset}
              onChange={(e) => onChangeFocusAsset(e.target.value)}
              className="rounded-lg bg-white border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 shadow-sm focus:border-blue-600 focus:outline-none"
              title="Monitor all assets or optionally focus degradation on a single asset"
            >
              <option value="">All Assets (Plant-wide)</option>
              {assets.map((a) => (
                <option key={a.id} value={a.id}>
                  Focus: {a.id}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={onSingleSimTick}
              disabled={simBusy || autoStream}
              className="inline-flex items-center gap-1.5 rounded-lg bg-white hover:bg-slate-50 border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 shadow-sm disabled:opacity-50 transition"
            >
              <SkipForward className="w-3.5 h-3.5 text-slate-500" />
              {simBusy ? "Updating..." : "Step Reading"}
            </button>

            <button
              type="button"
              onClick={onToggleAutoStream}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-medium shadow-sm transition ${
                autoStream
                  ? "bg-red-600 hover:bg-red-700 text-white"
                  : "bg-slate-900 hover:bg-slate-800 text-white"
              }`}
            >
              {autoStream ? (
                <>
                  <Square className="w-3.5 h-3.5" />
                  Pause Stream (8s)
                </>
              ) : (
                <>
                  <Play className="w-3.5 h-3.5" />
                  Start Live Stream (8s)
                </>
              )}
            </button>
          </div>
        )}
      </div>

      {/* 4 Executive KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard
          label="Healthy (Good)"
          value={summary.health_bands.Good ?? 0}
          sub="Score 70–100"
          accent="emerald"
          active={bandFilter === "Good"}
          onClick={() => setBandFilter(bandFilter === "Good" ? "all" : "Good")}
        />
        <KpiCard
          label="Watchlist"
          value={summary.health_bands.Watch ?? 0}
          sub="Monitor trend (40–69)"
          accent="amber"
          active={bandFilter === "Watch"}
          onClick={() => setBandFilter(bandFilter === "Watch" ? "all" : "Watch")}
        />
        <KpiCard
          label="Critical"
          value={summary.health_bands.Critical ?? 0}
          sub="Latched until resolved"
          accent="red"
          active={bandFilter === "Critical"}
          onClick={() => setBandFilter(bandFilter === "Critical" ? "all" : "Critical")}
        />
        <KpiCard
          label="Open Work Orders"
          value={summary.open_work_orders_count}
          sub={`${summary.open_alerts_count} active alerts`}
          accent="slate"
        />
      </div>

      {/* Main 2-Column Layout */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6 items-start">
        <div className="xl:col-span-2 rounded-xl bg-white border border-slate-200/90 shadow-sm overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-slate-900">Equipment Health</h2>
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={typeFilter}
                onChange={(e) => setTypeFilter(e.target.value)}
                className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700"
              >
                <option value="all">All Types</option>
                <option value="chiller">Chillers</option>
                <option value="pump">Pumps</option>
                <option value="ahu">AHUs</option>
                <option value="generator">Generators</option>
                <option value="elevator">Elevators</option>
              </select>
              <select
                value={bandFilter}
                onChange={(e) => setBandFilter(e.target.value)}
                className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700"
              >
                <option value="all">All Statuses</option>
                <option value="Good">Good</option>
                <option value="Watch">Watch</option>
                <option value="Critical">Critical</option>
                <option value="No Data">No Data</option>
              </select>
            </div>
          </div>

          {filteredAssets.length === 0 ? (
            <div className="p-10 text-center text-sm text-slate-500">
              No assets match the selected filters.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50/80 text-[11px] font-semibold uppercase tracking-wider text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-5 py-3">Asset</th>
                    <th className="px-4 py-3">Health</th>
                    <th className="px-4 py-3">Est. RUL</th>
                    <th className="px-4 py-3">Condition</th>
                    <th className="px-4 py-3">Feed</th>
                    <th className="px-4 py-3"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredAssets.map((a) => {
                    const score = a.health_score ?? 0;
                    const barColor =
                      a.health_band === "Critical"
                        ? "bg-red-500"
                        : a.health_band === "Watch"
                        ? "bg-amber-500"
                        : "bg-emerald-500";
                    return (
                      <tr
                        key={a.id}
                        onClick={() => onSelectAsset(a.id)}
                        className="hover:bg-slate-50 cursor-pointer transition"
                      >
                        <td className="px-5 py-3.5">
                          <div className="font-semibold text-slate-900">{a.id}</div>
                          <div className="text-xs text-slate-500">
                            {a.asset_type.toUpperCase()} • {a.location}
                          </div>
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="flex items-center gap-2.5">
                            <HealthBandBadge band={a.health_band} />
                            {a.health_score !== null && (
                              <div className="flex items-center gap-2">
                                <div className="w-16 h-1.5 rounded-full bg-slate-100 overflow-hidden hidden sm:block">
                                  <div
                                    className={`h-full rounded-full ${barColor}`}
                                    style={{ width: `${Math.min(100, Math.max(0, score))}%` }}
                                  />
                                </div>
                                <span className="text-xs font-medium text-slate-700 tabular-nums">
                                  {score.toFixed(0)}
                                </span>
                              </div>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3.5 text-xs font-medium text-slate-700 tabular-nums">
                          {a.rul_hours !== null ? `${a.rul_hours} hrs` : "—"}
                        </td>
                        <td className="px-4 py-3.5 text-xs">
                          {a.predicted_fault && a.predicted_fault !== "none" ? (
                            <span className="font-medium text-slate-800 capitalize">
                              {a.predicted_fault.replace(/_/g, " ")}
                            </span>
                          ) : (
                            <span className="text-slate-400">Nominal</span>
                          )}
                        </td>
                        <td className="px-4 py-3.5">
                          <TelemetryBadge status={a.telemetry_status} />
                        </td>
                        <td className="px-4 py-3.5 text-right text-slate-400">
                          <ChevronRight className="w-4 h-4 inline" />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Right Rail: Critical Incidents Log + Watchlist Advisories */}
        <div className="space-y-5">
          {/* Dedicated Critical Incidents Section */}
          <div className="rounded-xl bg-white border border-red-200/80 shadow-sm overflow-hidden">
            <div className="px-5 py-3.5 border-b border-red-100 bg-red-50/40 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <AlertOctagon className="w-4 h-4 text-red-600" />
                <h2 className="text-sm font-semibold text-slate-900">Critical Incidents Log</h2>
              </div>
              <span className="text-xs font-medium text-red-700 tabular-nums">
                {criticalIncidents.filter((c) => c.status !== "resolved").length} active
              </span>
            </div>
            <div className="divide-y divide-slate-100 max-h-64 overflow-y-auto">
              {criticalIncidents.length === 0 ? (
                <div className="p-5 text-xs text-slate-500">No critical incidents logged.</div>
              ) : (
                criticalIncidents.slice(0, 6).map((inc) => (
                  <button
                    key={inc.id}
                    type="button"
                    onClick={() => onSelectAsset(inc.asset_id)}
                    className="w-full text-left px-5 py-3.5 hover:bg-slate-50 transition space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        {inc.asset_id} • <span className="capitalize">{inc.issue_key.replace(/_/g, " ")}</span>
                      </span>
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded-full font-medium capitalize ${
                          inc.status === "resolved"
                            ? "bg-emerald-50 text-emerald-700"
                            : "bg-red-50 text-red-700"
                        }`}
                      >
                        {inc.status}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-500">
                      Triggered {new Date(inc.first_seen_at).toLocaleString()} • Score{" "}
                      {inc.latest_health_score.toFixed(0)}/100
                    </div>
                  </button>
                ))
              )}
            </div>
          </div>

          {/* Attention Required (Watchlist & Critical Advice) */}
          <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-100 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 text-amber-600" />
                <h2 className="text-sm font-semibold text-slate-900">Watch &amp; Action Advisories</h2>
              </div>
              <span className="text-xs text-slate-500">{summary.upcoming_failures.length}</span>
            </div>

            <div className="divide-y divide-slate-100">
              {summary.upcoming_failures.length === 0 ? (
                <div className="p-5 text-xs text-slate-500">All equipment operating within healthy limits.</div>
              ) : (
                summary.upcoming_failures.slice(0, 5).map((item) => (
                  <button
                    key={item.asset_id}
                    type="button"
                    onClick={() => onSelectAsset(item.asset_id)}
                    className="w-full text-left p-4 hover:bg-slate-50 transition space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-slate-900">
                        {item.asset_id} • <span className="capitalize">{item.predicted_fault.replace(/_/g, " ")}</span>
                      </span>
                      <HealthBandBadge band={item.health_band} />
                    </div>
                    <div className="text-xs text-slate-500 tabular-nums">
                      Score {item.health_score.toFixed(0)}/100 • Est. RUL{" "}
                      <span className="font-semibold text-slate-800">{item.rul_hours}h</span>
                    </div>
                    <p className="text-xs text-slate-600 leading-relaxed">{item.recommendation}</p>
                  </button>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function KpiCard({
  label,
  value,
  sub,
  accent,
  onClick,
  active,
}: {
  label: string;
  value: number | string;
  sub: string;
  accent: "emerald" | "amber" | "red" | "slate";
  onClick?: () => void;
  active?: boolean;
}) {
  const numColor = {
    emerald: "text-emerald-700",
    amber: "text-amber-700",
    red: "text-red-700",
    slate: "text-slate-900",
  }[accent];

  return (
    <div
      onClick={onClick}
      className={`rounded-xl bg-white border p-5 shadow-sm transition ${
        onClick ? "cursor-pointer hover:border-slate-300" : ""
      } ${active ? "border-blue-600 ring-1 ring-blue-600" : "border-slate-200/90"}`}
    >
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className={`text-2xl font-semibold mt-1 tabular-nums ${numColor}`}>{value}</div>
      <div className="text-[11px] text-slate-400 mt-1">{sub}</div>
    </div>
  );
}

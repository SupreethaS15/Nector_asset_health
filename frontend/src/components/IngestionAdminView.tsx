import React, { useState } from "react";
import { Cpu, FlaskConical, PlusCircle, RefreshCw, Upload, Users } from "lucide-react";
import { api } from "../api/client";
import type { AssetSummary, CsvUploadSummary, DashboardSummary, Role, User } from "../types";

interface IngestionAdminViewProps {
  assets: AssetSummary[];
  summary: DashboardSummary | null;
  currentUser: User;
  onRefresh: () => Promise<void>;
  onSelectAsset: (assetId: string) => void;
}

const SAMPLE_HEALTHY: Record<string, Record<string, number | null>> = {
  chiller: {
    ambient_temp_c: 28.5,
    load_pct: 65,
    chw_supply_temp_c: 6.5,
    chw_return_temp_c: 10.2,
    cw_in_temp_c: 27.5,
    cw_out_temp_c: 31.2,
    cw_flow_m3h: 240,
    evap_pressure_bar: 3.45,
    cond_pressure_bar: 8.2,
    evap_approach_c: 1.9,
    cond_approach_c: 1.3,
    superheat_c: 4.9,
    oil_temp_c: 53.5,
    vibration_mm_s: 2.05,
    power_kw: 128,
  },
  pump: {
    ambient_temp_c: 28.5,
    load_pct: 66,
    suction_pressure_bar: 1.66,
    discharge_pressure_bar: 6.22,
    flow_m3h: 106.5,
    motor_current_a: 28.3,
    power_kw: 17.3,
    vibration_mm_s: 2.45,
    bearing_temp_c: 53.3,
    seal_leak_ml_h: 2.8,
  },
  ahu: {
    ambient_temp_c: 28.5,
    load_pct: 65,
    supply_air_temp_c: 12.6,
    return_air_temp_c: 23.6,
    airflow_m3h: 17200,
    filter_dp_pa: 115,
    chw_valve_pct: 54,
    fan_power_kw: 7.4,
    vibration_mm_s: 1.9,
    bearing_temp_c: 45.5,
  },
};

export function IngestionAdminView({
  assets,
  summary,
  currentUser,
  onRefresh,
  onSelectAsset,
}: IngestionAdminViewProps) {
  const [assetId, setAssetId] = useState("");
  const [assetName, setAssetName] = useState("");
  const [assetType, setAssetType] = useState("pump");
  const [location, setLocation] = useState("");
  const [make, setMake] = useState("MakeC");
  const [model, setModel] = useState("CP-120");
  const [capacity, setCapacity] = useState("120 m3/h");
  const [assetMsg, setAssetMsg] = useState<string | null>(null);

  const [testAssetId, setTestAssetId] = useState(assets[0]?.id ?? "CH-01");
  const [testResult, setTestResult] = useState<string | null>(null);

  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [csvSummary, setCsvSummary] = useState<CsvUploadSummary | null>(null);
  const [csvBusy, setCsvBusy] = useState(false);

  const [users, setUsers] = useState<User[]>([]);
  const [loadedUsers, setLoadedUsers] = useState(false);
  const [retrainMsg, setRetrainMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const isAdmin = currentUser.role === ("admin" as Role);

  async function handleCreateAsset(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setAssetMsg(null);
    try {
      const created = await api.createAsset({
        id: assetId.trim().toUpperCase(),
        name: assetName.trim(),
        asset_type: assetType,
        location: location.trim(),
        make: make.trim(),
        model: model.trim(),
        capacity: capacity.trim(),
      });
      setAssetMsg(`Registered ${created.id} (${created.health_band}).`);
      setTestAssetId(created.id);
      setAssetId("");
      setAssetName("");
      setLocation("");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create asset");
    }
  }

  async function sendSampleReading(kind: "healthy" | "missing" | "invalid") {
    setError(null);
    setTestResult(null);
    const target = assets.find((a) => a.id === testAssetId);
    if (!target) return;
    const base = SAMPLE_HEALTHY[target.asset_type] ?? { load_pct: 60, vibration_mm_s: 2.1, temp_c: 56, power_kw: 85 };
    const payload = { ...base };

    if (kind === "missing") {
      const keys = Object.keys(payload);
      payload[keys[keys.length - 1]] = null;
      payload[keys[keys.length - 2]] = null;
    } else if (kind === "invalid") {
      const key = target.asset_type === "chiller" ? "chw_supply_temp_c" : "power_kw";
      payload[key] = -15.5;
    }

    try {
      const res = await api.ingestReading(target.id, payload);
      if (!res.scored) {
        setTestResult(`Rejected out-of-range value (${res.data_issue}): ${res.validation_notes.join("; ")}`);
      } else {
        setTestResult(
          `Accepted (${res.data_issue}): health ${res.prediction?.health_score.toFixed(0)}/100 (${res.prediction?.health_band})`
        );
      }
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reading ingestion failed");
    }
  }

  async function handleCsvUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!csvFile) return;
    setError(null);
    setCsvBusy(true);
    try {
      const res = await api.uploadCsv(csvFile);
      setCsvSummary(res);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV upload failed");
    } finally {
      setCsvBusy(false);
    }
  }

  async function loadUsers() {
    setError(null);
    try {
      setUsers(await api.listUsers());
      setLoadedUsers(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users");
    }
  }

  async function handleRetrain() {
    setError(null);
    setRetrainMsg("Retraining models...");
    try {
      const res = await api.retrainModels();
      setRetrainMsg(
        `Models ${res.status}. Closed predictive work orders logged: ${res.closed_predictive_work_orders_logged}.`
      );
      await onRefresh();
    } catch (err) {
      setRetrainMsg(null);
      setError(err instanceof Error ? err.message : "Retrain failed");
    }
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm p-5 space-y-4">
          <div className="flex items-center gap-2">
            <PlusCircle className="w-4 h-4 text-slate-700" />
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Register New Asset</h2>
              <p className="text-xs text-slate-500">Add equipment to the building asset register</p>
            </div>
          </div>

          {assetMsg && (
            <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-700">
              {assetMsg}
            </div>
          )}

          <form onSubmit={handleCreateAsset} className="grid grid-cols-2 gap-3 text-xs">
            <input
              required
              placeholder="Asset ID (e.g. PU-04)"
              value={assetId}
              onChange={(e) => setAssetId(e.target.value)}
              className="rounded-lg bg-white border border-slate-300 px-3 py-2 text-slate-900"
            />
            <select
              value={assetType}
              onChange={(e) => setAssetType(e.target.value)}
              className="rounded-lg bg-white border border-slate-300 px-3 py-2 text-slate-900"
            >
              <option value="chiller">Chiller</option>
              <option value="pump">Pump</option>
              <option value="ahu">AHU</option>
              <option value="generator">Generator</option>
              <option value="elevator">Elevator</option>
            </select>
            <input
              required
              placeholder="Asset Name"
              value={assetName}
              onChange={(e) => setAssetName(e.target.value)}
              className="col-span-2 rounded-lg bg-white border border-slate-300 px-3 py-2 text-slate-900"
            />
            <input
              required
              placeholder="Location (e.g. Block D basement)"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              className="col-span-2 rounded-lg bg-white border border-slate-300 px-3 py-2 text-slate-900"
            />
            <input
              required
              placeholder="Make"
              value={make}
              onChange={(e) => setMake(e.target.value)}
              className="rounded-lg bg-white border border-slate-300 px-3 py-2 text-slate-900"
            />
            <input
              required
              placeholder="Model"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="rounded-lg bg-white border border-slate-300 px-3 py-2 text-slate-900"
            />
            <input
              placeholder="Capacity"
              value={capacity}
              onChange={(e) => setCapacity(e.target.value)}
              className="rounded-lg bg-white border border-slate-300 px-3 py-2 text-slate-900"
            />
            <button
              type="submit"
              className="rounded-lg bg-slate-900 hover:bg-slate-800 px-3 py-2 font-medium text-white"
            >
              Create Asset
            </button>
          </form>
        </div>

        <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm p-5 space-y-4">
          <div className="flex items-center gap-2">
            <FlaskConical className="w-4 h-4 text-slate-700" />
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Sensor Validation Check</h2>
              <p className="text-xs text-slate-500">Verify handling of valid, incomplete, and out-of-range readings</p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <select
              value={testAssetId}
              onChange={(e) => setTestAssetId(e.target.value)}
              className="flex-1 rounded-lg bg-white border border-slate-300 px-3 py-2 text-xs text-slate-900"
            >
              {assets.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.id} ({a.asset_type})
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => onSelectAsset(testAssetId)}
              className="rounded-lg bg-slate-100 hover:bg-slate-200 px-3 py-2 text-xs font-medium text-slate-700"
            >
              Inspect
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <button
              type="button"
              onClick={() => sendSampleReading("healthy")}
              className="rounded-lg bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 px-3 py-2 text-xs font-medium text-emerald-700"
            >
              Normal Reading
            </button>
            <button
              type="button"
              onClick={() => sendSampleReading("missing")}
              className="rounded-lg bg-amber-50 hover:bg-amber-100 border border-amber-200 px-3 py-2 text-xs font-medium text-amber-800"
            >
              Partial Sensors
            </button>
            <button
              type="button"
              onClick={() => sendSampleReading("invalid")}
              className="rounded-lg bg-red-50 hover:bg-red-100 border border-red-200 px-3 py-2 text-xs font-medium text-red-700"
            >
              Invalid (-15.5)
            </button>
          </div>

          {testResult && (
            <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs text-slate-700">
              {testResult}
            </div>
          )}
        </div>
      </div>

      {/* Batch CSV Upload */}
      <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm p-5 space-y-4">
        <div className="flex items-center gap-2">
          <Upload className="w-4 h-4 text-slate-700" />
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Batch CSV Telemetry Upload</h2>
            <p className="text-xs text-slate-500">
              Upload historical or batch sensor CSV telemetry for validation and health scoring.
            </p>
          </div>
        </div>

        <form onSubmit={handleCsvUpload} className="flex flex-wrap items-center gap-3">
          <input
            type="file"
            accept=".csv"
            onChange={(e) => setCsvFile(e.target.files?.[0] ?? null)}
            className="text-xs text-slate-600 file:mr-3 file:rounded-lg file:border file:border-slate-300 file:bg-slate-50 file:px-3 file:py-2 file:text-xs file:font-medium file:text-slate-700 hover:file:bg-slate-100"
          />
          <button
            type="submit"
            disabled={!csvFile || csvBusy}
            className="rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-50 px-4 py-2 text-xs font-medium text-white"
          >
            {csvBusy ? "Processing..." : "Upload & Score CSV"}
          </button>
        </form>

        {csvSummary && (
          <div className="rounded-lg bg-slate-50 border border-slate-200 p-4 text-xs space-y-2">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 font-medium tabular-nums">
              <div className="text-slate-700">Total: {csvSummary.total_rows}</div>
              <div className="text-emerald-700">Clean: {csvSummary.clean}</div>
              <div className="text-amber-700">Imputed: {csvSummary.missing_imputed}</div>
              <div className="text-red-700">Rejected: {csvSummary.invalid_quarantined}</div>
            </div>
            <div className="text-slate-500">
              Alerts Created: {csvSummary.alerts_created} • Alerts Grouped: {csvSummary.alerts_grouped} • Work Orders Created: {csvSummary.work_orders_created}
            </div>
            {csvSummary.sample_errors.length > 0 && (
              <ul className="list-disc list-inside text-red-700">
                {csvSummary.sample_errors.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>

      {/* Model Diagnostics (moved here from dashboard to keep main view uncluttered) */}
      {summary?.model_metrics && (
        <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-slate-700" />
            <h2 className="text-sm font-semibold text-slate-900">Predictive Model Benchmarks</h2>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {Object.entries(summary.model_metrics.asset_types).map(([atype, rep]) => (
              <div key={atype} className="rounded-lg bg-slate-50 border border-slate-200 p-3.5 text-xs space-y-1">
                <div className="flex items-center justify-between font-semibold text-slate-900">
                  <span className="uppercase">{atype}</span>
                  <span className="text-slate-500 font-normal">{rep.failure_within_7d.selected.replace(/_/g, " ")}</span>
                </div>
                <div className="text-slate-600 tabular-nums">
                  7d Failure ROC-AUC: <strong className="text-slate-900">{rep.failure_within_7d.metrics.roc_auc}</strong>
                </div>
                <div className="text-slate-600 tabular-nums">
                  Fault Accuracy: <strong className="text-slate-900">{(rep.fault_type.metrics.accuracy * 100).toFixed(1)}%</strong>
                </div>
                <div className="text-slate-600 tabular-nums">
                  Health MAE: <strong className="text-slate-900">{rep.health_score.metrics.mae}</strong> • RUL MAE:{" "}
                  <strong className="text-slate-900">{rep.rul_hours.metrics.mae}h</strong>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Admin Controls */}
      {isAdmin && (
        <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Users className="w-4 h-4 text-slate-700" />
              <h2 className="text-sm font-semibold text-slate-900">Administration</h2>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadUsers}
                className="rounded-lg bg-slate-100 hover:bg-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700"
              >
                {loadedUsers ? "Refresh Users" : "View Users"}
              </button>
              <button
                type="button"
                onClick={handleRetrain}
                className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 px-3 py-1.5 text-xs font-medium text-white"
              >
                <RefreshCw className="w-3.5 h-3.5" /> Retrain Models
              </button>
            </div>
          </div>

          {retrainMsg && (
            <div className="rounded-lg bg-blue-50 border border-blue-200 px-3 py-2 text-xs text-blue-800">
              {retrainMsg}
            </div>
          )}

          {loadedUsers && (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="py-2">Name</th>
                    <th className="py-2">Email</th>
                    <th className="py-2">Role</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="py-2 text-slate-900 font-medium">{u.full_name}</td>
                      <td className="py-2 text-slate-500">{u.email}</td>
                      <td className="py-2 text-slate-700 capitalize">{u.role.replace("_", " ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

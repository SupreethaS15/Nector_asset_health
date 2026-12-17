import React, { useState } from "react";
import { AlertCircle, BellRing, CheckCircle2, ClipboardList, Plus, UserCheck } from "lucide-react";
import { api } from "../api/client";
import type { AlertItem, AssetSummary, Role, User, WorkOrder } from "../types";
import { PriorityBadge } from "./Badges";

interface OperationsViewProps {
  alerts: AlertItem[];
  workOrders: WorkOrder[];
  assets: AssetSummary[];
  technicians: User[];
  currentUser: User;
  onRefresh: () => Promise<void>;
  onSelectAsset: (assetId: string) => void;
}

export function OperationsView({
  alerts,
  workOrders,
  assets,
  technicians,
  currentUser,
  onRefresh,
  onSelectAsset,
}: OperationsViewProps) {
  const [onlyMine, setOnlyMine] = useState(currentUser.role === "technician");
  const [closingWo, setClosingWo] = useState<WorkOrder | null>(null);
  const [workDone, setWorkDone] = useState("");
  const [resolutionNotes, setResolutionNotes] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [showCreateWo, setShowCreateWo] = useState(false);
  const [newAssetId, setNewAssetId] = useState(assets[0]?.id ?? "CH-01");
  const [newTitle, setNewTitle] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newPriority, setNewPriority] = useState<"low" | "medium" | "high" | "critical">("high");

  const isManagerOrAdmin: boolean =
    currentUser.role === ("admin" as Role) || currentUser.role === ("maintenance_manager" as Role);

  const unacknowledgedCompletions = isManagerOrAdmin
    ? workOrders.filter((w) => w.status === "closed" && !w.manager_acknowledged)
    : [];

  const visibleOrders = onlyMine
    ? workOrders.filter((w) => w.assigned_to_id === currentUser.id)
    : workOrders;

  async function handleAssign(woId: number, techIdStr: string) {
    if (!techIdStr) return;
    setError(null);
    setBusyId(woId);
    try {
      await api.assignWorkOrder(woId, Number(techIdStr));
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to assign work order");
    } finally {
      setBusyId(null);
    }
  }

  async function handleStartWork(woId: number) {
    setError(null);
    setBusyId(woId);
    try {
      await api.updateWorkOrderStatus(woId, { status: "in_progress" });
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update status");
    } finally {
      setBusyId(null);
    }
  }

  async function handleCloseSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!closingWo) return;
    setError(null);
    setBusyId(closingWo.id);
    try {
      await api.updateWorkOrderStatus(closingWo.id, {
        status: "closed",
        work_done: workDone,
        resolution_notes: resolutionNotes,
      });
      setClosingWo(null);
      setWorkDone("");
      setResolutionNotes("");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to close work order");
    } finally {
      setBusyId(null);
    }
  }

  async function handleCreateWo(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.createWorkOrder({
        asset_id: newAssetId,
        title: newTitle,
        description: newDesc,
        priority: newPriority,
      });
      setShowCreateWo(false);
      setNewTitle("");
      setNewDesc("");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create work order");
    }
  }

  async function handleAckAlert(id: number) {
    setError(null);
    try {
      await api.acknowledgeAlert(id);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to acknowledge alert");
    }
  }

  async function handleResolveAlert(id: number) {
    setError(null);
    try {
      await api.resolveAlert(id);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve alert");
    }
  }

  async function handleAckCompletion(woId: number) {
    setError(null);
    try {
      await api.acknowledgeWorkOrderCompletion(woId);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to acknowledge completion");
    }
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Manager Notification: Technician Completed Work */}
      {unacknowledgedCompletions.length > 0 && (
        <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-4 space-y-3">
          <div className="flex items-center gap-2 text-emerald-900 font-semibold text-sm">
            <BellRing className="w-4 h-4 text-emerald-700" />
            Completed by Technicians ({unacknowledgedCompletions.length})
          </div>
          <div className="space-y-2">
            {unacknowledgedCompletions.map((wo) => (
              <div
                key={wo.id}
                className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 rounded-lg bg-white border border-emerald-200 px-3.5 py-2.5 text-xs"
              >
                <div>
                  <span className="font-semibold text-slate-900">
                    WO-{wo.id} ({wo.asset_id})
                  </span>{" "}
                  completed by <span className="font-medium text-slate-800">{wo.assigned_to_name ?? "Technician"}</span>
                  <div className="text-slate-600 mt-0.5">Work done: {wo.work_done}</div>
                </div>
                <button
                  type="button"
                  onClick={() => handleAckCompletion(wo.id)}
                  className="shrink-0 rounded-md bg-emerald-600 hover:bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white"
                >
                  Mark Reviewed
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Active Alerts */}
      <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-100 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 text-amber-600" />
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Active Alerts</h2>
            <p className="text-xs text-slate-500">Consolidated asset threshold and fault alerts</p>
          </div>
        </div>

        {alerts.length === 0 ? (
          <div className="p-6 text-sm text-slate-500">No alerts recorded yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50/80 text-[11px] font-semibold uppercase tracking-wider text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-5 py-3">Asset &amp; Issue</th>
                  <th className="px-4 py-3">Severity</th>
                  <th className="px-4 py-3">Count</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Last Seen</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {alerts.map((al) => (
                  <tr key={al.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3.5">
                      <button
                        type="button"
                        onClick={() => onSelectAsset(al.asset_id)}
                        className="font-semibold text-blue-600 hover:underline"
                      >
                        {al.asset_id}
                      </button>{" "}
                      <span className="text-slate-900 font-medium capitalize">{al.issue_key.replace(/_/g, " ")}</span>
                      <div className="text-xs text-slate-500 mt-0.5">{al.message}</div>
                    </td>
                    <td className="px-4 py-3.5">
                      <PriorityBadge priority={al.severity} />
                    </td>
                    <td className="px-4 py-3.5">
                      <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-700 tabular-nums">
                        ×{al.occurrence_count}
                      </span>
                    </td>
                    <td className="px-4 py-3.5 text-xs capitalize text-slate-600">{al.status}</td>
                    <td className="px-4 py-3.5 text-xs text-slate-500">
                      {new Date(al.last_seen_at).toLocaleString()}
                    </td>
                    <td className="px-5 py-3.5 text-right space-x-2">
                      {al.status === "open" && (
                        <button
                          type="button"
                          onClick={() => handleAckAlert(al.id)}
                          className="text-xs px-2.5 py-1 rounded-md bg-slate-100 hover:bg-slate-200 text-slate-700 font-medium"
                        >
                          Acknowledge
                        </button>
                      )}
                      {isManagerOrAdmin && al.status !== "resolved" && (
                        <button
                          type="button"
                          onClick={() => handleResolveAlert(al.id)}
                          className="text-xs px-2.5 py-1 rounded-md bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border border-emerald-200 font-medium"
                        >
                          Resolve
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Work Orders */}
      <div className="rounded-xl bg-white border border-slate-200/90 shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <ClipboardList className="w-4 h-4 text-slate-700" />
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Maintenance Work Orders</h2>
              <p className="text-xs text-slate-500">
                Assign tasks to technicians and record completed repairs
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={onlyMine}
                onChange={(e) => setOnlyMine(e.target.checked)}
                className="rounded border-slate-300"
              />
              Assigned to me
            </label>
            {isManagerOrAdmin && (
              <button
                type="button"
                onClick={() => setShowCreateWo((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 px-3 py-1.5 text-xs font-medium text-white"
              >
                <Plus className="w-3.5 h-3.5" /> New Work Order
              </button>
            )}
          </div>
        </div>

        {showCreateWo && isManagerOrAdmin && (
          <form onSubmit={handleCreateWo} className="p-5 bg-slate-50 border-b border-slate-200 grid grid-cols-1 md:grid-cols-4 gap-3">
            <select
              value={newAssetId}
              onChange={(e) => setNewAssetId(e.target.value)}
              className="rounded-lg bg-white border border-slate-300 px-3 py-2 text-xs text-slate-900"
            >
              {assets.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.id} ({a.asset_type})
                </option>
              ))}
            </select>
            <input
              type="text"
              required
              placeholder="Work order title"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              className="rounded-lg bg-white border border-slate-300 px-3 py-2 text-xs text-slate-900"
            />
            <select
              value={newPriority}
              onChange={(e) => setNewPriority(e.target.value as typeof newPriority)}
              className="rounded-lg bg-white border border-slate-300 px-3 py-2 text-xs text-slate-900"
            >
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
            </select>
            <button type="submit" className="rounded-lg bg-slate-900 hover:bg-slate-800 px-3 py-2 text-xs font-medium text-white">
              Create Work Order
            </button>
            <textarea
              required
              placeholder="Inspection instructions / details"
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              className="md:col-span-4 rounded-lg bg-white border border-slate-300 px-3 py-2 text-xs text-slate-900"
              rows={2}
            />
          </form>
        )}

        {visibleOrders.length === 0 ? (
          <div className="p-6 text-sm text-slate-500">No work orders found for this filter.</div>
        ) : (
          <div className="divide-y divide-slate-100">
            {visibleOrders.map((wo) => {
              const canTechAct =
                isManagerOrAdmin || (currentUser.role === "technician" && wo.assigned_to_id === currentUser.id);
              return (
                <div key={wo.id} className="p-5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
                  <div className="space-y-1.5 max-w-3xl">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-mono text-slate-400">WO-{wo.id}</span>
                      <PriorityBadge priority={wo.priority} />
                      <span
                        className={`text-xs px-2 py-0.5 rounded-md capitalize font-medium ${
                          wo.status === "closed"
                            ? "bg-emerald-50 text-emerald-700"
                            : wo.status === "in_progress"
                            ? "bg-blue-50 text-blue-700"
                            : "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {wo.status.replace("_", " ")}
                      </span>
                      <button
                        type="button"
                        onClick={() => onSelectAsset(wo.asset_id)}
                        className="text-xs font-semibold text-blue-600 hover:underline"
                      >
                        {wo.asset_id}
                      </button>
                    </div>
                    <div className="text-sm font-semibold text-slate-900">{wo.title}</div>
                    <p className="text-xs text-slate-600 whitespace-pre-line">{wo.description}</p>
                    {wo.work_done && (
                      <div className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2 mt-1">
                        <strong>Work Done:</strong> {wo.work_done}
                      </div>
                    )}
                    <div className="text-[11px] text-slate-400">
                      Assignee: {wo.assigned_to_name ?? "Unassigned"} • Created{" "}
                      {new Date(wo.created_at).toLocaleString()}
                    </div>
                  </div>

                  {wo.status !== "closed" && (
                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      {isManagerOrAdmin && (
                        <div className="flex items-center gap-1.5">
                          <UserCheck className="w-3.5 h-3.5 text-slate-400" />
                          <select
                            value={wo.assigned_to_id ?? ""}
                            disabled={busyId === wo.id}
                            onChange={(e) => handleAssign(wo.id, e.target.value)}
                            className="rounded-lg bg-white border border-slate-300 px-2.5 py-1.5 text-xs text-slate-700"
                          >
                            <option value="">Assign technician...</option>
                            {technicians.map((t) => (
                              <option key={t.id} value={t.id}>
                                {t.full_name}
                              </option>
                            ))}
                          </select>
                        </div>
                      )}

                      {canTechAct && wo.status === "open" && (
                        <button
                          type="button"
                          disabled={busyId === wo.id}
                          onClick={() => handleStartWork(wo.id)}
                          className="rounded-lg bg-slate-100 hover:bg-slate-200 px-3 py-1.5 text-xs font-medium text-slate-800"
                        >
                          Start Work
                        </button>
                      )}

                      {canTechAct && (
                        <button
                          type="button"
                          disabled={busyId === wo.id}
                          onClick={() => {
                            setClosingWo(wo);
                            setWorkDone("");
                            setResolutionNotes("");
                          }}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" /> Close &amp; Log Work
                        </button>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {closingWo && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <form
            onSubmit={handleCloseSubmit}
            className="w-full max-w-md rounded-xl bg-white border border-slate-200 p-6 space-y-4 shadow-xl"
          >
            <h3 className="text-base font-semibold text-slate-900">
              Close WO-{closingWo.id} ({closingWo.asset_id})
            </h3>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Work Done (added to asset history) *
              </label>
              <textarea
                required
                minLength={3}
                rows={3}
                value={workDone}
                onChange={(e) => setWorkDone(e.target.value)}
                placeholder="e.g., Replaced worn pump bearings and laser-aligned shaft"
                className="w-full rounded-lg bg-white border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Resolution Notes (optional)</label>
              <input
                type="text"
                value={resolutionNotes}
                onChange={(e) => setResolutionNotes(e.target.value)}
                placeholder="Verified vibration dropped to 2.1 mm/s"
                className="w-full rounded-lg bg-white border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setClosingWo(null)}
                className="px-3 py-1.5 rounded-lg bg-slate-100 text-xs font-medium text-slate-700"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyId === closingWo.id}
                className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-xs font-medium text-white"
              >
                {busyId === closingWo.id ? "Closing..." : "Confirm Close"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

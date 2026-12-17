import React from "react";
import { AlertOctagon, ArrowRight, X } from "lucide-react";
import type { LiveWsEvent } from "../types";

interface CriticalAlertPopupProps {
  popups: LiveWsEvent[];
  onDismiss: (assetId: string) => void;
  onInspectAsset: (assetId: string) => void;
  onOpenOperations: () => void;
}

export function CriticalAlertPopup({
  popups,
  onDismiss,
  onInspectAsset,
  onOpenOperations,
}: CriticalAlertPopupProps) {
  if (popups.length === 0) return null;

  return (
    <div className="fixed bottom-5 right-5 z-50 flex flex-col gap-3 w-full max-w-sm px-4 sm:px-0">
      {popups.map((ev) => (
        <div
          key={ev.asset_id}
          role="alert"
          className="rounded-xl bg-white border border-red-200 border-l-4 border-l-red-600 shadow-xl p-4"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-2.5">
              <div className="p-2 rounded-lg bg-red-50 text-red-600 shrink-0">
                <AlertOctagon className="w-5 h-5" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wide text-red-700">
                    Confirmed Critical Alert
                  </span>
                  <span className="text-xs font-semibold px-1.5 py-0.5 rounded bg-slate-100 text-slate-800">
                    {ev.asset_id}
                  </span>
                </div>
                <p className="text-sm font-semibold text-slate-900 mt-1 capitalize">
                  {ev.predicted_fault !== "none"
                    ? ev.predicted_fault.replace(/_/g, " ")
                    : "Severe Health Degradation"}
                </p>
                <p className="text-xs text-slate-600 mt-0.5 tabular-nums">
                  Health <strong className="text-red-700">{ev.health_score.toFixed(1)}</strong>/100 • RUL{" "}
                  <strong className="text-red-700">{ev.rul_hours}h</strong> •{" "}
                  {(ev.failure_probability * 100).toFixed(0)}% failure risk
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => onDismiss(ev.asset_id)}
              className="text-slate-400 hover:text-slate-700 p-1"
              aria-label="Dismiss alert"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="mt-3 pt-2.5 border-t border-slate-100 flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                onOpenOperations();
                onDismiss(ev.asset_id);
              }}
              className="rounded-lg bg-slate-100 hover:bg-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700"
            >
              Work Orders
            </button>
            <button
              type="button"
              onClick={() => {
                onInspectAsset(ev.asset_id);
                onDismiss(ev.asset_id);
              }}
              className="inline-flex items-center gap-1 rounded-lg bg-red-600 hover:bg-red-700 px-3 py-1.5 text-xs font-medium text-white"
            >
              Inspect Asset <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

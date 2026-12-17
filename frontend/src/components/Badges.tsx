import React from "react";

export function HealthBandBadge({ band }: { band: string }) {
  const styles: Record<string, { box: string; dot: string }> = {
    Good: { box: "bg-emerald-50 text-emerald-700 border-emerald-200", dot: "bg-emerald-500" },
    Watch: { box: "bg-amber-50 text-amber-800 border-amber-200", dot: "bg-amber-500" },
    Critical: { box: "bg-red-50 text-red-700 border-red-200", dot: "bg-red-500" },
    "No Data": { box: "bg-slate-100 text-slate-600 border-slate-200", dot: "bg-slate-400" },
  };
  const s = styles[band] ?? styles["No Data"];
  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${s.box}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${s.dot}`} />
      {band}
    </span>
  );
}

export function TelemetryBadge({ status }: { status: "live" | "delayed" | "no_data" }) {
  const map = {
    live: { cls: "bg-blue-50 text-blue-700 border-blue-200", label: "Live" },
    delayed: { cls: "bg-orange-50 text-orange-700 border-orange-200", label: "Delayed" },
    no_data: { cls: "bg-slate-100 text-slate-600 border-slate-200", label: "No Data" },
  }[status];
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium border ${map.cls}`}>
      {map.label}
    </span>
  );
}

export function PriorityBadge({ priority }: { priority: string }) {
  const styles: Record<string, string> = {
    critical: "bg-red-50 text-red-700 border-red-200",
    high: "bg-orange-50 text-orange-700 border-orange-200",
    medium: "bg-amber-50 text-amber-800 border-amber-200",
    low: "bg-slate-100 text-slate-600 border-slate-200",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-semibold uppercase border ${
        styles[priority] ?? styles.low
      }`}
    >
      {priority}
    </span>
  );
}

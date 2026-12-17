import React, { useCallback, useEffect, useRef, useState } from "react";
import { Activity, ClipboardList, Database, LayoutDashboard, LogOut } from "lucide-react";
import { api, getToken, getWebSocketUrl, setToken } from "./api/client";
import { AssetDetailView } from "./components/AssetDetailView";
import { AuthView } from "./components/AuthView";
import { CriticalAlertPopup } from "./components/CriticalAlertPopup";
import { DashboardView } from "./components/DashboardView";
import { IngestionAdminView } from "./components/IngestionAdminView";
import { OperationsView } from "./components/OperationsView";
import type {
  AlertItem,
  AssetDetail,
  AssetSummary,
  DashboardSummary,
  LiveWsEvent,
  User,
  WorkOrder,
} from "./types";

type Tab = "dashboard" | "operations" | "ingestion" | "asset_detail";

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [tab, setTab] = useState<Tab>("dashboard");
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(null);

  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [assets, setAssets] = useState<AssetSummary[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [workOrders, setWorkOrders] = useState<WorkOrder[]>([]);
  const [technicians, setTechnicians] = useState<User[]>([]);

  const [assetDetail, setAssetDetail] = useState<AssetDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [criticalPopups, setCriticalPopups] = useState<LiveWsEvent[]>([]);
  const [wsConnected, setWsConnected] = useState(false);
  const [autoStream, setAutoStream] = useState(false);
  const [simBusy, setSimBusy] = useState(false);
  const [focusAsset, setFocusAsset] = useState("");
  const [appError, setAppError] = useState<string | null>(null);

  const selectedAssetRef = useRef<string | null>(null);
  selectedAssetRef.current = selectedAssetId;
  const notifiedAlertIdsRef = useRef<Set<number>>(new Set());

  const loadAll = useCallback(async (activeUser: User) => {
    setAppError(null);
    try {
      const [sumRes, assetsRes, alertsRes, woRes] = await Promise.all([
        api.dashboardSummary(),
        api.listAssets(),
        api.listAlerts(),
        api.listWorkOrders(),
      ]);
      setSummary(sumRes);
      setAssets(assetsRes);
      setAlerts(alertsRes);
      setWorkOrders(woRes);
      if (activeUser.role === "admin" || activeUser.role === "maintenance_manager") {
        setTechnicians(await api.listTechnicians());
      }
      if (selectedAssetRef.current) {
        const det = await api.getAssetDetail(selectedAssetRef.current);
        setAssetDetail(det);
      }
    } catch (err) {
      setAppError(err instanceof Error ? err.message : "Failed to load dashboard data");
    }
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setAuthChecking(false);
      return;
    }
    api
      .me()
      .then((u) => setUser(u))
      .catch(() => setToken(null))
      .finally(() => setAuthChecking(false));
  }, []);

  useEffect(() => {
    if (user) {
      void loadAll(user);
    }
  }, [user, loadAll]);

  useEffect(() => {
    if (!user) return;
    let ws: WebSocket | null = null;
    let closed = false;
    let retryTimer: number | undefined;

    function connect() {
      ws = new WebSocket(getWebSocketUrl());
      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => {
        setWsConnected(false);
        if (!closed) {
          retryTimer = window.setTimeout(connect, 2500);
        }
      };
      ws.onmessage = (msg) => {
        try {
          const parsed = JSON.parse(msg.data) as LiveWsEvent;
          if (parsed.event === "reading_ingested") {
            if (parsed.notify_critical && parsed.alert_id !== null) {
              if (!notifiedAlertIdsRef.current.has(parsed.alert_id)) {
                notifiedAlertIdsRef.current.add(parsed.alert_id);
                setCriticalPopups((prev) => {
                  const others = prev.filter((p) => p.asset_id !== parsed.asset_id);
                  return [parsed, ...others].slice(0, 3);
                });
              }
            }
            void loadAll(user!);
          } else if (parsed.event === "work_order_closed") {
            void loadAll(user!);
          }
        } catch {
          // ignore malformed messages
        }
      };
    }

    connect();
    return () => {
      closed = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      ws?.close();
    };
  }, [user, loadAll]);

  const runSingleSimTick = useCallback(async () => {
    if (simBusy) return;
    setSimBusy(true);
    try {
      await api.simTick(focusAsset || undefined, true);
      if (user) await loadAll(user);
    } catch (err) {
      setAppError(err instanceof Error ? err.message : "Live update failed");
      setAutoStream(false);
    } finally {
      setSimBusy(false);
    }
  }, [simBusy, focusAsset, user, loadAll]);

  // Realistic 8-second live stream interval
  useEffect(() => {
    if (!autoStream || !user) return;
    const timer = window.setInterval(() => {
      void runSingleSimTick();
    }, 8000);
    return () => window.clearInterval(timer);
  }, [autoStream, user, runSingleSimTick]);

  async function openAsset(assetId: string) {
    setSelectedAssetId(assetId);
    setTab("asset_detail");
    setDetailLoading(true);
    setDetailError(null);
    try {
      setAssetDetail(await api.getAssetDetail(assetId));
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "Failed to load asset details");
    } finally {
      setDetailLoading(false);
    }
  }

  function handleLogout() {
    setAutoStream(false);
    setToken(null);
    setUser(null);
    setSummary(null);
    setCriticalPopups([]);
    notifiedAlertIdsRef.current.clear();
  }

  if (authChecking) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-slate-500 text-sm">
        Checking session...
      </div>
    );
  }

  if (!user) {
    return <AuthView onAuthenticated={(u) => setUser(u)} />;
  }

  const canManageIngestion = user.role === "admin" || user.role === "maintenance_manager";
  const completedUnackedCount = canManageIngestion
    ? workOrders.filter((w) => w.status === "closed" && !w.manager_acknowledged).length
    : 0;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-15 py-3 flex items-center justify-between gap-4">
          <div className="flex items-center gap-6">
            <button
              type="button"
              onClick={() => {
                setSelectedAssetId(null);
                setTab("dashboard");
              }}
              className="flex items-center gap-2.5 text-left"
            >
              <div className="p-1.5 rounded-lg bg-slate-900 text-white">
                <Activity className="w-4 h-4" />
              </div>
              <span className="font-semibold text-slate-900 tracking-tight">Nector AssetPulse</span>
            </button>

            <nav className="hidden md:flex items-center gap-1">
              <NavButton
                active={tab === "dashboard" || tab === "asset_detail"}
                onClick={() => {
                  setSelectedAssetId(null);
                  setTab("dashboard");
                }}
                icon={<LayoutDashboard className="w-4 h-4" />}
                label="Overview"
              />
              <NavButton
                active={tab === "operations"}
                onClick={() => {
                  setSelectedAssetId(null);
                  setTab("operations");
                }}
                icon={<ClipboardList className="w-4 h-4" />}
                label={
                  completedUnackedCount > 0
                    ? `Alerts & Work Orders (${workOrders.filter((w) => w.status !== "closed").length} • ${completedUnackedCount} done)`
                    : `Alerts & Work Orders (${workOrders.filter((w) => w.status !== "closed").length})`
                }
              />
              {canManageIngestion && (
                <NavButton
                  active={tab === "ingestion"}
                  onClick={() => {
                    setSelectedAssetId(null);
                    setTab("ingestion");
                  }}
                  icon={<Database className="w-4 h-4" />}
                  label="Assets & Data"
                />
              )}
            </nav>
          </div>

          <div className="flex items-center gap-3">
            <div className="text-right hidden sm:block">
              <div className="text-xs font-semibold text-slate-900">{user.full_name}</div>
              <div className="text-[11px] uppercase tracking-wide text-slate-500">
                {user.role.replace("_", " ")}
              </div>
            </div>
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg bg-white border border-slate-200 hover:bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700"
            >
              <LogOut className="w-3.5 h-3.5" /> Logout
            </button>
          </div>
        </div>

        <div className="md:hidden border-t border-slate-100 px-4 py-2 flex items-center gap-1 overflow-x-auto">
          <NavButton
            active={tab === "dashboard" || tab === "asset_detail"}
            onClick={() => {
              setSelectedAssetId(null);
              setTab("dashboard");
            }}
            icon={<LayoutDashboard className="w-3.5 h-3.5" />}
            label="Overview"
          />
          <NavButton
            active={tab === "operations"}
            onClick={() => {
              setSelectedAssetId(null);
              setTab("operations");
            }}
            icon={<ClipboardList className="w-3.5 h-3.5" />}
            label="Alerts & WOs"
          />
          {canManageIngestion && (
            <NavButton
              active={tab === "ingestion"}
              onClick={() => {
                setSelectedAssetId(null);
                setTab("ingestion");
              }}
              icon={<Database className="w-3.5 h-3.5" />}
              label="Assets & Data"
            />
          )}
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-7 space-y-6">
        {appError && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
            {appError}
          </div>
        )}

        {tab === "dashboard" && (
          <DashboardView
            summary={summary}
            assets={assets}
            alerts={alerts}
            wsConnected={wsConnected}
            userRole={user.role}
            autoStream={autoStream}
            simBusy={simBusy}
            focusAsset={focusAsset}
            onChangeFocusAsset={setFocusAsset}
            onToggleAutoStream={() => setAutoStream((v) => !v)}
            onSingleSimTick={() => void runSingleSimTick()}
            onSelectAsset={(id) => void openAsset(id)}
          />
        )}

        {tab === "asset_detail" && (
          <AssetDetailView
            detail={assetDetail}
            loading={detailLoading}
            error={detailError}
            onBack={() => {
              setSelectedAssetId(null);
              setTab("dashboard");
            }}
          />
        )}

        {tab === "operations" && (
          <OperationsView
            alerts={alerts}
            workOrders={workOrders}
            assets={assets}
            technicians={technicians}
            currentUser={user}
            onRefresh={() => loadAll(user)}
            onSelectAsset={(id) => void openAsset(id)}
          />
        )}

        {tab === "ingestion" && canManageIngestion && (
          <IngestionAdminView
            assets={assets}
            summary={summary}
            currentUser={user}
            onRefresh={() => loadAll(user)}
            onSelectAsset={(id) => void openAsset(id)}
          />
        )}
      </main>

      <CriticalAlertPopup
        popups={criticalPopups}
        onDismiss={(assetId) =>
          setCriticalPopups((prev) => prev.filter((p) => p.asset_id !== assetId))
        }
        onInspectAsset={(id) => void openAsset(id)}
        onOpenOperations={() => {
          setSelectedAssetId(null);
          setTab("operations");
        }}
      />
    </div>
  );
}

function NavButton({
  active,
  onClick,
  icon,
  label,
}: {
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
        active
          ? "bg-slate-100 text-slate-900"
          : "text-slate-600 hover:text-slate-900 hover:bg-slate-50"
      }`}
    >
      {icon}
      {label}
    </button>
  );
}
export default App;

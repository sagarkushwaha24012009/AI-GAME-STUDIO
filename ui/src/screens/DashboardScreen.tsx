import { useMutation, useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { useAppStore } from "../store/appStore";

interface SystemStatus {
  version: string;
  network_allowed: boolean;
  data_dir: string;
  workspace_roots: string[];
  resources: {
    total_ram_mb: number;
    available_ram_mb: number;
    disk_free_gb: number;
    cpu_percent: number;
    memory_floor_mb: number;
    heavy_slots: number;
  };
  db_integrity: string;
  audit_chain_valid: boolean;
  audit_count: number;
}

export function DashboardScreen() {
  const recentEvents = useAppStore((s) => s.recentEvents);

  const statusQ = useQuery({
    queryKey: ["system-status"],
    queryFn: () => apiFetch<SystemStatus>("/api/v1/system/status"),
    refetchInterval: 5000,
  });

  const approvalsQ = useQuery({
    queryKey: ["approvals-pending"],
    queryFn: () => apiFetch<Array<{ id: string }>>("/api/v1/approvals?state=pending"),
  });

  const diagMut = useMutation({
    mutationFn: () =>
      apiFetch<{ bundle_path: string; bytes: number }>("/api/v1/diagnostics/bundle", {
        method: "POST",
      }),
  });

  const st = statusQ.data;

  return (
    <section aria-label="Studio Dashboard">
      <h2 style={{ marginTop: 0 }}>Dashboard</h2>
      {statusQ.isError && (
        <div className="card" role="alert">
          Failed to load system status: {(statusQ.error as Error).message}
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Host Resource Governor</h3>
          {st ? (
            <div style={{ display: "grid", gap: 6 }}>
              <div>
                RAM Available: <strong>{st.resources.available_ram_mb} MB</strong> / {st.resources.total_ram_mb} MB
                {" "}
                <span className={st.resources.available_ram_mb >= st.resources.memory_floor_mb ? "badge badge-ok" : "badge badge-warn"}>
                  Floor {st.resources.memory_floor_mb} MB
                </span>
              </div>
              <div>Disk Free: <strong>{st.resources.disk_free_gb} GB</strong></div>
              <div>CPU Load: <strong>{st.resources.cpu_percent}%</strong> | Heavy Job Slots: <strong>{st.resources.heavy_slots}</strong></div>
              <div>
                Offline Policy:{" "}
                <span className={!st.network_allowed ? "badge badge-ok" : "badge badge-warn"}>
                  {st.network_allowed ? "Outbound Network Allowed" : "Local-Only Offline Mode"}
                </span>
              </div>
            </div>
          ) : (
            <div className="muted">Loading telemetry...</div>
          )}
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>Integrity & Governance</h3>
          {st ? (
            <div style={{ display: "grid", gap: 6 }}>
              <div>
                SQLite Quick Check:{" "}
                <span className={st.db_integrity === "ok" ? "badge badge-ok" : "badge badge-danger"}>
                  {st.db_integrity}
                </span>
              </div>
              <div>
                Audit Hash Chain:{" "}
                <span className={st.audit_chain_valid ? "badge badge-ok" : "badge badge-danger"}>
                  {st.audit_chain_valid ? `Verified (${st.audit_count} events)` : "Tamper Detected"}
                </span>
              </div>
              <div>
                Pending Approvals:{" "}
                <strong>{approvalsQ.data ? approvalsQ.data.length : 0}</strong>
              </div>
              <div style={{ marginTop: 8 }}>
                <button
                  className="btn btn-primary"
                  onClick={() => diagMut.mutate()}
                  disabled={diagMut.isPending}
                >
                  {diagMut.isPending ? "Generating Bundle..." : "Generate Redacted Diagnostics Bundle"}
                </button>
              </div>
              {diagMut.data && (
                <div className="mono muted">
                  Created: {diagMut.data.bundle_path} ({diagMut.data.bytes} B)
                </div>
              )}
            </div>
          ) : (
            <div className="muted">Loading integrity checks...</div>
          )}
        </div>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Live Event Feed</h3>
        {recentEvents.length === 0 ? (
          <div className="muted">Waiting for real-time backend events...</div>
        ) : (
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {recentEvents.slice(0, 12).map((evt) => (
              <li key={evt.seq} className="mono">
                #{evt.seq} [{evt.type}] {JSON.stringify(evt.payload).slice(0, 140)}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

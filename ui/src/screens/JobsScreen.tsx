import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { VirtualList } from "../components/VirtualList";
import { useAppStore } from "../store/appStore";

interface JobItem {
  id: string;
  type: string;
  job_class: string;
  state: string;
  priority: number;
  queue_reason: string | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
}

interface JobLogItem {
  seq: number;
  ts: string;
  level: string;
  line: string;
}

export function JobsScreen() {
  const qc = useQueryClient();
  const selectedProjectId = useAppStore((s) => s.selectedProjectId);
  const [inspectJobId, setInspectJobId] = useState<string | null>(null);

  const jobsQ = useQuery({
    queryKey: ["jobs"],
    queryFn: () => apiFetch<JobItem[]>("/api/v1/jobs"),
    refetchInterval: 2000,
  });

  const logsQ = useQuery({
    queryKey: ["job-logs", inspectJobId],
    enabled: Boolean(inspectJobId),
    queryFn: () => apiFetch<JobLogItem[]>(`/api/v1/jobs/${inspectJobId}/logs`),
    refetchInterval: 2000,
  });

  const submitDemoMut = useMutation({
    mutationFn: (jobClass: "light" | "heavy") =>
      apiFetch<JobItem>("/api/v1/jobs", {
        method: "POST",
        body: JSON.stringify({
          type: "demo.sleep",
          project_id: selectedProjectId,
          job_class: jobClass,
          estimated_peak_mb: jobClass === "heavy" ? 1024 : 128,
          params: { steps: 4, step_delay_s: 0.4 },
        }),
      }),
    onSuccess: (j) => {
      setInspectJobId(j.id);
      void qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });

  const cancelMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/api/v1/jobs/${id}/cancel`, { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const retryMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/api/v1/jobs/${id}/retry`, { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const stateBadge = (state: string) => {
    if (state === "succeeded") return "badge badge-ok";
    if (state === "failed" || state === "interrupted") return "badge badge-danger";
    if (state === "running" || state === "queued" || state === "cancelling") return "badge badge-warn";
    return "badge badge-neutral";
  };

  return (
    <section aria-label="Background Jobs">
      <h2 style={{ marginTop: 0 }}>Background Jobs & Logs</h2>

      <div className="card row">
        <button className="btn btn-primary" onClick={() => submitDemoMut.mutate("light")}>
          Run Light Verification Job
        </button>
        <button className="btn" onClick={() => submitDemoMut.mutate("heavy")}>
          Run Heavy Resource-Guarded Job
        </button>
      </div>

      <div className="card">
        <table className="table">
          <thead>
            <tr>
              <th>Type</th>
              <th>Class</th>
              <th>State</th>
              <th>Detail / Reason</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {(jobsQ.data || []).map((j) => (
              <tr key={j.id}>
                <td className="mono">{j.type}</td>
                <td>{j.job_class}</td>
                <td><span className={stateBadge(j.state)}>{j.state}</span></td>
                <td className="muted mono">{j.error_message || j.queue_reason || j.id.slice(0, 8)}</td>
                <td className="row">
                  <button className="btn" onClick={() => setInspectJobId(j.id)}>Logs</button>
                  {(j.state === "queued" || j.state === "running") && (
                    <button className="btn" onClick={() => cancelMut.mutate(j.id)}>Cancel</button>
                  )}
                  {(j.state === "failed" || j.state === "cancelled" || j.state === "interrupted") && (
                    <button className="btn" onClick={() => retryMut.mutate(j.id)}>Retry</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {inspectJobId && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Virtualized Job Logs ({inspectJobId.slice(0, 8)})</h3>
          <VirtualList
            items={logsQ.data || []}
            itemHeight={28}
            height={260}
            emptyText="No log lines recorded for this job yet."
            renderItem={(ln) => (
              <span className="mono">
                [{ln.seq}] {ln.level.toUpperCase()} {ln.line}
              </span>
            )}
          />
        </div>
      )}
    </section>
  );
}

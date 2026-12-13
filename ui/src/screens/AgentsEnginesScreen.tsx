import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { useAppStore } from "../store/appStore";

interface RoleItem {
  id: string;
  title: string;
  purpose: string;
  allowed_tools: string[];
}

interface ProviderItem {
  id: string;
  kind: string;
  display_name: string;
  base_url: string;
  enabled: boolean;
  today_tokens: number;
}

interface EngineInstall {
  id: string;
  engine: string;
  version: string;
  exe_path_abs: string;
  probe_status: string;
  probe_detail: string | null;
}

export function AgentsEnginesScreen() {
  const qc = useQueryClient();
  const selectedProjectId = useAppStore((s) => s.selectedProjectId);
  const [roleId, setRoleId] = useState("producer");
  const [providerId, setProviderId] = useState("null");
  const [objective, setObjective] = useState("Audit starter project files and summarize engineering milestones.");

  const rolesQ = useQuery({
    queryKey: ["agent-roles"],
    queryFn: () => apiFetch<RoleItem[]>("/api/v1/agents/roles"),
  });

  const providersQ = useQuery({
    queryKey: ["providers"],
    queryFn: () => apiFetch<ProviderItem[]>("/api/v1/providers"),
  });

  const installsQ = useQuery({
    queryKey: ["engine-installations"],
    queryFn: () => apiFetch<EngineInstall[]>("/api/v1/engines/installations"),
  });

  const runAgentMut = useMutation({
    mutationFn: () =>
      apiFetch<{ id: string; status: string; result: unknown }>("/api/v1/agents/runs", {
        method: "POST",
        body: JSON.stringify({
          role_id: roleId,
          objective,
          project_id: selectedProjectId,
          provider_id: providerId,
        }),
      }),
  });

  const scanEnginesMut = useMutation({
    mutationFn: () => apiFetch<EngineInstall[]>("/api/v1/engines/scan", { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["engine-installations"] }),
  });

  return (
    <section aria-label="Agents and Engines">
      <h2 style={{ marginTop: 0 }}>Specialist Agents, AI Providers & Engines</h2>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Run Specialist Agent (15 Least-Privilege Roles)</h3>
        <div className="row" style={{ marginBottom: 8 }}>
          <select className="select" value={roleId} onChange={(e) => setRoleId(e.target.value)} aria-label="Agent Role">
            {(rolesQ.data || []).map((r) => (
              <option key={r.id} value={r.id}>{r.title} ({r.id})</option>
            ))}
          </select>
          <select className="select" value={providerId} onChange={(e) => setProviderId(e.target.value)} aria-label="Provider">
            {(providersQ.data || []).map((p) => (
              <option key={p.id} value={p.id}>{p.display_name}</option>
            ))}
          </select>
          <button className="btn btn-primary" onClick={() => runAgentMut.mutate()} disabled={runAgentMut.isPending}>
            {runAgentMut.isPending ? "Running..." : "Execute Agent Run"}
          </button>
        </div>
        <textarea
          className="textarea"
          rows={3}
          style={{ width: "100%" }}
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          aria-label="Agent Objective"
        />
        {runAgentMut.data && (
          <pre className="mono" style={{ marginTop: 8, whiteSpace: "pre-wrap" }}>
            {JSON.stringify(runAgentMut.data.result, null, 2)}
          </pre>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3 style={{ marginTop: 0 }}>Engine & DCC Installations</h3>
            <button className="btn" onClick={() => scanEnginesMut.mutate()} disabled={scanEnginesMut.isPending}>
              {scanEnginesMut.isPending ? "Scanning..." : "Scan Machine"}
            </button>
          </div>
          {(installsQ.data || []).length === 0 ? (
            <div className="muted">No Unity, Blender, or Godot executables detected on PATH / standard locations.</div>
          ) : (
            <table className="table">
              <thead><tr><th>Engine</th><th>Version</th><th>Status</th></tr></thead>
              <tbody>
                {(installsQ.data || []).map((inst) => (
                  <tr key={inst.id}>
                    <td>{inst.engine}</td>
                    <td className="mono">{inst.version}</td>
                    <td><span className={inst.probe_status === "ready" ? "badge badge-ok" : "badge badge-warn"}>{inst.probe_status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>Configured AI Providers</h3>
          <table className="table">
            <thead><tr><th>ID</th><th>Kind</th><th>Endpoint</th><th>Tokens Today</th></tr></thead>
            <tbody>
              {(providersQ.data || []).map((p) => (
                <tr key={p.id}>
                  <td className="mono">{p.id}</td>
                  <td>{p.kind}</td>
                  <td className="mono">{p.base_url}</td>
                  <td>{p.today_tokens}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}

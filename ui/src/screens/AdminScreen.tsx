import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";

interface CatalogueEntry {
  id: string;
  name: string;
  category: string;
  engines: string[];
  licence: string;
  summary: string;
}

interface BackupEntry {
  id: string;
  path: string;
  bytes: number;
  sha256: string;
  kind: string;
  created_at: string;
}

export function AdminScreen() {
  const qc = useQueryClient();
  const [catQuery, setCatQuery] = useState("");
  const [restoreId, setRestoreId] = useState<string | null>(null);
  const [confirmRestore, setConfirmRestore] = useState("");
  const [secretName, setSecretName] = useState("");
  const [secretVal, setSecretVal] = useState("");

  const catQ = useQuery({
    queryKey: ["catalogue", catQuery],
    queryFn: () =>
      apiFetch<{ entries: CatalogueEntry[] }>(
        `/api/v1/catalogue${catQuery ? `?q=${encodeURIComponent(catQuery)}` : ""}`
      ),
  });

  const backupsQ = useQuery({
    queryKey: ["backups"],
    queryFn: () => apiFetch<BackupEntry[]>("/api/v1/backups"),
  });

  const secretsQ = useQuery({
    queryKey: ["secrets"],
    queryFn: () => apiFetch<{ names: string[] }>("/api/v1/secrets"),
  });

  const settingsQ = useQuery({
    queryKey: ["settings"],
    queryFn: () => apiFetch<{ network_allowed: boolean; default_provider: string }>("/api/v1/settings"),
  });

  const createBackupMut = useMutation({
    mutationFn: () =>
      apiFetch("/api/v1/backups", {
        method: "POST",
        body: JSON.stringify({ kind: "manual", reason: "UI backup" }),
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["backups"] }),
  });

  const restoreMut = useMutation({
    mutationFn: (p: { id: string; confirm_text: string }) =>
      apiFetch(`/api/v1/backups/${p.id}/restore`, {
        method: "POST",
        body: JSON.stringify({ confirm_text: p.confirm_text }),
      }),
    onSuccess: () => {
      setRestoreId(null);
      setConfirmRestore("");
      void qc.invalidateQueries({ queryKey: ["backups"] });
    },
  });

  const putSecretMut = useMutation({
    mutationFn: () =>
      apiFetch("/api/v1/secrets", {
        method: "POST",
        body: JSON.stringify({ name: secretName, value: secretVal }),
      }),
    onSuccess: () => {
      setSecretName("");
      setSecretVal("");
      void qc.invalidateQueries({ queryKey: ["secrets"] });
    },
  });

  const toggleNetMut = useMutation({
    mutationFn: (next: boolean) =>
      apiFetch("/api/v1/settings", {
        method: "PATCH",
        body: JSON.stringify({ network_enabled: next }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["settings"] });
      void qc.invalidateQueries({ queryKey: ["system-status"] });
    },
  });

  return (
    <section aria-label="Catalogue Backups and Settings">
      <h2 style={{ marginTop: 0 }}>Catalogue, Backups & Settings</h2>

      <div className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h3 style={{ marginTop: 0 }}>Curated Offline Repository Catalogue</h3>
          <input
            className="input"
            value={catQuery}
            onChange={(e) => setCatQuery(e.target.value)}
            placeholder="Search curated tools & assets..."
            aria-label="Search Catalogue"
          />
        </div>
        <table className="table">
          <thead><tr><th>Name</th><th>Category</th><th>Engines</th><th>Licence</th><th>Summary</th></tr></thead>
          <tbody>
            {(catQ.data?.entries || []).map((e) => (
              <tr key={e.id}>
                <td><strong>{e.name}</strong></td>
                <td>{e.category}</td>
                <td className="mono">{e.engines.join(", ")}</td>
                <td><span className="badge badge-ok">{e.licence}</span></td>
                <td>{e.summary}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3 style={{ marginTop: 0 }}>SQLite Backups</h3>
            <button className="btn btn-primary" onClick={() => createBackupMut.mutate()}>
              Create Backup
            </button>
          </div>
          {(backupsQ.data || []).map((b) => (
            <div key={b.id} className="row" style={{ justifyContent: "space-between", padding: "6px 0", borderBottom: "1px solid #f0f2f5" }}>
              <div>
                <div className="mono">{b.kind} ({b.bytes} B)</div>
                <div className="mono muted">{b.sha256.slice(0, 16)}...</div>
              </div>
              <button className="btn" onClick={() => setRestoreId(b.id)}>Restore</button>
            </div>
          ))}
          {restoreId && (
            <div style={{ marginTop: 10 }}>
              <div className="muted">Type <strong>RESTORE</strong> to replace active DB (takes pre-restore backup first):</div>
              <div className="row" style={{ marginTop: 6 }}>
                <input className="input" value={confirmRestore} onChange={(e) => setConfirmRestore(e.target.value)} placeholder="RESTORE" />
                <button
                  className="btn btn-danger"
                  disabled={confirmRestore !== "RESTORE"}
                  onClick={() => restoreMut.mutate({ id: restoreId, confirm_text: confirmRestore })}
                >
                  Confirm Restore
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>Settings & DPAPI Secret Store</h3>
          {settingsQ.data && (
            <div className="row" style={{ marginBottom: 12 }}>
              <span>
                Outbound Network:{" "}
                <strong>{settingsQ.data.network_allowed ? "Enabled" : "Disabled (Offline Safe)"}</strong>
              </span>
              <button
                className="btn"
                onClick={() => toggleNetMut.mutate(!settingsQ.data?.network_allowed)}
              >
                Toggle Network
              </button>
            </div>
          )}
          <div className="row" style={{ marginBottom: 8 }}>
            <input className="input" value={secretName} onChange={(e) => setSecretName(e.target.value)} placeholder="Secret name (e.g. openai_key)" />
            <input className="input" type="password" value={secretVal} onChange={(e) => setSecretVal(e.target.value)} placeholder="Secret value" />
            <button className="btn" disabled={!secretName || !secretVal} onClick={() => putSecretMut.mutate()}>Save Secret</button>
          </div>
          <div className="muted mono">Stored secret refs: {(secretsQ.data?.names || []).join(", ") || "None"}</div>
        </div>
      </div>
    </section>
  );
}

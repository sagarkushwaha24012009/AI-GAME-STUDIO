import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { useAppStore } from "../store/appStore";

interface ProjectItem {
  id: string;
  name: string;
  root_path: string;
  engine: string;
  template_id: string | null;
  state: string;
  updated_at: string;
}

interface TemplateItem {
  id: string;
  name: string;
  description: string;
  genres: string[];
  engines: string[];
  valid: boolean;
}

export function ProjectsScreen() {
  const qc = useQueryClient();
  const { selectedProjectId, setSelectedProjectId } = useAppStore();
  const [name, setName] = useState("");
  const [engine, setEngine] = useState("unity");
  const [templateId, setTemplateId] = useState("open-world-survival");
  const [deleteTarget, setDeleteTarget] = useState<ProjectItem | null>(null);
  const [confirmName, setConfirmName] = useState("");
  const [gitMsg, setGitMsg] = useState("");

  const projectsQ = useQuery({
    queryKey: ["projects"],
    queryFn: () => apiFetch<ProjectItem[]>("/api/v1/projects"),
  });

  const templatesQ = useQuery({
    queryKey: ["templates"],
    queryFn: () => apiFetch<TemplateItem[]>("/api/v1/templates"),
  });

  const gitQ = useQuery({
    queryKey: ["git-status", selectedProjectId],
    enabled: Boolean(selectedProjectId),
    queryFn: () =>
      apiFetch<{ initialized: boolean; branch: string | null; changes: string[]; clean: boolean }>(
        `/api/v1/projects/${selectedProjectId}/git/status`
      ),
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch<ProjectItem>("/api/v1/projects", {
        method: "POST",
        body: JSON.stringify({ name, engine, template_id: templateId || null }),
      }),
    onSuccess: (created) => {
      setName("");
      setSelectedProjectId(created.id);
      void qc.invalidateQueries({ queryKey: ["projects"] });
    },
  });

  const deleteMut = useMutation({
    mutationFn: (p: { id: string; confirm_name: string }) =>
      apiFetch(`/api/v1/projects/${p.id}`, {
        method: "DELETE",
        body: JSON.stringify({ confirm_name: p.confirm_name, delete_files: false }),
      }),
    onSuccess: () => {
      setDeleteTarget(null);
      setConfirmName("");
      void qc.invalidateQueries({ queryKey: ["projects"] });
    },
  });

  const gitInitMut = useMutation({
    mutationFn: (pid: string) => apiFetch(`/api/v1/projects/${pid}/git/init`, { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["git-status", selectedProjectId] }),
  });

  const gitCommitMut = useMutation({
    mutationFn: (pid: string) =>
      apiFetch(`/api/v1/projects/${pid}/git/commit`, {
        method: "POST",
        body: JSON.stringify({ message: gitMsg }),
      }),
    onSuccess: () => {
      setGitMsg("");
      void qc.invalidateQueries({ queryKey: ["git-status", selectedProjectId] });
    },
  });

  return (
    <section aria-label="Projects Workspace">
      <h2 style={{ marginTop: 0 }}>Projects & Starter Templates</h2>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>New Project</h3>
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) createMut.mutate();
          }}
        >
          <label>
            <span className="muted" style={{ display: "block", fontSize: 12 }}>Project Name</span>
            <input
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Frostline Survival"
              aria-label="Project Name"
            />
          </label>
          <label>
            <span className="muted" style={{ display: "block", fontSize: 12 }}>Engine</span>
            <select className="select" value={engine} onChange={(e) => setEngine(e.target.value)} aria-label="Engine">
              <option value="unity">Unity 6</option>
              <option value="godot">Godot 4</option>
              <option value="blender">Blender</option>
              <option value="agnostic">Engine-Agnostic</option>
            </select>
          </label>
          <label>
            <span className="muted" style={{ display: "block", fontSize: 12 }}>Genre Template</span>
            <select
              className="select"
              value={templateId}
              onChange={(e) => setTemplateId(e.target.value)}
              aria-label="Genre Template"
            >
              <option value="">Empty Project</option>
              {(templatesQ.data || []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.genres.join(", ")})
                </option>
              ))}
            </select>
          </label>
          <button className="btn btn-primary" type="submit" disabled={!name.trim() || createMut.isPending}>
            {createMut.isPending ? "Creating..." : "Create Project"}
          </button>
        </form>
        {createMut.isError && <div className="badge badge-danger" style={{ marginTop: 8 }}>{(createMut.error as Error).message}</div>}
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Registered Projects</h3>
        <table className="table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Engine</th>
              <th>Template</th>
              <th>Workspace Path</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {(projectsQ.data || []).map((p) => (
              <tr key={p.id}>
                <td>
                  <strong>{p.name}</strong>
                </td>
                <td><span className="badge badge-neutral">{p.engine}</span></td>
                <td className="mono">{p.template_id || "—"}</td>
                <td className="mono">{p.root_path}</td>
                <td className="row">
                  <button className="btn" onClick={() => setSelectedProjectId(p.id)}>
                    {selectedProjectId === p.id ? "Selected" : "Select"}
                  </button>
                  <button
                    className="btn"
                    onClick={() => {
                      setDeleteTarget(p);
                      setConfirmName("");
                    }}
                  >
                    Archive
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {deleteTarget && (
        <div className="card" role="dialog" aria-label="Confirm Project Archive">
          <h3 style={{ marginTop: 0 }}>Type &ldquo;{deleteTarget.name}&rdquo; to confirm archive</h3>
          <div className="row">
            <input
              className="input"
              value={confirmName}
              onChange={(e) => setConfirmName(e.target.value)}
              placeholder={deleteTarget.name}
            />
            <button
              className="btn btn-danger"
              disabled={confirmName !== deleteTarget.name || deleteMut.isPending}
              onClick={() => deleteMut.mutate({ id: deleteTarget.id, confirm_name: confirmName })}
            >
              Confirm Archive
            </button>
            <button className="btn" onClick={() => setDeleteTarget(null)}>Cancel</button>
          </div>
        </div>
      )}

      {selectedProjectId && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Git Safety Status</h3>
          {gitQ.data ? (
            gitQ.data.initialized ? (
              <div style={{ display: "grid", gap: 8 }}>
                <div>Branch: <strong className="mono">{gitQ.data.branch || "HEAD"}</strong> | Clean: {gitQ.data.clean ? "Yes" : `${gitQ.data.changes.length} modified`}</div>
                <div className="row">
                  <input
                    className="input"
                    value={gitMsg}
                    onChange={(e) => setGitMsg(e.target.value)}
                    placeholder="Commit message..."
                    style={{ minWidth: 260 }}
                  />
                  <button
                    className="btn btn-primary"
                    disabled={!gitMsg.trim() || gitCommitMut.isPending}
                    onClick={() => gitCommitMut.mutate(selectedProjectId)}
                  >
                    Commit (Approval-Gated)
                  </button>
                </div>
                {gitCommitMut.isError && (
                  <div className="badge badge-warn">
                    {(gitCommitMut.error as Error).message} — Check Approvals queue if approval was requested.
                  </div>
                )}
              </div>
            ) : (
              <button className="btn" onClick={() => gitInitMut.mutate(selectedProjectId)}>
                Initialize Local Git Repository
              </button>
            )
          ) : (
            <div className="muted">Inspecting git repository...</div>
          )}
        </div>
      )}
    </section>
  );
}

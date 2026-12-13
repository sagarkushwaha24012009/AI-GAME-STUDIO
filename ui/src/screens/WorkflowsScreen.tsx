import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { useAppStore } from "../store/appStore";

const SAMPLE_DRAFT = JSON.stringify(
  {
    id: "wf_project_inspect",
    name: "Project Inspection DAG",
    version: 1,
    limits: { max_steps: 10, max_wall_clock_seconds: 120 },
    nodes: [
      { id: "list_root", type: "tool", tool: "fs.list", params: { rel_path: "." } },
      { id: "sys_check", type: "tool", tool: "system.resources", params: {} },
    ],
    edges: [{ from: "list_root", to: "sys_check" }],
  },
  null,
  2
);

export function WorkflowsScreen() {
  const qc = useQueryClient();
  const selectedProjectId = useAppStore((s) => s.selectedProjectId);
  const [draftText, setDraftText] = useState(SAMPLE_DRAFT);
  const [feedback, setFeedback] = useState<string>("");

  const workflowsQ = useQuery({
    queryKey: ["workflows"],
    queryFn: () => apiFetch<Array<{ id: string; name: string; published_version: number }>>("/api/v1/workflows"),
  });

  const validateMut = useMutation({
    mutationFn: () =>
      apiFetch<{ valid: boolean; issues: Array<{ rule_id: string; message: string }>; topo_order: string[] }>(
        "/api/v1/workflows/validate",
        { method: "POST", body: JSON.stringify({ draft: JSON.parse(draftText) }) }
      ),
    onSuccess: (res) => setFeedback(JSON.stringify(res, null, 2)),
  });

  const saveAndRunMut = useMutation({
    mutationFn: async () => {
      const parsed = JSON.parse(draftText) as { id: string; name: string };
      await apiFetch("/api/v1/workflows", {
        method: "POST",
        body: JSON.stringify({ id: parsed.id, name: parsed.name, project_id: selectedProjectId, draft: parsed }),
      }).catch(async () => {
        await apiFetch(`/api/v1/workflows/${parsed.id}`, {
          method: "PUT",
          body: JSON.stringify({ name: parsed.name, draft: parsed }),
        });
      });
      await apiFetch(`/api/v1/workflows/${parsed.id}/publish`, {
        method: "POST",
        body: JSON.stringify({ note: "UI run" }),
      });
      return apiFetch<{ id: string; state: string }>(`/api/v1/workflows/${parsed.id}/run`, {
        method: "POST",
        body: JSON.stringify({ project_id: selectedProjectId }),
      });
    },
    onSuccess: (job) => {
      setFeedback(`Submitted workflow job ${job.id} (${job.state})`);
      void qc.invalidateQueries({ queryKey: ["workflows"] });
      void qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });

  return (
    <section aria-label="Workflows">
      <h2 style={{ marginTop: 0 }}>DAG Workflows & 17-Rule Validator</h2>

      <div className="grid-2">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Workflow Draft (JSON)</h3>
          <textarea
            className="textarea mono"
            rows={14}
            style={{ width: "100%" }}
            value={draftText}
            onChange={(e) => setDraftText(e.target.value)}
            aria-label="Workflow Draft JSON"
          />
          <div className="row" style={{ marginTop: 10 }}>
            <button className="btn" onClick={() => validateMut.mutate()}>Validate 17 Rules</button>
            <button className="btn btn-primary" onClick={() => saveAndRunMut.mutate()}>
              Save, Publish & Run
            </button>
          </div>
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>Validation / Execution Output</h3>
          <pre className="mono" style={{ whiteSpace: "pre-wrap", margin: 0 }}>
            {feedback || "Run validation or execute workflow to inspect output."}
          </pre>
          <h4 style={{ marginBottom: 6 }}>Saved Workflows</h4>
          <ul>
            {(workflowsQ.data || []).map((w) => (
              <li key={w.id} className="mono">
                {w.name} ({w.id}) v{w.published_version}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}

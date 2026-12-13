import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";

interface ApprovalItem {
  id: string;
  actor: string;
  tool_name: string | null;
  tier: string;
  title: string;
  state: string;
  requested_at: string;
}

interface GrantItem {
  id: string;
  actor: string;
  tool: string;
  expires_at: string;
  active: boolean;
}

interface AuditItem {
  id: string;
  ts: string;
  actor: string;
  action: string;
  subject: string | null;
  hash: string;
}

export function ApprovalsScreen() {
  const qc = useQueryClient();

  const approvalsQ = useQuery({
    queryKey: ["approvals"],
    queryFn: () => apiFetch<ApprovalItem[]>("/api/v1/approvals"),
    refetchInterval: 3000,
  });

  const grantsQ = useQuery({
    queryKey: ["grants"],
    queryFn: () => apiFetch<GrantItem[]>("/api/v1/grants"),
  });

  const auditQ = useQuery({
    queryKey: ["audit"],
    queryFn: () => apiFetch<AuditItem[]>("/api/v1/audit?limit=40"),
  });

  const verifyMut = useMutation({
    mutationFn: () => apiFetch<{ ok: boolean; count: number; head_hash: string }>("/api/v1/audit/verify"),
  });

  const resolveMut = useMutation({
    mutationFn: (p: { id: string; decision: "approved" | "denied" }) =>
      apiFetch(`/api/v1/approvals/${p.id}/resolve`, {
        method: "POST",
        body: JSON.stringify({ decision: p.decision, grant_minutes: p.decision === "approved" ? 30 : 0 }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["approvals"] });
      void qc.invalidateQueries({ queryKey: ["grants"] });
      void qc.invalidateQueries({ queryKey: ["audit"] });
    },
  });

  const revokeMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/api/v1/grants/${id}/revoke`, { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["grants"] }),
  });

  return (
    <section aria-label="Permissions and Audit">
      <h2 style={{ marginTop: 0 }}>Approvals, Grants & Tamper-Evident Audit</h2>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Approval Queue</h3>
        <table className="table">
          <thead>
            <tr>
              <th>Title</th>
              <th>Actor</th>
              <th>Tool</th>
              <th>Tier</th>
              <th>State</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {(approvalsQ.data || []).map((a) => (
              <tr key={a.id}>
                <td>{a.title}</td>
                <td className="mono">{a.actor}</td>
                <td className="mono">{a.tool_name || "—"}</td>
                <td><span className="badge badge-warn">{a.tier}</span></td>
                <td><span className={a.state === "approved" ? "badge badge-ok" : a.state === "denied" ? "badge badge-danger" : "badge badge-neutral"}>{a.state}</span></td>
                <td className="row">
                  {a.state === "pending" && (
                    <>
                      <button
                        className="btn btn-primary"
                        onClick={() => resolveMut.mutate({ id: a.id, decision: "approved" })}
                      >
                        Approve (30m)
                      </button>
                      <button
                        className="btn"
                        onClick={() => resolveMut.mutate({ id: a.id, decision: "denied" })}
                      >
                        Deny
                      </button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="grid-2">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Active Temporary Grants</h3>
          <table className="table">
            <thead>
              <tr><th>Actor</th><th>Tool</th><th>Expires</th><th>Action</th></tr>
            </thead>
            <tbody>
              {(grantsQ.data || []).map((g) => (
                <tr key={g.id}>
                  <td className="mono">{g.actor}</td>
                  <td className="mono">{g.tool}</td>
                  <td className="mono">{g.expires_at.slice(0, 19)}</td>
                  <td><button className="btn" onClick={() => revokeMut.mutate(g.id)}>Revoke</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="card">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3 style={{ marginTop: 0 }}>Hash-Chained Audit Log</h3>
            <button className="btn" onClick={() => verifyMut.mutate()}>Verify Chain</button>
          </div>
          {verifyMut.data && (
            <div className={verifyMut.data.ok ? "badge badge-ok" : "badge badge-danger"} style={{ marginBottom: 8 }}>
              {verifyMut.data.ok ? `Chain intact (${verifyMut.data.count} entries)` : "Verification failed"}
            </div>
          )}
          <div style={{ maxHeight: 240, overflowY: "auto" }}>
            {(auditQ.data || []).map((e) => (
              <div key={e.id} className="mono" style={{ padding: "4px 0", borderBottom: "1px solid #f0f2f5" }}>
                [{e.action}] {e.actor} &rarr; {e.subject || "—"} ({e.hash.slice(0, 10)})
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

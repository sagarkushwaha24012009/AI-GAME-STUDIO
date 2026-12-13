import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  Activity,
  Bot,
  FolderGit2,
  GitBranch,
  LayoutDashboard,
  Settings,
  ShieldCheck,
} from "lucide-react";
import { apiFetch, bootstrapFromTauri, setEndpoint } from "./api/client";
import { subscribeEvents } from "./api/events";
import { AdminScreen } from "./screens/AdminScreen";
import { AgentsEnginesScreen } from "./screens/AgentsEnginesScreen";
import { ApprovalsScreen } from "./screens/ApprovalsScreen";
import { DashboardScreen } from "./screens/DashboardScreen";
import { JobsScreen } from "./screens/JobsScreen";
import { ProjectsScreen } from "./screens/ProjectsScreen";
import { WorkflowsScreen } from "./screens/WorkflowsScreen";
import { type NavTab, useAppStore } from "./store/appStore";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, staleTime: 2000 },
  },
});

const NAV_ITEMS: Array<{ id: NavTab; label: string; Icon: typeof LayoutDashboard }> = [
  { id: "dashboard", label: "Dashboard", Icon: LayoutDashboard },
  { id: "projects", label: "Projects", Icon: FolderGit2 },
  { id: "jobs", label: "Jobs", Icon: Activity },
  { id: "approvals", label: "Approvals & Audit", Icon: ShieldCheck },
  { id: "workflows", label: "Workflows", Icon: GitBranch },
  { id: "agents", label: "Agents & Engines", Icon: Bot },
  { id: "admin", label: "Catalogue & Backups", Icon: Settings },
];

export function App() {
  const { activeTab, setActiveTab, connected, setConnected, sseConnected, setSseConnected, pushEvent } =
    useAppStore();
  const [devUrl, setDevUrl] = useState("http://127.0.0.1:8000");
  const [devToken, setDevToken] = useState("");

  useEffect(() => {
    let stopSse: (() => void) | null = null;

    async function init() {
      const ep = await bootstrapFromTauri();
      if (ep) {
        try {
          await apiFetch("/api/v1/health/handshake");
          setConnected(true);
        } catch {
          setConnected(false);
        }
      }
      stopSse = subscribeEvents(0, pushEvent, setSseConnected);
    }

    void init();
    return () => {
      stopSse?.();
    };
  }, [pushEvent, setConnected, setSseConnected]);

  async function handleDevConnect(e: React.FormEvent) {
    e.preventDefault();
    setEndpoint({ baseUrl: devUrl, token: devToken });
    try {
      await apiFetch("/api/v1/health/handshake");
      setConnected(true);
      await queryClient.invalidateQueries();
    } catch {
      setConnected(false);
    }
  }

  return (
    <QueryClientProvider client={queryClient}>
      <div className="app-shell">
        <header className="topbar">
          <div className="row">
            <strong>Universal AI Game Studio</strong>
            <span className="badge badge-neutral">v0.1.0</span>
          </div>
          <div className="row">
            <span className={connected ? "badge badge-ok" : "badge badge-warn"} aria-live="polite">
              {connected ? "Sidecar Authenticated" : "Disconnected"}
            </span>
            <span className={sseConnected ? "badge badge-ok" : "badge badge-neutral"}>
              {sseConnected ? "Events Live" : "Events Idle"}
            </span>
          </div>
        </header>

        <nav className="sidebar" aria-label="Primary Navigation">
          {NAV_ITEMS.map(({ id, label, Icon }) => (
            <button
              key={id}
              className="nav-btn"
              aria-current={activeTab === id ? "page" : undefined}
              onClick={() => setActiveTab(id)}
            >
              <Icon size={16} aria-hidden="true" />
              <span>{label}</span>
            </button>
          ))}
        </nav>

        <main className="main-area" role="main">
          {!connected && (
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Connect to UAGS Sidecar</h3>
              <p className="muted" style={{ marginTop: 0 }}>
                Inside Tauri desktop shell this authenticates automatically via IPC. In standalone dev mode, enter the local loopback endpoint and per-launch Bearer token:
              </p>
              <form className="row" onSubmit={handleDevConnect}>
                <input
                  className="input mono"
                  value={devUrl}
                  onChange={(e) => setDevUrl(e.target.value)}
                  aria-label="Sidecar URL"
                />
                <input
                  className="input mono"
                  type="password"
                  value={devToken}
                  onChange={(e) => setDevToken(e.target.value)}
                  placeholder="Bearer Token"
                  aria-label="Bearer Token"
                />
                <button className="btn btn-primary" type="submit">Connect</button>
              </form>
            </div>
          )}

          {activeTab === "dashboard" && <DashboardScreen />}
          {activeTab === "projects" && <ProjectsScreen />}
          {activeTab === "jobs" && <JobsScreen />}
          {activeTab === "approvals" && <ApprovalsScreen />}
          {activeTab === "workflows" && <WorkflowsScreen />}
          {activeTab === "agents" && <AgentsEnginesScreen />}
          {activeTab === "admin" && <AdminScreen />}
        </main>
      </div>
    </QueryClientProvider>
  );
}

export default App;

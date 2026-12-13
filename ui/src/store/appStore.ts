import { create } from "zustand";
import type { StreamEvent } from "../api/events";

export type NavTab =
  | "dashboard"
  | "projects"
  | "jobs"
  | "approvals"
  | "workflows"
  | "agents"
  | "admin";

interface AppState {
  activeTab: NavTab;
  selectedProjectId: string | null;
  connected: boolean;
  sseConnected: boolean;
  recentEvents: StreamEvent[];
  setActiveTab: (tab: NavTab) => void;
  setSelectedProjectId: (id: string | null) => void;
  setConnected: (v: boolean) => void;
  setSseConnected: (v: boolean) => void;
  pushEvent: (evt: StreamEvent) => void;
}

export const useAppStore = create<AppState>((set) => ({
  activeTab: "dashboard",
  selectedProjectId: null,
  connected: false,
  sseConnected: false,
  recentEvents: [],
  setActiveTab: (activeTab) => set({ activeTab }),
  setSelectedProjectId: (selectedProjectId) => set({ selectedProjectId }),
  setConnected: (connected) => set({ connected }),
  setSseConnected: (sseConnected) => set({ sseConnected }),
  pushEvent: (evt) =>
    set((s) => ({
      recentEvents: [evt, ...s.recentEvents].slice(0, 100),
    })),
}));

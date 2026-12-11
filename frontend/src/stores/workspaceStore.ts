import { create } from "zustand";
import { persist } from "zustand/middleware";

export type WorkspaceTabKind = "file" | "issue" | "fix" | "session";

export interface WorkspaceTab {
  id: string;
  kind: WorkspaceTabKind;
  title: string;
  resourceId: string; // filePath for file, id for issue/fix/session
  pinned?: boolean;
  lineStart?: number;
  lineEnd?: number;
}

export interface RepoWorkspaceSnapshot {
  activeBranch: string;
  openTabs: WorkspaceTab[];
  activeTabId: string | null;
  recentlyClosedTabs: WorkspaceTab[];
  expandedFolders: string[];
  selectedFilePath: string | null;
  explorerVisible: boolean;
  agentPanelVisible: boolean;
  outputPanelVisible: boolean;
  outputPanelTab: "activity" | "tools" | "validation" | "problems";
  panelSizes: [number, number, number];
  activeAgentSessionId: string | null;
  selectedIssueId: string | null;
}

const DEFAULT_SNAPSHOT: RepoWorkspaceSnapshot = {
  activeBranch: "",
  openTabs: [],
  activeTabId: null,
  recentlyClosedTabs: [],
  expandedFolders: [],
  selectedFilePath: null,
  explorerVisible: true,
  agentPanelVisible: true,
  outputPanelVisible: false,
  outputPanelTab: "activity",
  panelSizes: [20, 52, 28],
  activeAgentSessionId: null,
  selectedIssueId: null,
};

interface WorkspaceStoreState {
  activeRepositoryId: string | null;
  byRepo: Record<string, RepoWorkspaceSnapshot>;

  setActiveRepository: (repoId: string, defaultBranch?: string) => void;
  getSnapshot: (repoId: string) => RepoWorkspaceSnapshot;
  updateRepoState: (repoId: string, patch: Partial<RepoWorkspaceSnapshot>) => void;
  resetRepoWorkspace: (repoId: string) => void;
  openTab: (repoId: string, tab: WorkspaceTab) => void;
  closeTab: (repoId: string, tabId: string) => void;
  closeOtherTabs: (repoId: string, tabId: string) => void;
  closeAllTabs: (repoId: string) => void;
  pinTab: (repoId: string, tabId: string) => void;
  reopenClosedTab: (repoId: string) => void;
  toggleFolder: (repoId: string, folderPath: string) => void;
  toggleExplorer: (repoId: string) => void;
  toggleAgentPanel: (repoId: string) => void;
  toggleOutputPanel: (repoId: string, tab?: RepoWorkspaceSnapshot["outputPanelTab"]) => void;
}

export const useWorkspaceStore = create<WorkspaceStoreState>()(
  persist(
    (set, get) => ({
      activeRepositoryId: null,
      byRepo: {},

      setActiveRepository: (repoId, defaultBranch) =>
        set((state) => {
          const existing = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          return {
            activeRepositoryId: repoId,
            byRepo: {
              ...state.byRepo,
              [repoId]: {
                ...existing,
                activeBranch: existing.activeBranch || defaultBranch || "main",
              },
            },
          };
        }),

      getSnapshot: (repoId) => get().byRepo[repoId] || DEFAULT_SNAPSHOT,

      updateRepoState: (repoId, patch) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: { ...cur, ...patch },
            },
          };
        }),

      resetRepoWorkspace: (repoId) =>
        set((state) => {
          const next = { ...state.byRepo };
          delete next[repoId];
          return {
            byRepo: next,
            activeRepositoryId: state.activeRepositoryId === repoId ? null : state.activeRepositoryId,
          };
        }),

      openTab: (repoId, tab) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          const existing = cur.openTabs.find((t) => t.id === tab.id);
          const nextTabs = existing
            ? cur.openTabs.map((t) => (t.id === tab.id ? { ...t, ...tab, pinned: t.pinned || tab.pinned } : t))
            : [...cur.openTabs, tab];
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: {
                ...cur,
                openTabs: nextTabs,
                activeTabId: tab.id,
                selectedFilePath: tab.kind === "file" ? tab.resourceId : cur.selectedFilePath,
              },
            },
          };
        }),

      closeTab: (repoId, tabId) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          const idx = cur.openTabs.findIndex((t) => t.id === tabId);
          if (idx === -1) return state;
          const closed = cur.openTabs[idx];
          const remaining = cur.openTabs.filter((t) => t.id !== tabId);
          let nextActive = cur.activeTabId;
          if (cur.activeTabId === tabId) {
            const nearest = remaining[idx] || remaining[idx - 1] || null;
            nextActive = nearest ? nearest.id : null;
          }
          const activeTabObj = remaining.find((t) => t.id === nextActive);
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: {
                ...cur,
                openTabs: remaining,
                activeTabId: nextActive,
                selectedFilePath:
                  activeTabObj?.kind === "file" ? activeTabObj.resourceId : null,
                recentlyClosedTabs: [closed, ...cur.recentlyClosedTabs].slice(0, 15),
              },
            },
          };
        }),

      closeOtherTabs: (repoId, tabId) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          const kept = cur.openTabs.filter((t) => t.id === tabId || t.pinned);
          const closed = cur.openTabs.filter((t) => t.id !== tabId && !t.pinned);
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: {
                ...cur,
                openTabs: kept,
                activeTabId: tabId,
                recentlyClosedTabs: [...closed, ...cur.recentlyClosedTabs].slice(0, 15),
              },
            },
          };
        }),

      closeAllTabs: (repoId) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: {
                ...cur,
                openTabs: [],
                activeTabId: null,
                selectedFilePath: null,
                recentlyClosedTabs: [...cur.openTabs, ...cur.recentlyClosedTabs].slice(0, 15),
              },
            },
          };
        }),

      pinTab: (repoId, tabId) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: {
                ...cur,
                openTabs: cur.openTabs.map((t) =>
                  t.id === tabId ? { ...t, pinned: !t.pinned } : t
                ),
              },
            },
          };
        }),

      reopenClosedTab: (repoId) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          if (cur.recentlyClosedTabs.length === 0) return state;
          const [last, ...rest] = cur.recentlyClosedTabs;
          const exists = cur.openTabs.some((t) => t.id === last.id);
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: {
                ...cur,
                openTabs: exists ? cur.openTabs : [...cur.openTabs, last],
                activeTabId: last.id,
                recentlyClosedTabs: rest,
              },
            },
          };
        }),

      toggleFolder: (repoId, folderPath) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          const has = cur.expandedFolders.includes(folderPath);
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: {
                ...cur,
                expandedFolders: has
                  ? cur.expandedFolders.filter((f) => f !== folderPath)
                  : [...cur.expandedFolders, folderPath],
              },
            },
          };
        }),

      toggleExplorer: (repoId) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: { ...cur, explorerVisible: !cur.explorerVisible },
            },
          };
        }),

      toggleAgentPanel: (repoId) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: { ...cur, agentPanelVisible: !cur.agentPanelVisible },
            },
          };
        }),

      toggleOutputPanel: (repoId, tab) =>
        set((state) => {
          const cur = state.byRepo[repoId] || { ...DEFAULT_SNAPSHOT };
          return {
            byRepo: {
              ...state.byRepo,
              [repoId]: {
                ...cur,
                outputPanelVisible: tab ? true : !cur.outputPanelVisible,
                outputPanelTab: tab || cur.outputPanelTab,
              },
            },
          };
        }),
    }),
    {
      name: "devfix-workspace-ui",
      // Persist only tab metadata & layout preferences (never source code, tokens, or sensitive agent data)
      partialize: (state) => ({
        activeRepositoryId: state.activeRepositoryId,
        byRepo: state.byRepo,
      }),
    }
  )
);

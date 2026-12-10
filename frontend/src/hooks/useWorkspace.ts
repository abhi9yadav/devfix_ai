import { useEffect } from "react";
import { useWorkspaceStore } from "@/stores/workspaceStore";

export function useWorkspace(repositoryId?: string, defaultBranch?: string) {
  const setActiveRepository = useWorkspaceStore((s) => s.setActiveRepository);
  const snapshot = useWorkspaceStore((s) =>
    repositoryId ? s.byRepo[repositoryId] : undefined
  );
  const openTab = useWorkspaceStore((s) => s.openTab);
  const closeTab = useWorkspaceStore((s) => s.closeTab);
  const closeOtherTabs = useWorkspaceStore((s) => s.closeOtherTabs);
  const closeAllTabs = useWorkspaceStore((s) => s.closeAllTabs);
  const pinTab = useWorkspaceStore((s) => s.pinTab);
  const reopenClosedTab = useWorkspaceStore((s) => s.reopenClosedTab);
  const toggleFolder = useWorkspaceStore((s) => s.toggleFolder);
  const toggleExplorer = useWorkspaceStore((s) => s.toggleExplorer);
  const toggleAgentPanel = useWorkspaceStore((s) => s.toggleAgentPanel);
  const toggleOutputPanel = useWorkspaceStore((s) => s.toggleOutputPanel);
  const updateRepoState = useWorkspaceStore((s) => s.updateRepoState);

  useEffect(() => {
    if (repositoryId) {
      setActiveRepository(repositoryId, defaultBranch);
    }
  }, [repositoryId, defaultBranch, setActiveRepository]);

  const activeTab =
    snapshot?.openTabs.find((t) => t.id === snapshot.activeTabId) || null;

  return {
    snapshot,
    activeTab,
    openTab: (tab: Parameters<typeof openTab>[1]) =>
      repositoryId && openTab(repositoryId, tab),
    closeTab: (tabId: string) => repositoryId && closeTab(repositoryId, tabId),
    closeOtherTabs: (tabId: string) =>
      repositoryId && closeOtherTabs(repositoryId, tabId),
    closeAllTabs: () => repositoryId && closeAllTabs(repositoryId),
    pinTab: (tabId: string) => repositoryId && pinTab(repositoryId, tabId),
    reopenClosedTab: () => repositoryId && reopenClosedTab(repositoryId),
    toggleFolder: (folder: string) =>
      repositoryId && toggleFolder(repositoryId, folder),
    toggleExplorer: () => repositoryId && toggleExplorer(repositoryId),
    toggleAgentPanel: () => repositoryId && toggleAgentPanel(repositoryId),
    toggleOutputPanel: (tab?: "activity" | "tools" | "validation" | "problems") =>
      repositoryId && toggleOutputPanel(repositoryId, tab),
    updateState: (patch: Parameters<typeof updateRepoState>[1]) =>
      repositoryId && updateRepoState(repositoryId, patch),
  };
}

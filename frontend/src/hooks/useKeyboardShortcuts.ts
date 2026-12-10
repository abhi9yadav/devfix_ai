import { useEffect } from "react";
import { useUIStore } from "@/stores/uiStore";
import { useWorkspaceStore } from "@/stores/workspaceStore";

export function useKeyboardShortcuts(options?: { onFocusFileSearch?: () => void }) {
  const setCommandPaletteOpen = useUIStore((s) => s.setCommandPaletteOpen);
  const activeModal = useUIStore((s) => s.activeModal);
  const closeModal = useUIStore((s) => s.closeModal);
  const activeDrawer = useUIStore((s) => s.activeDrawer);
  const closeDrawer = useUIStore((s) => s.closeDrawer);
  const commandPaletteOpen = useUIStore((s) => s.commandPaletteOpen);

  const activeRepositoryId = useWorkspaceStore((s) => s.activeRepositoryId);
  const toggleExplorer = useWorkspaceStore((s) => s.toggleExplorer);
  const toggleAgentPanel = useWorkspaceStore((s) => s.toggleAgentPanel);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const mod = e.ctrlKey || e.metaKey;
      const key = e.key.toLowerCase();

      if (mod && key === "k") {
        e.preventDefault();
        setCommandPaletteOpen(!commandPaletteOpen);
        return;
      }

      if (e.key === "Escape") {
        if (commandPaletteOpen) {
          setCommandPaletteOpen(false);
        } else if (activeModal) {
          closeModal();
        } else if (activeDrawer) {
          closeDrawer();
        }
        return;
      }

      if (mod && e.shiftKey && key === "e" && activeRepositoryId) {
        e.preventDefault();
        toggleExplorer(activeRepositoryId);
        return;
      }

      if (mod && e.shiftKey && key === "l" && activeRepositoryId) {
        e.preventDefault();
        toggleAgentPanel(activeRepositoryId);
        return;
      }

      if (mod && e.shiftKey && key === "f" && options?.onFocusFileSearch) {
        e.preventDefault();
        options.onFocusFileSearch();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    commandPaletteOpen,
    setCommandPaletteOpen,
    activeModal,
    closeModal,
    activeDrawer,
    closeDrawer,
    activeRepositoryId,
    toggleExplorer,
    toggleAgentPanel,
    options,
  ]);
}

import React, { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  Bot,
  Cpu,
  FolderGit2,
  GitPullRequest,
  History,
  LayoutDashboard,
  PanelLeft,
  RotateCcw,
  ScanSearch,
  Search,
  Settings,
} from "lucide-react";
import { useUIStore } from "@/stores/uiStore";
import { useWorkspaceStore } from "@/stores/workspaceStore";
import { useRepositories } from "@/hooks/useRepositories";

interface CommandItem {
  id: string;
  label: string;
  group: string;
  icon: React.ComponentType<{ className?: string }>;
  action: () => void;
}

export function CommandPalette() {
  const navigate = useNavigate();
  const open = useUIStore((s) => s.commandPaletteOpen);
  const setOpen = useUIStore((s) => s.setCommandPaletteOpen);
  const toggleSidebar = useUIStore((s) => s.toggleSidebar);
  const openModal = useUIStore((s) => s.openModal);

  const activeRepoId = useWorkspaceStore((s) => s.activeRepositoryId);
  const toggleAgentPanel = useWorkspaceStore((s) => s.toggleAgentPanel);
  const reopenClosedTab = useWorkspaceStore((s) => s.reopenClosedTab);

  const reposQuery = useRepositories();
  const [query, setQuery] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);

  useEffect(() => {
    if (open) {
      setQuery("");
      setSelectedIndex(0);
    }
  }, [open]);

  const commands = useMemo<CommandItem[]>(() => {
    const base: CommandItem[] = [
      {
        id: "nav-dashboard",
        label: "Go to Dashboard",
        group: "Navigation",
        icon: LayoutDashboard,
        action: () => navigate("/app/dashboard"),
      },
      {
        id: "nav-repos",
        label: "Open Repositories",
        group: "Navigation",
        icon: FolderGit2,
        action: () => navigate("/app/repositories"),
      },
      {
        id: "nav-issues",
        label: "Go to Issues",
        group: "Navigation",
        icon: AlertTriangle,
        action: () => navigate("/app/issues"),
      },
      {
        id: "nav-agents",
        label: "Go to Agent Sessions",
        group: "Navigation",
        icon: Bot,
        action: () => navigate("/app/agents"),
      },
      {
        id: "nav-prs",
        label: "Go to Pull Requests",
        group: "Navigation",
        icon: GitPullRequest,
        action: () => navigate("/app/pull-requests"),
      },
      {
        id: "nav-history",
        label: "Go to History",
        group: "Navigation",
        icon: History,
        action: () => navigate("/app/history"),
      },
      {
        id: "nav-ai",
        label: "Change AI Model / Provider Settings",
        group: "AI & Settings",
        icon: Cpu,
        action: () => navigate("/app/settings/ai-providers"),
      },
      {
        id: "nav-settings",
        label: "Open Settings",
        group: "AI & Settings",
        icon: Settings,
        action: () => navigate("/app/settings/profile"),
      },
      {
        id: "act-connect",
        label: "Connect GitHub Repository",
        group: "Actions",
        icon: FolderGit2,
        action: () => openModal({ type: "connect_repo" }),
      },
      {
        id: "act-sidebar",
        label: "Toggle Global Sidebar",
        group: "Workspace",
        icon: PanelLeft,
        action: () => toggleSidebar(),
      },
    ];

    if (activeRepoId) {
      base.push(
        {
          id: "ws-scan",
          label: "Scan Active Repository",
          group: "Workspace",
          icon: ScanSearch,
          action: () => openModal({ type: "start_scan", repositoryId: activeRepoId }),
        },
        {
          id: "ws-agent",
          label: "Toggle AI Agent Panel",
          group: "Workspace",
          icon: Bot,
          action: () => toggleAgentPanel(activeRepoId),
        },
        {
          id: "ws-reopen",
          label: "Reopen Closed Workspace Tab",
          group: "Workspace",
          icon: RotateCcw,
          action: () => reopenClosedTab(activeRepoId),
        }
      );
    }

    (reposQuery.data || []).forEach((repo) => {
      base.push({
        id: `repo-${repo.id}`,
        label: `Open Workspace: ${repo.full_name}`,
        group: "Repositories",
        icon: FolderGit2,
        action: () => navigate(`/app/repositories/${repo.id}/workspace`),
      });
    });

    const q = query.trim().toLowerCase();
    if (!q) return base;
    return base.filter(
      (c) => c.label.toLowerCase().includes(q) || c.group.toLowerCase().includes(q)
    );
  }, [
    query,
    navigate,
    openModal,
    toggleSidebar,
    activeRepoId,
    toggleAgentPanel,
    reopenClosedTab,
    reposQuery.data,
  ]);

  if (!open) return null;

  const runSelected = (item: CommandItem) => {
    setOpen(false);
    item.action();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 backdrop-blur-[2px] pt-20 px-4">
      <div
        className="fixed inset-0"
        onClick={() => setOpen(false)}
      />
      <div
        role="dialog"
        aria-label="Command palette"
        className="relative z-10 w-full max-w-lg overflow-hidden rounded-lg border border-subtle bg-panel text-ink-primary shadow-2xl"
      >
        <div className="flex items-center border-b border-subtle px-3">
          <Search className="h-4 w-4 text-ink-muted" />
          <input
            autoFocus
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIndex(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setSelectedIndex((i) => Math.min(commands.length - 1, i + 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setSelectedIndex((i) => Math.max(0, i - 1));
              } else if (e.key === "Enter" && commands[selectedIndex]) {
                e.preventDefault();
                runSelected(commands[selectedIndex]);
              }
            }}
            placeholder="Type a command or search repositories..."
            className="h-11 w-full bg-transparent px-3 text-sm text-ink-primary placeholder:text-ink-muted focus:outline-none"
          />
          <kbd className="rounded border border-subtle px-1.5 py-0.5 font-mono text-[10px] text-ink-muted">
            ESC
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-1.5">
          {commands.length === 0 ? (
            <p className="py-8 text-center text-xs text-ink-muted">
              No matching commands found.
            </p>
          ) : (
            commands.map((cmd, idx) => {
              const Icon = cmd.icon;
              return (
                <button
                  key={cmd.id}
                  type="button"
                  onClick={() => runSelected(cmd)}
                  className={`flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-xs transition-colors ${
                    idx === selectedIndex
                      ? "bg-primary/15 text-ink-primary"
                      : "text-ink-secondary hover:bg-hover hover:text-ink-primary"
                  }`}
                >
                  <span className="flex items-center gap-2.5 truncate">
                    <Icon className="h-3.5 w-3.5 shrink-0 text-primary" />
                    <span className="truncate">{cmd.label}</span>
                  </span>
                  <span className="ml-2 shrink-0 text-[10px] text-ink-muted">{cmd.group}</span>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}

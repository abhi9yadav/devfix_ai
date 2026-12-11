import React from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Bell,
  GitBranch,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Sparkles,
  Sun,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useUIStore } from "@/stores/uiStore";
import { useRepository } from "@/hooks/useRepositories";
import { agentService } from "@/services/agentService";
import { ModelSelector } from "@/components/providers/ModelSelector";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

function useBreadcrumbs() {
  const { pathname } = useLocation();
  const { repositoryId } = useParams<{ repositoryId?: string }>();
  const repoQuery = useRepository(repositoryId);

  if (pathname.startsWith("/app/dashboard")) return [{ label: "Overview" }];
  if (pathname === "/app/repositories") return [{ label: "Repositories" }];
  if (repositoryId) {
    const repoLabel = repoQuery.data?.full_name || "Repository";
    const items: Array<{ label: string; to?: string }> = [
      { label: "Repositories", to: "/app/repositories" },
      { label: repoLabel, to: `/app/repositories/${repositoryId}` },
    ];
    if (pathname.endsWith("/workspace")) items.push({ label: "Workspace" });
    if (pathname.endsWith("/issues")) items.push({ label: "Issues" });
    return items;
  }
  if (pathname.startsWith("/app/issues")) return [{ label: "Issues" }];
  if (pathname.startsWith("/app/agents")) return [{ label: "Agent Sessions" }];
  if (pathname.startsWith("/app/fixes")) return [{ label: "Fix Review" }];
  if (pathname.startsWith("/app/pull-requests")) return [{ label: "Pull Requests" }];
  if (pathname.startsWith("/app/history")) return [{ label: "History" }];
  if (pathname.startsWith("/app/settings")) return [{ label: "Settings" }];
  return [{ label: "DevFix AI" }];
}

export function AppHeader() {
  const { theme, setTheme, user, firebaseUser, isDemoUser } = useAuth();
  const { repositoryId } = useParams<{ repositoryId?: string }>();
  const repoQuery = useRepository(repositoryId);
  const breadcrumbs = useBreadcrumbs();

  const collapsed = useUIStore((s) => s.sidebarCollapsed);
  const toggleSidebar = useUIStore((s) => s.toggleSidebar);
  const setMobileOpen = useUIStore((s) => s.setMobileSidebarOpen);
  const setCommandPaletteOpen = useUIStore((s) => s.setCommandPaletteOpen);
  const openDrawer = useUIStore((s) => s.openDrawer);
  const openModal = useUIStore((s) => s.openModal);
  const notifications = useUIStore((s) => s.notifications);

  const sessionsQuery = useQuery({
    queryKey: ["agent-sessions"],
    queryFn: agentService.listSessions,
    refetchInterval: 8000,
  });

  const runningSession = (sessionsQuery.data || []).find((s) => s.status === "running");
  const unreadCount = notifications.filter((n) => !n.read).length;
  const displayName = user?.name || firebaseUser?.displayName || "Dev";
  const avatarUrl = user?.avatar || firebaseUser?.photoURL || "";

  return (
    <header className="flex h-[52px] shrink-0 items-center justify-between gap-3 border-b border-subtle bg-sidebar/80 px-3 lg:px-4">
      {/* Left: Toggle + Breadcrumbs */}
      <div className="flex min-w-0 items-center gap-2">
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          className="rounded-md p-1.5 text-ink-secondary hover:bg-hover hover:text-ink-primary lg:hidden"
          aria-label="Open navigation"
        >
          <Menu className="h-4 w-4" />
        </button>

        <button
          type="button"
          onClick={toggleSidebar}
          className="hidden rounded-md p-1.5 text-ink-secondary hover:bg-hover hover:text-ink-primary lg:inline-flex"
          title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          {collapsed ? (
            <PanelLeftOpen className="h-4 w-4" />
          ) : (
            <PanelLeftClose className="h-4 w-4" />
          )}
        </button>

        <nav className="flex min-w-0 items-center gap-1.5 text-xs" aria-label="Breadcrumb">
          {breadcrumbs.map((crumb, idx) => (
            <React.Fragment key={crumb.label}>
              {idx > 0 && <span className="text-ink-muted">/</span>}
              {crumb.to ? (
                <Link
                  to={crumb.to}
                  className="truncate text-ink-secondary hover:text-ink-primary"
                >
                  {crumb.label}
                </Link>
              ) : (
                <span className="truncate font-medium text-ink-primary">{crumb.label}</span>
              )}
            </React.Fragment>
          ))}
        </nav>

        {repositoryId && repoQuery.data?.default_branch && (
          <Badge variant="secondary" className="hidden sm:inline-flex font-mono text-[11px]">
            <GitBranch className="h-3 w-3" />
            {repoQuery.data.default_branch}
          </Badge>
        )}
      </div>

      {/* Center: Command Search Trigger */}
      <button
        type="button"
        onClick={() => setCommandPaletteOpen(true)}
        className="hidden md:flex h-8 w-full max-w-sm items-center justify-between rounded-md border border-subtle bg-panel px-3 text-xs text-ink-muted transition-colors hover:border-primary/40 hover:text-ink-secondary"
      >
        <span className="flex items-center gap-2 truncate">
          <Search className="h-3.5 w-3.5 shrink-0" />
          <span className="truncate">Search repositories, issues, files...</span>
        </span>
        <kbd className="rounded border border-subtle bg-elevated px-1.5 py-0.5 font-mono text-[10px]">
          Ctrl K
        </kbd>
      </button>

      {/* Right: Demo Mode Pill + AI Model Selector + Running Agent + Notifications + Theme + Avatar */}
      <div className="flex items-center gap-2">
        {isDemoUser && (
          <button
            type="button"
            onClick={() => openModal({ type: "upgrade_demo" })}
            className="hidden sm:inline-flex items-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] font-medium text-status-warning hover:bg-amber-500/20"
            title="Exploring isolated Demo Workspace — click to create a permanent account"
          >
            <Sparkles className="h-3 w-3" />
            <span>Demo Workspace</span>
          </button>
        )}

        {runningSession && (
          <Link
            to={`/app/agents/${runningSession.id}`}
            className="hidden sm:inline-flex items-center gap-1.5 rounded-md border border-primary/40 bg-primary/10 px-2.5 py-1 text-[11px] font-medium text-primary"
            title="View running agent session"
          >
            <Activity className="h-3 w-3 animate-pulse" />
            <span>{runningSession.current_agent}</span>
          </Link>
        )}

        <ModelSelector compact />

        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="relative h-8 w-8 text-ink-secondary hover:text-ink-primary"
          onClick={() => openDrawer({ type: "notifications" })}
          aria-label="Notifications"
          title="Notifications"
        >
          <Bell className="h-4 w-4" />
          {unreadCount > 0 && (
            <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-primary" />
          )}
        </Button>

        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="h-8 w-8 text-ink-secondary hover:text-ink-primary"
          onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          aria-label="Toggle theme"
          title="Toggle theme"
        >
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </Button>

        <Link
          to="/app/settings/profile"
          className="hidden sm:flex h-7 w-7 items-center justify-center rounded-full border border-subtle bg-primary/20 text-xs font-semibold text-primary overflow-hidden"
          title={displayName}
        >
          {avatarUrl ? (
            <img src={avatarUrl} alt={displayName} className="h-full w-full object-cover" />
          ) : (
            displayName.slice(0, 1).toUpperCase()
          )}
        </Link>
      </div>
    </header>
  );
}

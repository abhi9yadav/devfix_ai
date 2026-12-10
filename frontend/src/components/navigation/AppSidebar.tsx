import React, { useState } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  Bot,
  ChevronDown,
  Cpu,
  FolderGit2,
  GitPullRequest,
  Github,
  HelpCircle,
  History,
  LayoutDashboard,
  LogOut,
  Settings,
  Terminal,
  X,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useUIStore } from "@/stores/uiStore";
import { useGitHubStatus, useRepositories } from "@/hooks/useRepositories";
import { agentService } from "@/services/agentService";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

export function AppSidebar() {
  const { user, firebaseUser, logout } = useAuth();
  const navigate = useNavigate();
  const collapsed = useUIStore((s) => s.sidebarCollapsed);
  const mobileOpen = useUIStore((s) => s.mobileSidebarOpen);
  const setMobileOpen = useUIStore((s) => s.setMobileSidebarOpen);
  const openModal = useUIStore((s) => s.openModal);
  const [repoMenuOpen, setRepoMenuOpen] = useState(false);

  const reposQuery = useRepositories();
  const ghQuery = useGitHubStatus();
  const sessionsQuery = useQuery({
    queryKey: ["agent-sessions"],
    queryFn: agentService.listSessions,
    refetchInterval: 10000,
  });

  const openIssuesCount = (reposQuery.data || []).reduce(
    (acc, r) => acc + (r.open_issues_count || 0),
    0
  );
  const runningSessionsCount = (sessionsQuery.data || []).filter(
    (s) => s.status === "running"
  ).length;

  const displayName = user?.name || firebaseUser?.displayName || "Developer";
  const displayEmail = user?.email || firebaseUser?.email || "";
  const avatarUrl = user?.avatar || firebaseUser?.photoURL || "";

  const workspaceNav = [
    { to: "/app/dashboard", label: "Overview", icon: LayoutDashboard },
    { to: "/app/repositories", label: "Repositories", icon: FolderGit2 },
    {
      to: "/app/issues",
      label: "Issues",
      icon: AlertTriangle,
      badge: openIssuesCount > 0 ? openIssuesCount : undefined,
    },
    {
      to: "/app/agents",
      label: "Agent Sessions",
      icon: Terminal,
      badge: runningSessionsCount > 0 ? runningSessionsCount : undefined,
      badgeActive: runningSessionsCount > 0,
    },
    { to: "/app/pull-requests", label: "Pull Requests", icon: GitPullRequest },
    { to: "/app/history", label: "History", icon: History },
  ];

  const configNav = [
    { to: "/app/settings/ai-providers", label: "AI Providers", icon: Cpu },
    { to: "/app/settings/profile", label: "Settings", icon: Settings },
  ];

  const renderContent = (isMobile = false) => {
    const isCollapsed = collapsed && !isMobile;
    return (
      <div className="flex h-full flex-col justify-between overflow-hidden bg-sidebar text-ink-primary">
        <div className="flex min-h-0 flex-1 flex-col">
          {/* Top Brand + Workspace Selector */}
          <div className="flex h-[52px] shrink-0 items-center justify-between border-b border-subtle px-3">
            <Link
              to="/app/dashboard"
              onClick={() => isMobile && setMobileOpen(false)}
              className="flex items-center gap-2.5 min-w-0"
            >
              <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground">
                <Bot className="h-4 w-4" />
              </div>
              {!isCollapsed && (
                <span className="truncate text-sm font-semibold tracking-tight">
                  DevFix AI
                </span>
              )}
            </Link>
            {isMobile && (
              <button
                onClick={() => setMobileOpen(false)}
                className="rounded p-1 text-ink-secondary hover:text-ink-primary"
                aria-label="Close navigation"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>

          {/* Quick Workspace Switcher */}
          {!isCollapsed && (
            <div className="relative border-b border-subtle px-3 py-2">
              <button
                type="button"
                onClick={() => setRepoMenuOpen((v) => !v)}
                className="flex w-full items-center justify-between rounded-md border border-subtle bg-panel px-2.5 py-1.5 text-xs text-ink-secondary hover:bg-hover hover:text-ink-primary"
              >
                <span className="truncate">Switch workspace...</span>
                <ChevronDown className="h-3.5 w-3.5 shrink-0" />
              </button>
              {repoMenuOpen && (
                <>
                  <div
                    className="fixed inset-0 z-30"
                    onClick={() => setRepoMenuOpen(false)}
                  />
                  <div className="absolute left-3 right-3 z-40 mt-1 max-h-56 overflow-y-auto rounded-md border border-subtle bg-panel p-1 text-ink-primary shadow-2xl">
                    {(reposQuery.data || []).length === 0 ? (
                      <button
                        type="button"
                        onClick={() => {
                          setRepoMenuOpen(false);
                          openModal({ type: "connect_repo" });
                        }}
                        className="w-full rounded px-2 py-1.5 text-left text-xs text-primary hover:bg-hover"
                      >
                        + Connect a repository
                      </button>
                    ) : (
                      (reposQuery.data || []).slice(0, 6).map((repo) => (
                        <button
                          key={repo.id}
                          type="button"
                          onClick={() => {
                            setRepoMenuOpen(false);
                            if (isMobile) setMobileOpen(false);
                            navigate(`/app/repositories/${repo.id}/workspace`);
                          }}
                          className="flex w-full items-center justify-between rounded px-2 py-1.5 text-left text-xs hover:bg-hover"
                        >
                          <span className="truncate font-mono">{repo.full_name}</span>
                        </button>
                      ))
                    )}
                  </div>
                </>
              )}
            </div>
          )}

          {/* Navigation Groups */}
          <nav className="flex-1 overflow-y-auto px-2.5 py-3 space-y-5" aria-label="Main navigation">
            <div className="space-y-1">
              {!isCollapsed && (
                <p className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                  Workspace
                </p>
              )}
              {workspaceNav.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    title={isCollapsed ? item.label : undefined}
                    onClick={() => isMobile && setMobileOpen(false)}
                    className={({ isActive }) =>
                      cn(
                        "flex items-center justify-between rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors duration-150",
                        isActive
                          ? "bg-elevated text-ink-primary"
                          : "text-ink-secondary hover:bg-hover/60 hover:text-ink-primary"
                      )
                    }
                  >
                    <span className="flex items-center gap-2.5 min-w-0">
                      <Icon className="h-4 w-4 shrink-0" />
                      {!isCollapsed && <span className="truncate">{item.label}</span>}
                    </span>
                    {!isCollapsed && item.badge !== undefined && (
                      <span
                        className={cn(
                          "rounded px-1.5 py-0.5 font-mono text-[10px]",
                          item.badgeActive
                            ? "bg-primary/20 text-primary"
                            : "bg-elevated text-ink-secondary"
                        )}
                      >
                        {item.badge}
                      </span>
                    )}
                  </NavLink>
                );
              })}
            </div>

            <div className="space-y-1">
              {!isCollapsed && (
                <p className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                  Configuration
                </p>
              )}
              {configNav.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    title={isCollapsed ? item.label : undefined}
                    onClick={() => isMobile && setMobileOpen(false)}
                    className={({ isActive }) =>
                      cn(
                        "flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors duration-150",
                        isActive
                          ? "bg-elevated text-ink-primary"
                          : "text-ink-secondary hover:bg-hover/60 hover:text-ink-primary"
                      )
                    }
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    {!isCollapsed && <span className="truncate">{item.label}</span>}
                  </NavLink>
                );
              })}
            </div>
          </nav>
        </div>

        {/* Bottom Status + User Account */}
        <div className="shrink-0 border-t border-subtle p-2.5 space-y-2">
          {!isCollapsed ? (
            <div className="space-y-1.5 px-1.5 text-[11px] text-ink-secondary">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-status-success" />
                  <span>Systems operational</span>
                </span>
                <button
                  type="button"
                  onClick={() => openModal({ type: "shortcuts" })}
                  className="text-ink-muted hover:text-ink-primary"
                  title="Keyboard shortcuts"
                >
                  <HelpCircle className="h-3.5 w-3.5" />
                </button>
              </div>
              <Link
                to="/app/settings/github"
                onClick={() => isMobile && setMobileOpen(false)}
                className="flex items-center gap-1.5 text-[11px] text-ink-muted hover:text-ink-primary"
              >
                <Github
                  className={`h-3 w-3 ${
                    ghQuery.data?.connected
                      ? "text-status-success"
                      : ghQuery.data?.status === "revoked" || ghQuery.data?.status === "suspended"
                      ? "text-status-warning"
                      : ""
                  }`}
                />
                <span className="truncate">
                  {ghQuery.data?.connected
                    ? `GitHub App: @${ghQuery.data.github_username}`
                    : ghQuery.data?.status === "revoked" || ghQuery.data?.status === "suspended"
                    ? `GitHub App: ${ghQuery.data.status}`
                    : "GitHub: Read-only / Demo"}
                </span>
              </Link>
            </div>
          ) : (
            <div className="flex justify-center py-1" title="Systems operational">
              <Activity className="h-3.5 w-3.5 text-status-success" />
            </div>
          )}

          <div
            className={cn(
              "flex items-center gap-2 rounded-md border border-subtle bg-panel p-1.5",
              isCollapsed && "justify-center"
            )}
          >
            {avatarUrl ? (
              <img
                src={avatarUrl}
                alt={displayName}
                className="h-6 w-6 shrink-0 rounded-full object-cover"
              />
            ) : (
              <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/20 text-[11px] font-semibold text-primary">
                {displayName.slice(0, 1).toUpperCase()}
              </div>
            )}
            {!isCollapsed && (
              <>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium">{displayName}</p>
                  <p className="truncate text-[10px] text-ink-muted">{displayEmail}</p>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-6 w-6 text-ink-muted hover:text-status-error"
                  onClick={async () => {
                    await logout();
                    navigate("/");
                  }}
                  title="Sign out"
                  aria-label="Sign out"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </Button>
              </>
            )}
          </div>
        </div>
      </div>
    );
  };

  return (
    <>
      <aside
        className={cn(
          "hidden h-full shrink-0 border-r border-subtle transition-[width] duration-150 lg:block",
          collapsed ? "w-14" : "w-56"
        )}
      >
        {renderContent(false)}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-[2px]"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 h-full w-64 border-r border-subtle bg-sidebar">
            {renderContent(true)}
          </aside>
        </div>
      )}
    </>
  );
}

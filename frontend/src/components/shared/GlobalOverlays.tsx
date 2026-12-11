import React, { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertCircle,
  Bell,
  ExternalLink,
  Github,
  Loader2,
  Plus,
  RefreshCw,
  ScanSearch,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useUIStore } from "@/stores/uiStore";
import { useDisconnectRepository, useGitHubStatus } from "@/hooks/useRepositories";
import { repositoryService } from "@/services/repositoryService";
import { IssueDrawer } from "@/components/issues/IssueDrawer";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { formatRelativeDate } from "@/lib/utils";
import type { GitHubRepoSummary } from "@/types/api";

export function GlobalOverlays() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { isDemoUser, upgradeDemoAccount } = useAuth();
  const [upgradingProvider, setUpgradingProvider] = useState<"google" | "github" | null>(null);
  const [upgradeErr, setUpgradeErr] = useState<string | null>(null);

  const activeModal = useUIStore((s) => s.activeModal);
  const closeModal = useUIStore((s) => s.closeModal);
  const activeDrawer = useUIStore((s) => s.activeDrawer);
  const closeDrawer = useUIStore((s) => s.closeDrawer);
  const notifications = useUIStore((s) => s.notifications);
  const markAllRead = useUIStore((s) => s.markAllNotificationsRead);
  const clearNotifications = useUIStore((s) => s.clearNotifications);

  const ghStatus = useGitHubStatus();
  const disconnectRepo = useDisconnectRepository();

  // Connect repo state
  const [connectTab, setConnectTab] = useState<"url" | "github">("url");
  const [repoUrl, setRepoUrl] = useState("");
  const [connectErr, setConnectErr] = useState<string | null>(null);
  const [ghRepos, setGhRepos] = useState<GitHubRepoSummary[]>([]);
  const [loadingGhRepos, setLoadingGhRepos] = useState(false);

  // Start scan state
  const [scanScope, setScanScope] = useState(
    "Scan repository for bugs, security vulnerabilities, missing error handling, and reliability issues."
  );
  const [scanErr, setScanErr] = useState<string | null>(null);

  const connectMutation = useMutation({
    mutationFn: (payload: { repository_url?: string; is_demo?: boolean }) =>
      repositoryService.connect(payload),
    onSuccess: (repo) => {
      qc.invalidateQueries({ queryKey: ["repositories"] });
      qc.invalidateQueries({ queryKey: ["dashboard-stats"] });
      setConnectErr(null);
      setRepoUrl("");
      closeModal();
      toast.success(`Connected ${repo.full_name}`);
      navigate(`/app/repositories/${repo.id}/workspace`);
    },
    onError: (err) => {
      setConnectErr(err instanceof Error ? err.message : "Failed to connect repository");
    },
  });

  const scanMutation = useMutation({
    mutationFn: ({ repoId, req }: { repoId: string; req: string }) =>
      repositoryService.startScan(repoId, req),
    onSuccess: (scan) => {
      qc.invalidateQueries({ queryKey: ["repositories"] });
      qc.invalidateQueries({ queryKey: ["agent-sessions"] });
      setScanErr(null);
      closeModal();
      toast.success("Scan started");
      if (scan.session_id) navigate(`/app/agents/${scan.session_id}`);
    },
    onError: (err) => {
      setScanErr(err instanceof Error ? err.message : "Failed to start scan");
    },
  });

  const [linkingExisting, setLinkingExisting] = useState(false);

  const loadGitHubRepos = async (force = false) => {
    setConnectTab("github");
    if (!ghStatus.data?.connected || (ghRepos.length > 0 && !force)) return;
    setLoadingGhRepos(true);
    setConnectErr(null);
    try {
      const list = await repositoryService.listGitHubRepos();
      setGhRepos(list);
    } catch (err) {
      setConnectErr(err instanceof Error ? err.message : "Unable to load GitHub App repositories");
      qc.invalidateQueries({ queryKey: ["github-status"] });
    } finally {
      setLoadingGhRepos(false);
    }
  };

  useEffect(() => {
    if (activeModal?.type === "connect_repo") {
      const desired = activeModal.initialTab || "url";
      setConnectTab(desired);
      if (desired === "github" && ghStatus.data?.connected) {
        loadGitHubRepos(true);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeModal, ghStatus.data?.connected]);

  const launchGitHubAppInstall = async () => {
    setConnectErr(null);
    try {
      const res = await repositoryService.getGitHubConnectUrl("/app/repositories", "install");
      window.location.href = res.install_url || res.authorize_url;
    } catch (err) {
      setConnectErr(
        err instanceof Error ? err.message : "Unable to start GitHub App installation"
      );
    }
  };

  const handleLinkExisting = async () => {
    setConnectErr(null);
    setLinkingExisting(true);
    try {
      const res = await repositoryService.linkExistingInstallation("/app/repositories");
      if (res.linked) {
        await qc.invalidateQueries({ queryKey: ["github-status"] });
        const list = await repositoryService.listGitHubRepos();
        setGhRepos(list);
        toast.success("Existing GitHub App installation linked!");
      } else if (res.authorize_url || res.install_url) {
        window.location.href = res.authorize_url || res.install_url || "";
      }
    } catch (err) {
      setConnectErr(
        err instanceof Error ? err.message : "Unable to link existing GitHub App installation"
      );
    } finally {
      setLinkingExisting(false);
    }
  };

  return (
    <>
      {/* Centered Modals */}
      {activeModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-[2px] p-4">
          <div className="fixed inset-0" onClick={closeModal} />
          <div
            role="dialog"
            aria-modal="true"
            className="relative z-10 w-full max-w-lg rounded-lg border border-subtle bg-panel p-5 text-ink-primary shadow-2xl space-y-4"
          >
            {activeModal.type === "connect_repo" && (
              <>
                <div className="flex items-center justify-between">
                  <h2 className="text-base font-semibold">Connect Repository</h2>
                  <button
                    type="button"
                    onClick={closeModal}
                    className="rounded p-1 text-ink-secondary hover:bg-hover"
                    aria-label="Close modal"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>

                <div className="flex gap-1 border-b border-subtle pb-2">
                  <Button
                    size="sm"
                    variant={connectTab === "url" ? "default" : "ghost"}
                    onClick={() => setConnectTab("url")}
                  >
                    Public GitHub URL
                  </Button>
                  <Button
                    size="sm"
                    variant={connectTab === "github" ? "default" : "ghost"}
                    onClick={() => loadGitHubRepos(false)}
                  >
                    <Github className="h-3.5 w-3.5" />
                    <span>Your GitHub Repos</span>
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="ml-auto"
                    onClick={() => connectMutation.mutate({ is_demo: true })}
                    disabled={connectMutation.isPending}
                  >
                    <Sparkles className="h-3.5 w-3.5 text-primary" />
                    <span>Demo Repo</span>
                  </Button>
                </div>

                {connectErr && (
                  <div className="flex items-center gap-2 rounded-md border border-red-500/30 bg-red-500/10 p-2.5 text-xs text-status-error">
                    <AlertCircle className="h-4 w-4 shrink-0" />
                    <span>{connectErr}</span>
                  </div>
                )}

                {connectTab === "url" ? (
                  isDemoUser ? (
                    <div className="space-y-3 rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs">
                      <p className="text-status-warning">
                        Demo visitors explore the isolated bundled Demo Repository (`sample-buggy-app`). Create a permanent account to import arbitrary GitHub repositories or connect GitHub.
                      </p>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          onClick={() => connectMutation.mutate({ is_demo: true })}
                          disabled={connectMutation.isPending}
                        >
                          <Sparkles className="h-3.5 w-3.5" />
                          <span>Open Demo Repository</span>
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => useUIStore.getState().openModal({ type: "upgrade_demo" })}
                        >
                          <span>Create Permanent Account</span>
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (!repoUrl.trim()) return;
                        connectMutation.mutate({ repository_url: repoUrl.trim() });
                      }}
                      className="space-y-3"
                    >
                      <div className="space-y-1.5">
                        <label className="text-xs font-medium text-ink-secondary">
                          GitHub Repository URL
                        </label>
                        <Input
                          autoFocus
                          placeholder="https://github.com/owner/repository"
                          value={repoUrl}
                          onChange={(e) => setRepoUrl(e.target.value)}
                          className="font-mono text-xs"
                        />
                      </div>
                      <div className="flex justify-end gap-2">
                        <Button type="button" variant="ghost" size="sm" onClick={closeModal}>
                          Cancel
                        </Button>
                        <Button
                          type="submit"
                          size="sm"
                          disabled={!repoUrl.trim() || connectMutation.isPending}
                        >
                          {connectMutation.isPending ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Plus className="h-3.5 w-3.5" />
                          )}
                          <span>Import Repository</span>
                        </Button>
                      </div>
                    </form>
                  )
                ) : (
                  <div className="space-y-2.5">
                    {!ghStatus.data?.connected ? (
                      <div className="py-5 text-center text-xs text-ink-secondary space-y-2.5">
                        {ghStatus.data?.status === "revoked" ||
                        ghStatus.data?.status === "suspended" ? (
                          <div className="rounded-md border border-amber-500/30 bg-amber-500/10 p-2.5 text-left text-status-warning">
                            GitHub App installation is <strong>{ghStatus.data.status}</strong>.
                            Reconnect the DevFix GitHub App to select repositories and create PRs.
                          </div>
                        ) : (
                          <p>
                            Install the DevFix GitHub App and select which repositories to authorize.
                            Public URLs can still be analyzed read-only without installing.
                          </p>
                        )}
                        <div className="flex flex-wrap items-center justify-center gap-2">
                          <Button
                            size="sm"
                            disabled={!ghStatus.data?.app_configured}
                            onClick={launchGitHubAppInstall}
                          >
                            <Github className="h-3.5 w-3.5" />
                            <span>
                              {ghStatus.data?.status === "revoked" ||
                              ghStatus.data?.status === "suspended"
                                ? "Reconnect GitHub App"
                                : "Install GitHub App"}
                            </span>
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={!ghStatus.data?.app_configured || linkingExisting}
                            onClick={handleLinkExisting}
                          >
                            {linkingExisting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                            <span>Already Installed? Link Existing</span>
                          </Button>
                        </div>
                        {!ghStatus.data?.app_configured && (
                          <p className="text-[11px] text-status-warning">
                            {ghStatus.data?.config_error ||
                              "Configure GITHUB_APP_ID, GITHUB_APP_SLUG, and GITHUB_APP_PRIVATE_KEY on the backend."}
                          </p>
                        )}
                      </div>
                    ) : (
                      <>
                        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-subtle bg-app px-2.5 py-2 text-[11px]">
                          <div className="flex items-center gap-1.5">
                            <Github className="h-3.5 w-3.5 text-status-success" />
                            <span className="font-medium">@{ghStatus.data.github_username}</span>
                            <Badge variant="outline" className="text-[10px]">
                              {ghStatus.data.repository_selection === "all"
                                ? "All repos"
                                : "Selected repos"}
                            </Badge>
                          </div>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => loadGitHubRepos(true)}
                              className="inline-flex items-center gap-1 text-ink-secondary hover:text-ink-primary"
                            >
                              <RefreshCw
                                className={`h-3 w-3 ${loadingGhRepos ? "animate-spin" : ""}`}
                              />
                              <span>Refresh</span>
                            </button>
                            {ghStatus.data.manage_url && (
                              <a
                                href={ghStatus.data.manage_url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 text-primary hover:underline"
                              >
                                <span>Manage on GitHub</span>
                                <ExternalLink className="h-3 w-3" />
                              </a>
                            )}
                          </div>
                        </div>

                        <div className="max-h-60 overflow-y-auto space-y-1.5">
                          {loadingGhRepos ? (
                            <div className="flex justify-center py-8">
                              <Loader2 className="h-5 w-5 animate-spin text-primary" />
                            </div>
                          ) : ghRepos.length === 0 ? (
                            <p className="py-6 text-center text-xs text-ink-muted">
                              No repositories were selected in this GitHub App installation yet.
                            </p>
                          ) : (
                            ghRepos.map((r) => (
                              <div
                                key={r.github_repository_id}
                                className="flex items-center justify-between rounded border border-subtle p-2.5 text-xs"
                              >
                                <div className="min-w-0 pr-2">
                                  <div className="flex items-center gap-1.5">
                                    <p className="truncate font-mono font-medium">{r.full_name}</p>
                                    {r.private && (
                                      <Badge variant="secondary" className="text-[10px]">
                                        Private
                                      </Badge>
                                    )}
                                  </div>
                                  <p className="text-[11px] text-ink-muted">
                                    {r.language || "Unknown"} • {r.default_branch}
                                  </p>
                                </div>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() =>
                                    connectMutation.mutate({ repository_url: r.repository_url })
                                  }
                                  disabled={connectMutation.isPending}
                                >
                                  Connect
                                </Button>
                              </div>
                            ))
                          )}
                        </div>
                      </>
                    )}
                  </div>
                )}
              </>
            )}

            {activeModal.type === "start_scan" && (
              <>
                <div className="flex items-center justify-between">
                  <h2 className="text-base font-semibold">Start Repository Scan</h2>
                  <button
                    type="button"
                    onClick={closeModal}
                    className="rounded p-1 text-ink-secondary hover:bg-hover"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
                {activeModal.repositoryName && (
                  <p className="font-mono text-xs text-ink-secondary">
                    Target: {activeModal.repositoryName}
                  </p>
                )}
                {scanErr && (
                  <div className="rounded border border-red-500/30 bg-red-500/10 p-2.5 text-xs text-status-error">
                    {scanErr}
                  </div>
                )}
                <textarea
                  rows={3}
                  autoFocus
                  value={scanScope}
                  onChange={(e) => setScanScope(e.target.value)}
                  className="w-full rounded-md border border-subtle bg-app p-2.5 text-xs text-ink-primary focus:outline-none focus:ring-2 focus:ring-ring"
                />
                <div className="flex justify-end gap-2">
                  <Button variant="ghost" size="sm" onClick={closeModal}>
                    Cancel
                  </Button>
                  <Button
                    size="sm"
                    disabled={scanMutation.isPending}
                    onClick={() =>
                      scanMutation.mutate({
                        repoId: activeModal.repositoryId,
                        req: scanScope,
                      })
                    }
                  >
                    {scanMutation.isPending ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <ScanSearch className="h-3.5 w-3.5" />
                    )}
                    <span>Start Scan</span>
                  </Button>
                </div>
              </>
            )}

            {activeModal.type === "disconnect_repo" && (
              <>
                <h2 className="text-base font-semibold">Disconnect Repository</h2>
                <p className="text-xs text-ink-secondary">
                  Remove <span className="font-mono text-ink-primary">{activeModal.repositoryName}</span>{" "}
                  and its scan history from DevFix AI? Your GitHub repository itself is not modified.
                </p>
                <div className="flex justify-end gap-2">
                  <Button variant="ghost" size="sm" onClick={closeModal}>
                    Cancel
                  </Button>
                  <Button
                    variant="destructive"
                    size="sm"
                    disabled={disconnectRepo.isPending}
                    onClick={() => {
                      disconnectRepo.mutate(activeModal.repositoryId, {
                        onSuccess: () => closeModal(),
                      });
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    <span>Disconnect</span>
                  </Button>
                </div>
              </>
            )}

            {activeModal.type === "shortcuts" && (
              <>
                <div className="flex items-center justify-between">
                  <h2 className="text-base font-semibold">Keyboard Shortcuts</h2>
                  <button type="button" onClick={closeModal} className="rounded p-1 hover:bg-hover">
                    <X className="h-4 w-4" />
                  </button>
                </div>
                <div className="space-y-2 text-xs">
                  {[
                    ["Ctrl / Cmd + K", "Open global command palette"],
                    ["Ctrl + Shift + E", "Toggle file explorer in workspace"],
                    ["Ctrl + Shift + L", "Toggle AI agent panel in workspace"],
                    ["Ctrl + Shift + F", "Focus repository file search"],
                    ["Escape", "Close active modal, drawer, or palette"],
                  ].map(([keys, desc]) => (
                    <div key={keys} className="flex items-center justify-between py-1">
                      <span className="text-ink-secondary">{desc}</span>
                      <kbd className="rounded border border-subtle bg-elevated px-2 py-0.5 font-mono text-[11px]">
                        {keys}
                      </kbd>
                    </div>
                  ))}
                </div>
              </>
            )}

            {activeModal.type === "upgrade_demo" && (
              <>
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Sparkles className="h-4 w-4 text-primary" />
                    <h2 className="text-base font-semibold">Upgrade Demo Account</h2>
                  </div>
                  <button type="button" onClick={closeModal} className="rounded p-1 hover:bg-hover">
                    <X className="h-4 w-4" />
                  </button>
                </div>
                <p className="text-xs text-ink-secondary leading-relaxed">
                  Link a Google or GitHub account to convert this temporary Demo Workspace into a permanent account while keeping your scans, detected issues, and fixes. Permanent accounts can connect personal GitHub repositories, configure encrypted BYOK keys, and create real Pull Requests.
                </p>
                {upgradeErr && (
                  <div className="rounded border border-red-500/30 bg-red-500/10 p-2.5 text-xs text-status-error">
                    {upgradeErr}
                  </div>
                )}
                <div className="space-y-2 pt-1">
                  <Button
                    className="w-full"
                    disabled={upgradingProvider !== null}
                    onClick={async () => {
                      setUpgradeErr(null);
                      setUpgradingProvider("google");
                      try {
                        await upgradeDemoAccount("google");
                        toast.success("Demo account upgraded! Your history has been preserved.");
                        closeModal();
                      } catch (err) {
                        setUpgradeErr(err instanceof Error ? err.message : "Upgrade failed");
                      } finally {
                        setUpgradingProvider(null);
                      }
                    }}
                  >
                    {upgradingProvider === "google" && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                    <span>Upgrade with Google</span>
                  </Button>
                  <Button
                    className="w-full"
                    variant="outline"
                    disabled={upgradingProvider !== null}
                    onClick={async () => {
                      setUpgradeErr(null);
                      setUpgradingProvider("github");
                      try {
                        await upgradeDemoAccount("github");
                        toast.success("Demo account upgraded! Your history has been preserved.");
                        closeModal();
                      } catch (err) {
                        setUpgradeErr(err instanceof Error ? err.message : "Upgrade failed");
                      } finally {
                        setUpgradingProvider(null);
                      }
                    }}
                  >
                    {upgradingProvider === "github" ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Github className="h-3.5 w-3.5" />
                    )}
                    <span>Upgrade with GitHub</span>
                  </Button>
                </div>
              </>
            )}
          </div>
        </div>
      )}

      {/* Right-Side Drawers */}
      {activeDrawer && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-[2px]">
          <div className="fixed inset-0" onClick={closeDrawer} />
          <div
            role="dialog"
            aria-modal="true"
            className="relative z-10 h-full w-full sm:w-[440px] border-l border-subtle bg-panel text-ink-primary shadow-2xl"
          >
            {activeDrawer.type === "issue" && (
              <IssueDrawer issueId={activeDrawer.issueId} />
            )}

            {activeDrawer.type === "notifications" && (
              <div className="flex h-full flex-col">
                <div className="flex items-center justify-between border-b border-subtle px-4 py-3">
                  <div className="flex items-center gap-2 text-sm font-semibold">
                    <Bell className="h-4 w-4 text-primary" />
                    <span>Notifications</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={markAllRead}
                      className="text-xs text-primary hover:underline"
                    >
                      Mark all read
                    </button>
                    <button
                      type="button"
                      onClick={clearNotifications}
                      className="text-xs text-ink-muted hover:text-ink-primary"
                    >
                      Clear
                    </button>
                    <button
                      type="button"
                      onClick={closeDrawer}
                      className="rounded p-1 hover:bg-hover"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                </div>
                <div className="flex-1 overflow-y-auto divide-y divide-subtle p-3">
                  {notifications.length === 0 ? (
                    <p className="py-12 text-center text-xs text-ink-muted">
                      No notifications yet.
                    </p>
                  ) : (
                    notifications.map((n) => (
                      <div key={n.id} className="py-3 space-y-1 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold">{n.title}</span>
                          <Badge
                            variant={
                              n.level === "error"
                                ? "destructive"
                                : n.level === "warning"
                                ? "warning"
                                : n.level === "success"
                                ? "success"
                                : "info"
                            }
                          >
                            {n.level}
                          </Badge>
                        </div>
                        <p className="text-ink-secondary">{n.description}</p>
                        <div className="flex items-center justify-between text-[11px] text-ink-muted">
                          <span>{formatRelativeDate(n.timestamp)}</span>
                          {n.link && (
                            <Link
                              to={n.link}
                              onClick={closeDrawer}
                              className="text-primary hover:underline"
                            >
                              Open →
                            </Link>
                          )}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}

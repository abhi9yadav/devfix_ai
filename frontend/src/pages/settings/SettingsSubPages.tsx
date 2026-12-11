import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Github,
  Loader2,
  RefreshCw,
  Save,
  Trash2,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useUIStore } from "@/stores/uiStore";
import { useGitHubStatus } from "@/hooks/useRepositories";
import { apiRequest } from "@/services/apiClient";
import {
  describeGitHubCallbackError,
  repositoryService,
} from "@/services/repositoryService";
import type { User } from "@/types/api";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

export function ProfileSettingsPage() {
  const { user, isDemoUser, upgradeDemoAccount, refreshUser } = useAuth();
  const [name, setName] = useState(user?.name || "");
  const [upgrading, setUpgrading] = useState<"google" | "github" | null>(null);
  const [upgradeErr, setUpgradeErr] = useState<string | null>(null);

  useEffect(() => {
    if (user) setName(user.name);
  }, [user]);

  const updateMutation = useMutation({
    mutationFn: () =>
      apiRequest<User>("/users/me", {
        method: "PATCH",
        body: JSON.stringify({ name }),
      }),
    onSuccess: async () => {
      await refreshUser();
      toast.success("Profile updated");
    },
  });

  return (
    <div className="space-y-4">
      {isDemoUser && (
        <Card className="border-primary/40 bg-primary/5">
          <CardHeader>
            <CardTitle>Upgrade Demo Workspace to Permanent Account</CardTitle>
            <CardDescription>
              Link Google or GitHub to keep your demo scans, detected issues, and fixes while unlocking GitHub App repository connections, BYOK API keys, and real Pull Requests.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {upgradeErr && (
              <div className="rounded border border-red-500/30 bg-red-500/10 p-2.5 text-xs text-status-error">
                {upgradeErr}
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                disabled={upgrading !== null}
                onClick={async () => {
                  setUpgradeErr(null);
                  setUpgrading("google");
                  try {
                    await upgradeDemoAccount("google");
                    toast.success("Upgraded to permanent account! Demo history preserved.");
                  } catch (err) {
                    setUpgradeErr(err instanceof Error ? err.message : "Upgrade failed");
                  } finally {
                    setUpgrading(null);
                  }
                }}
              >
                {upgrading === "google" && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>Upgrade with Google</span>
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={upgrading !== null}
                onClick={async () => {
                  setUpgradeErr(null);
                  setUpgrading("github");
                  try {
                    await upgradeDemoAccount("github");
                    toast.success("Upgraded to permanent account! Demo history preserved.");
                  } catch (err) {
                    setUpgradeErr(err instanceof Error ? err.message : "Upgrade failed");
                  } finally {
                    setUpgrading(null);
                  }
                }}
              >
                {upgrading === "github" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Github className="h-3.5 w-3.5" />
                )}
                <span>Upgrade with GitHub</span>
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      <Card className="border-subtle bg-panel">
        <CardHeader>
          <CardTitle>Profile</CardTitle>
          <CardDescription>Manage your account display name and identity</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="text-xs font-medium">Display Name</label>
              <Input value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium">Email</label>
              <Input value={user?.email || (isDemoUser ? "Temporary demo visitor" : "")} disabled />
            </div>
          </div>
          <Button size="sm" onClick={() => updateMutation.mutate()} disabled={updateMutation.isPending}>
            {updateMutation.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
            <span>Save Profile</span>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}

export function GitHubSettingsPage() {
  const { isDemoUser } = useAuth();
  const openModal = useUIStore((s) => s.openModal);
  const ghStatus = useGitHubStatus();
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [callbackError, setCallbackError] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);

  useEffect(() => {
    const ghResult = searchParams.get("github");
    const ghError = searchParams.get("github_error");
    if (ghResult === "connected") {
      toast.success("GitHub App connected and installation verified");
      qc.invalidateQueries({ queryKey: ["github-status"] });
      setSearchParams({}, { replace: true });
    } else if (ghError) {
      const msg = describeGitHubCallbackError(ghError);
      setCallbackError(msg);
      toast.error(msg || "GitHub App connection failed");
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams, qc]);

  const disconnectMutation = useMutation({
    mutationFn: repositoryService.disconnectGitHub,
    onSuccess: () => {
      ghStatus.refetch();
      toast.success("GitHub App disconnected");
    },
  });

  const refreshMutation = useMutation({
    mutationFn: repositoryService.refreshGitHubConnection,
    onSuccess: (statusData) => {
      qc.invalidateQueries({ queryKey: ["github-status"] });
      if (statusData.connected) {
        toast.success("GitHub App installation verified");
      } else {
        toast.warning(`GitHub App status: ${statusData.status}`);
      }
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Refresh failed"),
  });

  const [linkingExisting, setLinkingExisting] = useState(false);

  const handleConnect = async () => {
    setCallbackError(null);
    setConnecting(true);
    try {
      const res = await repositoryService.getGitHubConnectUrl("/app/repositories", "install");
      window.location.href = res.install_url || res.authorize_url;
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to initiate GitHub App install";
      setCallbackError(msg);
      toast.error(msg);
      setConnecting(false);
    }
  };

  const handleLinkExisting = async () => {
    setCallbackError(null);
    setLinkingExisting(true);
    try {
      const res = await repositoryService.linkExistingInstallation("/app/repositories");
      if (res.linked) {
        await qc.invalidateQueries({ queryKey: ["github-status"] });
        await qc.invalidateQueries({ queryKey: ["repositories"] });
        toast.success("Existing GitHub App installation linked!");
      } else if (res.authorize_url || res.install_url) {
        window.location.href = res.authorize_url || res.install_url || "";
      }
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to link existing GitHub App installation";
      setCallbackError(msg);
      toast.error(msg);
    } finally {
      setLinkingExisting(false);
    }
  };

  const status = ghStatus.data;
  const isRevokedOrSuspended = status?.status === "revoked" || status?.status === "suspended";

  return (
    <Card className="border-subtle bg-panel">
      <CardHeader>
        <CardTitle>GitHub App Integration</CardTitle>
        <CardDescription>
          Independent from Firebase login. Short-lived GitHub installation tokens are minted on the
          backend for authorized repositories and never exposed to the browser.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {callbackError && (
          <div className="flex items-start gap-2 rounded-md border border-red-500/30 bg-red-500/10 p-3 text-xs text-status-error">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{callbackError}</span>
          </div>
        )}

        {isRevokedOrSuspended && (
          <div className="flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-status-warning">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              {status?.error_message ||
                `GitHub App installation is ${status?.status}. Reconnect to restore write/PR access.`}
            </span>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-4 rounded-md border border-subtle bg-app p-4">
          <div className="flex items-start gap-3">
            <Github className="mt-0.5 h-5 w-5 text-ink-secondary" />
            <div className="space-y-1">
              {status?.connected ? (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium">@{status.github_username}</span>
                  <Badge variant="success">GitHub App Connected</Badge>
                  {status.installation_id && (
                    <Badge variant="outline" className="font-mono text-[10px]">
                      ID: {status.installation_id}
                    </Badge>
                  )}
                </div>
              ) : isRevokedOrSuspended ? (
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium">@{status?.github_username || "GitHub"}</span>
                  <Badge variant="warning">{status?.status}</Badge>
                </div>
              ) : (
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium">Not connected</span>
                  <Badge variant="outline">Public / Demo read-only</Badge>
                </div>
              )}

              <p className="text-xs text-ink-muted">
                Repository access:{" "}
                {status?.connected
                  ? status.repository_selection === "all"
                    ? "All repositories on account"
                    : "Selected repositories"
                  : "Public repository analysis only"}
              </p>

              {status?.scopes && status.scopes.length > 0 && (
                <div className="flex flex-wrap gap-1 pt-1">
                  {status.scopes.map((s) => (
                    <Badge key={s} variant="secondary" className="font-mono text-[10px]">
                      {s}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {status?.installation_id && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => refreshMutation.mutate()}
                disabled={refreshMutation.isPending}
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${refreshMutation.isPending ? "animate-spin" : ""}`}
                />
                <span>Refresh</span>
              </Button>
            )}

            {status?.connected && status.manage_url && (
              <a href={status.manage_url} target="_blank" rel="noreferrer">
                <Button size="sm" variant="outline">
                  <span>Select Repositories</span>
                  <ExternalLink className="h-3.5 w-3.5" />
                </Button>
              </a>
            )}

            {status?.connected ? (
              <Button
                size="sm"
                variant="outline"
                onClick={() => disconnectMutation.mutate()}
                disabled={disconnectMutation.isPending}
              >
                Disconnect
              </Button>
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                {isDemoUser ? (
                  <Button size="sm" onClick={() => openModal({ type: "upgrade_demo" })}>
                    <Github className="h-3.5 w-3.5" />
                    <span>Create Account to Connect GitHub</span>
                  </Button>
                ) : (
                  <>
                    <Button
                      size="sm"
                      disabled={!status?.app_configured || connecting}
                      onClick={handleConnect}
                    >
                      {connecting ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Github className="h-3.5 w-3.5" />
                      )}
                      <span>{isRevokedOrSuspended ? "Reconnect GitHub App" : "Install GitHub App"}</span>
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={!status?.app_configured || linkingExisting}
                      onClick={handleLinkExisting}
                    >
                      {linkingExisting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      <span>Already Installed? Link Existing</span>
                    </Button>
                  </>
                )}
              </div>
            )}
          </div>
        </div>

        {!status?.app_configured && (
          <div className="rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-status-warning">
            {status?.config_error || (
              <>
                Backend environment variables <code>GITHUB_APP_ID</code>,{" "}
                <code>GITHUB_APP_SLUG</code>, and <code>GITHUB_APP_PRIVATE_KEY</code> are required
                to enable GitHub App installations.
              </>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export function AppearanceSettingsPage() {
  const { theme, setTheme } = useAuth();
  return (
    <Card className="border-subtle bg-panel">
      <CardHeader>
        <CardTitle>Appearance</CardTitle>
        <CardDescription>Switch between Dark-first IDE theme and Light theme</CardDescription>
      </CardHeader>
      <CardContent className="flex items-center gap-3">
        <Button
          size="sm"
          variant={theme === "dark" ? "default" : "outline"}
          onClick={() => setTheme("dark")}
        >
          {theme === "dark" && <CheckCircle2 className="h-3.5 w-3.5" />}
          <span>Dark Theme (#0D0F14)</span>
        </Button>
        <Button
          size="sm"
          variant={theme === "light" ? "default" : "outline"}
          onClick={() => setTheme("light")}
        >
          {theme === "light" && <CheckCircle2 className="h-3.5 w-3.5" />}
          <span>Light Theme</span>
        </Button>
      </CardContent>
    </Card>
  );
}

export function PrivacySettingsPage() {
  const { logout } = useAuth();
  const [confirmDelete, setConfirmDelete] = useState(false);

  const deleteAccount = useMutation({
    mutationFn: () =>
      apiRequest<{ deleted: boolean }>("/users/me", { method: "DELETE" }),
    onSuccess: async () => {
      await logout();
      toast.success("Account data deleted");
    },
  });

  return (
    <div className="space-y-4">
      <Card className="border-subtle bg-panel">
        <CardHeader>
          <CardTitle>Data & External AI Privacy</CardTitle>
          <CardDescription>
            Secrets and .env files are excluded and redacted before sending snippets to Groq or OpenRouter.
          </CardDescription>
        </CardHeader>
        <CardContent className="text-xs text-ink-secondary leading-relaxed">
          Configure provider-specific privacy authorization inside the AI Providers settings tab.
        </CardContent>
      </Card>

      <Card className="border-red-500/30 bg-panel">
        <CardHeader>
          <CardTitle className="text-status-error">Danger Zone</CardTitle>
          <CardDescription>
            Permanently delete your account, repositories, scans, issues, fixes, and sessions.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {!confirmDelete ? (
            <Button size="sm" variant="destructive" onClick={() => setConfirmDelete(true)}>
              <Trash2 className="h-3.5 w-3.5" />
              <span>Delete Account Data</span>
            </Button>
          ) : (
            <div className="flex flex-wrap items-center gap-3 rounded border border-red-500/30 bg-red-500/10 p-3 text-xs">
              <AlertTriangle className="h-4 w-4 text-status-error" />
              <span>Confirm irreversible deletion?</span>
              <Button
                size="sm"
                variant="destructive"
                onClick={() => deleteAccount.mutate()}
                disabled={deleteAccount.isPending}
              >
                Confirm Delete
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(false)}>
                Cancel
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

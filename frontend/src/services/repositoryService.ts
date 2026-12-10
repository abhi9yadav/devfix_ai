import { apiRequest } from "./apiClient";
import type {
  Fix,
  GitHubConnectionStatus,
  GitHubRepoSummary,
  Issue,
  RepoFileContent,
  RepoTreeNode,
  Repository,
  Scan,
} from "@/types/api";

export const repositoryService = {
  list: () => apiRequest<Repository[]>("/repositories"),
  get: (id: string) => apiRequest<Repository>(`/repositories/${id}`),
  connect: (payload: { repository_url?: string; is_demo?: boolean }) =>
    apiRequest<Repository>("/repositories", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  remove: (id: string) =>
    apiRequest<{ deleted: boolean }>(`/repositories/${id}`, { method: "DELETE" }),
  getTree: (id: string, ref?: string) =>
    apiRequest<RepoTreeNode[]>(
      `/repositories/${id}/tree${ref ? `?ref=${encodeURIComponent(ref)}` : ""}`
    ),
  getFile: (id: string, path: string, ref?: string) =>
    apiRequest<RepoFileContent>(
      `/repositories/${id}/file?path=${encodeURIComponent(path)}${ref ? `&ref=${encodeURIComponent(ref)}` : ""}`
    ),
  getBranches: (id: string) => apiRequest<string[]>(`/repositories/${id}/branches`),
  getScans: (id: string) => apiRequest<Scan[]>(`/repositories/${id}/scans`),
  getFixes: (id: string) => apiRequest<Fix[]>(`/repositories/${id}/fixes`),
  getIssues: (id: string) => apiRequest<Issue[]>(`/repositories/${id}/issues`),
  getPermissions: (id: string) =>
    apiRequest<{ can_push: boolean; is_demo: boolean; reason?: string }>(
      `/repositories/${id}/permissions`
    ),
  startScan: (id: string, request?: string, targetFiles: string[] = []) =>
    apiRequest<Scan>(`/repositories/${id}/scan`, {
      method: "POST",
      body: JSON.stringify({
        request:
          request ||
          "Scan repository for bugs, security issues, and code-quality problems.",
        target_files: targetFiles,
      }),
    }),
  getGitHubStatus: () => apiRequest<GitHubConnectionStatus>("/github/status"),
  getGitHubConnectUrl: (
    returnTo: "/app/repositories" | "/app/settings/github" = "/app/repositories",
    mode: "install" | "link" = "install"
  ) =>
    apiRequest<{ authorize_url: string; install_url?: string }>(
      `/github/connect?return_to=${encodeURIComponent(returnTo)}&mode=${mode}`
    ),
  completePendingInstallation: (
    installationId: number,
    returnTo: "/app/repositories" | "/app/settings/github" = "/app/repositories"
  ) =>
    apiRequest<{
      connected: boolean;
      status?: GitHubConnectionStatus;
      requires_oauth_verification?: boolean;
      authorize_url?: string;
    }>("/github/complete-installation", {
      method: "POST",
      body: JSON.stringify({ installation_id: installationId, return_to: returnTo }),
    }),
  linkExistingInstallation: (
    returnTo: "/app/repositories" | "/app/settings/github" = "/app/repositories"
  ) =>
    apiRequest<{
      linked: boolean;
      status?: GitHubConnectionStatus;
      authorize_url?: string;
      install_url?: string;
    }>(`/github/link-existing?return_to=${encodeURIComponent(returnTo)}`, {
      method: "POST",
    }),
  refreshGitHubConnection: () =>
    apiRequest<GitHubConnectionStatus>("/github/refresh", { method: "POST" }),
  listGitHubRepos: () => apiRequest<GitHubRepoSummary[]>("/github/repositories"),
  disconnectGitHub: () =>
    apiRequest<{ disconnected: boolean }>("/github/connection", { method: "DELETE" }),
};

export function describeGitHubCallbackError(code: string | null): string | null {
  if (!code) return null;
  const messages: Record<string, string> = {
    access_denied: "GitHub authorization was cancelled.",
    invalid_state: "GitHub authorization state was invalid or expired. Please try connecting again.",
    state_replayed_or_expired: "GitHub installation session expired or was already used. Please try again.",
    ownership_verification_failed:
      "Could not verify ownership of that GitHub App installation for your account.",
    approval_requested:
      "Organization admin approval was requested for the GitHub App installation.",
    missing_installation_id: "GitHub did not return an installation ID. Please select an account/repository.",
  };
  return messages[code] || `GitHub App connection failed (${code}).`;
}

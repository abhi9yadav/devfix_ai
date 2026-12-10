import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Code2,
  ExternalLink,
  FolderGit2,
  GitBranch,
  MoreHorizontal,
  Plus,
  ScanSearch,
  Search,
  Trash2,
} from "lucide-react";
import { useRepositories } from "@/hooks/useRepositories";
import { useUIStore } from "@/stores/uiStore";
import { describeGitHubCallbackError, repositoryService } from "@/services/repositoryService";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/feedback/FeedbackStates";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { formatRelativeDate } from "@/lib/utils";

export function RepositoriesPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const reposQuery = useRepositories();
  const openModal = useUIStore((s) => s.openModal);

  const [search, setSearch] = useState("");
  const [langFilter, setLangFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [menuOpenId, setMenuOpenId] = useState<string | null>(null);

  useEffect(() => {
    const ghResult = searchParams.get("github");
    const pendingInstall = searchParams.get("github_pending_installation");
    const ghError = searchParams.get("github_error");

    if (ghResult === "connected") {
      toast.success("GitHub App connected! Select a repository to import.");
      qc.invalidateQueries({ queryKey: ["github-status"] });
      qc.invalidateQueries({ queryKey: ["repositories"] });
      openModal({ type: "connect_repo", initialTab: "github" });
      setSearchParams({}, { replace: true });
      return;
    }

    if (pendingInstall) {
      const instId = Number(pendingInstall);
      setSearchParams({}, { replace: true });
      if (!Number.isNaN(instId) && instId > 0) {
        repositoryService
          .completePendingInstallation(instId, "/app/repositories")
          .then((res) => {
            if (res.connected) {
              qc.invalidateQueries({ queryKey: ["github-status"] });
              qc.invalidateQueries({ queryKey: ["repositories"] });
              toast.success("GitHub App installation verified and connected!");
              openModal({ type: "connect_repo", initialTab: "github" });
            } else if (res.requires_oauth_verification && res.authorize_url) {
              window.location.href = res.authorize_url;
            }
          })
          .catch((err) => {
            toast.error(
              err instanceof Error ? err.message : "Failed to verify GitHub App installation"
            );
          });
      }
      return;
    }

    if (ghError) {
      toast.error(describeGitHubCallbackError(ghError) || "GitHub connection failed");
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams, qc, openModal]);

  const repos = reposQuery.data || [];

  const languages = useMemo(() => {
    const s = new Set<string>();
    repos.forEach((r) => r.language && s.add(r.language));
    return Array.from(s);
  }, [repos]);

  const filtered = useMemo(() => {
    return repos.filter((r) => {
      if (langFilter && r.language !== langFilter) return false;
      if (statusFilter && (r.last_scan_status || "never") !== statusFilter) return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        return r.full_name.toLowerCase().includes(q) || r.language.toLowerCase().includes(q);
      }
      return true;
    });
  }, [repos, langFilter, statusFilter, search]);

  return (
    <div className="mx-auto max-w-7xl space-y-5 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Repositories</h1>
          <p className="text-xs text-ink-secondary">
            Manage connected GitHub repositories, scan statuses, and IDE workspaces.
          </p>
        </div>
        <Button size="sm" onClick={() => openModal({ type: "connect_repo" })}>
          <Plus className="h-3.5 w-3.5" />
          <span>Connect Repository</span>
        </Button>
      </div>

      {/* Compact Toolbar */}
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative lg:col-span-2">
          <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-muted" />
          <Input
            placeholder="Search repositories..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="pl-8 text-xs"
          />
        </div>
        <Select
          value={langFilter}
          onChange={(e) => setLangFilter(e.target.value)}
          aria-label="Filter by language"
        >
          <option value="">All Languages</option>
          {languages.map((l) => (
            <option key={l} value={l}>
              {l}
            </option>
          ))}
        </Select>
        <Select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by scan status"
        >
          <option value="">All Scan Statuses</option>
          <option value="completed">Completed</option>
          <option value="running">Running</option>
          <option value="failed">Failed</option>
          <option value="never">Not Scanned</option>
        </Select>
      </div>

      {reposQuery.isLoading ? (
        <LoadingSkeleton rows={5} />
      ) : reposQuery.error ? (
        <ErrorState
          message={reposQuery.error instanceof Error ? reposQuery.error.message : "Failed to load repositories"}
          onRetry={() => reposQuery.refetch()}
        />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={FolderGit2}
          title="No repositories found"
          description="Connect a GitHub repository URL, authorize OAuth, or import the Demo Repository."
          action={
            <Button size="sm" onClick={() => openModal({ type: "connect_repo" })}>
              <Plus className="h-3.5 w-3.5" />
              <span>Connect Repository</span>
            </Button>
          }
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-subtle bg-panel">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-subtle bg-sidebar text-[11px] uppercase tracking-wider text-ink-muted">
              <tr>
                <th className="px-4 py-2.5 font-medium">Repository</th>
                <th className="px-4 py-2.5 font-medium">Language</th>
                <th className="px-4 py-2.5 font-medium">Default Branch</th>
                <th className="px-4 py-2.5 font-medium">Open Issues</th>
                <th className="px-4 py-2.5 font-medium">Last Scan</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-subtle">
              {filtered.map((repo) => (
                <tr
                  key={repo.id}
                  onClick={() => navigate(`/app/repositories/${repo.id}`)}
                  className="cursor-pointer transition-colors hover:bg-hover/40"
                >
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-medium text-ink-primary">
                        {repo.full_name}
                      </span>
                      {repo.is_demo && <Badge variant="warning">DEMO</Badge>}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-ink-secondary">{repo.language || "Unknown"}</td>
                  <td className="px-4 py-3">
                    <span className="inline-flex items-center gap-1 font-mono text-ink-secondary">
                      <GitBranch className="h-3 w-3" />
                      {repo.default_branch}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <Badge variant={repo.open_issues_count > 0 ? "destructive" : "secondary"}>
                      {repo.open_issues_count}
                    </Badge>
                  </td>
                  <td className="px-4 py-3 text-ink-secondary">
                    {formatRelativeDate(repo.last_scan_at)}
                  </td>
                  <td className="px-4 py-3">
                    <Badge
                      variant={
                        repo.last_scan_status === "completed"
                          ? "success"
                          : repo.last_scan_status === "failed"
                          ? "destructive"
                          : repo.last_scan_status === "running"
                          ? "info"
                          : "outline"
                      }
                    >
                      {repo.last_scan_status || "not scanned"}
                    </Badge>
                  </td>
                  <td
                    className="px-4 py-3 text-right"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <div className="relative inline-flex items-center gap-1.5">
                      <Link to={`/app/repositories/${repo.id}/workspace`}>
                        <Button size="sm" variant="secondary" className="h-7 px-2.5 text-xs">
                          <Code2 className="h-3 w-3" />
                          <span>Open Workspace</span>
                        </Button>
                      </Link>
                      <Button
                        size="icon"
                        variant="ghost"
                        className="h-7 w-7"
                        onClick={() =>
                          setMenuOpenId((id) => (id === repo.id ? null : repo.id))
                        }
                        aria-label="More actions"
                      >
                        <MoreHorizontal className="h-4 w-4" />
                      </Button>

                      {menuOpenId === repo.id && (
                        <>
                          <div
                            className="fixed inset-0 z-20"
                            onClick={() => setMenuOpenId(null)}
                          />
                          <div className="absolute right-0 top-8 z-30 w-44 rounded-md border border-subtle bg-panel p-1 text-left text-ink-primary shadow-2xl">
                            <button
                              type="button"
                              onClick={() => {
                                setMenuOpenId(null);
                                openModal({
                                  type: "start_scan",
                                  repositoryId: repo.id,
                                  repositoryName: repo.full_name,
                                });
                              }}
                              className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-xs hover:bg-hover"
                            >
                              <ScanSearch className="h-3.5 w-3.5" />
                              <span>Scan repository</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setMenuOpenId(null);
                                navigate(`/app/repositories/${repo.id}/issues`);
                              }}
                              className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-xs hover:bg-hover"
                            >
                              <FolderGit2 className="h-3.5 w-3.5" />
                              <span>View issues</span>
                            </button>
                            {!repo.is_demo && (
                              <a
                                href={repo.repository_url}
                                target="_blank"
                                rel="noreferrer"
                                onClick={() => setMenuOpenId(null)}
                                className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-xs hover:bg-hover"
                              >
                                <ExternalLink className="h-3.5 w-3.5" />
                                <span>Open on GitHub</span>
                              </a>
                            )}
                            <button
                              type="button"
                              onClick={() => {
                                setMenuOpenId(null);
                                openModal({
                                  type: "disconnect_repo",
                                  repositoryId: repo.id,
                                  repositoryName: repo.full_name,
                                });
                              }}
                              className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-xs text-status-error hover:bg-hover"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                              <span>Disconnect</span>
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

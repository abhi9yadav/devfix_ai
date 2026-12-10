import React from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Bot,
  Code2,
  ExternalLink,
  FileCode2,
  GitBranch,
  ScanSearch,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import { useRepository } from "@/hooks/useRepositories";
import { useUIStore } from "@/stores/uiStore";
import { repositoryService } from "@/services/repositoryService";
import { ErrorState, LoadingSkeleton } from "@/components/feedback/FeedbackStates";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatRelativeDate } from "@/lib/utils";

export function RepositoryOverviewPage() {
  const { repositoryId } = useParams<{ repositoryId: string }>();
  const navigate = useNavigate();
  const openModal = useUIStore((s) => s.openModal);

  const repoQuery = useRepository(repositoryId);
  const permsQuery = useQuery({
    queryKey: ["repository-permissions", repositoryId],
    queryFn: () => repositoryService.getPermissions(repositoryId!),
    enabled: Boolean(repositoryId),
  });
  const treeQuery = useQuery({
    queryKey: ["repository-tree", repositoryId],
    queryFn: () => repositoryService.getTree(repositoryId!),
    enabled: Boolean(repositoryId),
  });
  const scansQuery = useQuery({
    queryKey: ["repository-scans", repositoryId],
    queryFn: () => repositoryService.getScans(repositoryId!),
    enabled: Boolean(repositoryId),
  });
  const fixesQuery = useQuery({
    queryKey: ["repository-fixes", repositoryId],
    queryFn: () => repositoryService.getFixes(repositoryId!),
    enabled: Boolean(repositoryId),
  });

  if (repoQuery.isLoading) {
    return (
      <div className="mx-auto max-w-6xl p-6">
        <LoadingSkeleton rows={5} />
      </div>
    );
  }

  if (repoQuery.error || !repoQuery.data) {
    return (
      <div className="mx-auto max-w-6xl p-6">
        <ErrorState
          message={repoQuery.error instanceof Error ? repoQuery.error.message : "Repository not found"}
          onRetry={() => repoQuery.refetch()}
        />
      </div>
    );
  }

  const repo = repoQuery.data;
  const fileCount = (treeQuery.data || []).filter((n) => n.type === "blob").length;

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-subtle pb-4">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2.5">
            <h1 className="font-mono text-2xl font-semibold tracking-tight">{repo.full_name}</h1>
            {repo.is_demo && <Badge variant="warning">DEMO • Read-Only</Badge>}
            <Badge variant="secondary">{repo.language}</Badge>
            <Badge variant="outline" className="font-mono">
              <GitBranch className="h-3 w-3" />
              {repo.default_branch}
            </Badge>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-xs text-ink-secondary">
            <span>Last scan: {formatRelativeDate(repo.last_scan_at)}</span>
            <span className="flex items-center gap-1">
              <ShieldCheck className="h-3.5 w-3.5 text-status-success" />
              Permissions: {permsQuery.data?.can_push ? "Write (PR enabled)" : "Read-only"}
            </span>
            {!repo.is_demo && (
              <a
                href={repo.repository_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-primary hover:underline"
              >
                <span>View on GitHub</span>
                <ExternalLink className="h-3 w-3" />
              </a>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() =>
              openModal({
                type: "start_scan",
                repositoryId: repo.id,
                repositoryName: repo.full_name,
              })
            }
          >
            <ScanSearch className="h-3.5 w-3.5" />
            <span>Scan Repository</span>
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate(`/app/repositories/${repo.id}/workspace`)}
          >
            <Bot className="h-3.5 w-3.5" />
            <span>Ask AI</span>
          </Button>
          <Link to={`/app/repositories/${repo.id}/workspace`}>
            <Button size="sm">
              <Code2 className="h-3.5 w-3.5" />
              <span>Open Workspace</span>
            </Button>
          </Link>
        </div>
      </div>

      {/* Repo Sub-navigation */}
      <div className="flex gap-2 border-b border-subtle pb-2 text-xs">
        <Link to={`/app/repositories/${repo.id}`} className="rounded bg-elevated px-3 py-1.5 font-medium">
          Overview
        </Link>
        <Link to={`/app/repositories/${repo.id}/workspace`} className="rounded px-3 py-1.5 text-ink-secondary hover:bg-hover">
          Workspace
        </Link>
        <Link to={`/app/repositories/${repo.id}/issues`} className="rounded px-3 py-1.5 text-ink-secondary hover:bg-hover">
          Issues ({repo.open_issues_count})
        </Link>
      </div>

      {/* Metrics */}
      <div className="grid gap-3 sm:grid-cols-3">
        <Card className="border-subtle bg-panel">
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <span className="text-xs text-ink-secondary">Indexed Files</span>
              <p className="mt-1 text-2xl font-semibold">{fileCount}</p>
            </div>
            <FileCode2 className="h-5 w-5 text-ink-muted" />
          </CardContent>
        </Card>
        <Card className="border-subtle bg-panel">
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <span className="text-xs text-ink-secondary">Open Issues</span>
              <p className="mt-1 text-2xl font-semibold">{repo.open_issues_count}</p>
            </div>
            <ScanSearch className="h-5 w-5 text-ink-muted" />
          </CardContent>
        </Card>
        <Card className="border-subtle bg-panel">
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <span className="text-xs text-ink-secondary">Generated Fixes</span>
              <p className="mt-1 text-2xl font-semibold">{(fixesQuery.data || []).length}</p>
            </div>
            <Wrench className="h-5 w-5 text-ink-muted" />
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="border-subtle bg-panel">
          <CardHeader className="py-4">
            <CardTitle>Recent Scans</CardTitle>
          </CardHeader>
          <CardContent className="divide-y divide-subtle pt-0 text-xs">
            {(scansQuery.data || []).length === 0 ? (
              <p className="py-6 text-center text-ink-muted">No scans yet.</p>
            ) : (
              (scansQuery.data || []).slice(0, 6).map((sc) => (
                <Link
                  key={sc.id}
                  to={sc.session_id ? `/app/agents/${sc.session_id}` : "#"}
                  className="flex items-center justify-between py-2.5 hover:text-primary"
                >
                  <div>
                    <p className="font-medium">
                      {sc.files_analyzed} files • {sc.issues_found} issues found
                    </p>
                    <p className="text-[11px] text-ink-muted">{formatRelativeDate(sc.started_at)}</p>
                  </div>
                  <Badge variant={sc.status === "completed" ? "success" : "secondary"}>
                    {sc.status}
                  </Badge>
                </Link>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="border-subtle bg-panel">
          <CardHeader className="py-4">
            <CardTitle>Recent Generated Fixes</CardTitle>
          </CardHeader>
          <CardContent className="divide-y divide-subtle pt-0 text-xs">
            {(fixesQuery.data || []).length === 0 ? (
              <p className="py-6 text-center text-ink-muted">No fixes generated yet.</p>
            ) : (
              (fixesQuery.data || []).slice(0, 6).map((fx) => (
                <Link
                  key={fx.id}
                  to={`/app/fixes/${fx.id}`}
                  className="flex items-center justify-between py-2.5 hover:text-primary"
                >
                  <div>
                    <p className="font-mono font-medium">{fx.file_path}</p>
                    <p className="text-[11px] text-ink-muted">{formatRelativeDate(fx.created_at)}</p>
                  </div>
                  <Badge variant={fx.approval_status === "approved" ? "success" : "warning"}>
                    {fx.approval_status}
                  </Badge>
                </Link>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

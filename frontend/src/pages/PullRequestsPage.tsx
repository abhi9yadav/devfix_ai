import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ExternalLink, GitBranch, GitPullRequest, Sparkles, X } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useUIStore } from "@/stores/uiStore";
import { fixService } from "@/services/fixService";
import { useRepositories } from "@/hooks/useRepositories";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/feedback/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatRelativeDate } from "@/lib/utils";
import type { PullRequestRecord } from "@/types/api";

export function PullRequestsPage() {
  const { isDemoUser } = useAuth();
  const openModal = useUIStore((s) => s.openModal);
  const [selectedPR, setSelectedPR] = useState<PullRequestRecord | null>(null);
  const prsQuery = useQuery({
    queryKey: ["pull-requests"],
    queryFn: () => fixService.listPullRequests(),
  });
  const reposQuery = useRepositories();

  const repoNameMap = useMemo(() => {
    const m = new Map<string, string>();
    (reposQuery.data || []).forEach((r) => m.set(r.id, r.full_name));
    return m;
  }, [reposQuery.data]);

  const prs = prsQuery.data || [];

  return (
    <div className="mx-auto max-w-7xl space-y-5 p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Pull Requests</h1>
        <p className="text-xs text-ink-secondary">
          Human-approved GitHub pull requests created by DevFix AI.
        </p>
      </div>

      {prsQuery.isLoading ? (
        <LoadingSkeleton rows={5} />
      ) : prsQuery.error ? (
        <ErrorState
          message={prsQuery.error instanceof Error ? prsQuery.error.message : "Failed to load pull requests"}
          onRetry={() => prsQuery.refetch()}
        />
      ) : prs.length === 0 ? (
        <EmptyState
          icon={GitPullRequest}
          title="No pull requests created yet"
          description="Approve a validated fix on a connected GitHub repository to create a Pull Request."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-subtle bg-panel">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-subtle bg-sidebar text-[11px] uppercase tracking-wider text-ink-muted">
              <tr>
                <th className="px-4 py-2.5 font-medium">PR Title</th>
                <th className="px-4 py-2.5 font-medium">Repository</th>
                <th className="px-4 py-2.5 font-medium">Branch</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 font-medium">Created</th>
                <th className="px-4 py-2.5 text-right font-medium">GitHub</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-subtle">
              {prs.map((pr) => (
                <tr
                  key={pr.id}
                  onClick={() => setSelectedPR(pr)}
                  className="cursor-pointer transition-colors hover:bg-hover/40"
                >
                  <td className="px-4 py-3 font-medium">
                    #{pr.pr_number} — {pr.title}
                    {pr.is_demo && (
                      <Badge variant="warning" className="ml-2 text-[10px]">
                        Demo Pull Request
                      </Badge>
                    )}
                  </td>
                  <td className="px-4 py-3 font-mono text-ink-secondary">
                    {repoNameMap.get(pr.repository_id) || pr.repository_id}
                  </td>
                  <td className="px-4 py-3 font-mono text-ink-secondary">
                    <span className="inline-flex items-center gap-1">
                      <GitBranch className="h-3 w-3" />
                      {pr.branch_name}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <Badge variant={pr.is_demo ? "warning" : "success"}>{pr.status}</Badge>
                  </td>
                  <td className="px-4 py-3 text-ink-muted">
                    {formatRelativeDate(pr.created_at)}
                  </td>
                  <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                    {pr.pr_url ? (
                      <a
                        href={pr.pr_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-primary hover:underline"
                      >
                        <span>Open PR</span>
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-status-warning">
                        <Sparkles className="h-3 w-3" />
                        <span>Simulated Preview</span>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* PR Preview Drawer */}
      {selectedPR && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-[2px]">
          <div className="fixed inset-0" onClick={() => setSelectedPR(null)} />
          <div className="relative z-10 flex h-full w-full sm:w-[420px] flex-col border-l border-subtle bg-panel text-ink-primary shadow-2xl">
            <div className="flex items-center justify-between border-b border-subtle px-4 py-3">
              <h2 className="text-sm font-semibold">Pull Request #{selectedPR.pr_number}</h2>
              <button
                type="button"
                onClick={() => setSelectedPR(null)}
                className="rounded p-1 hover:bg-hover"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto space-y-4 p-4 text-xs">
              <div>
                <div className="flex items-center gap-2">
                  <Badge variant={selectedPR.is_demo ? "warning" : "success"}>
                    {selectedPR.status}
                  </Badge>
                  {selectedPR.is_demo && <Badge variant="outline">Simulated Demo PR</Badge>}
                </div>
                <h3 className="mt-2 text-base font-semibold">{selectedPR.title}</h3>
              </div>
              <div className="space-y-1 font-mono text-ink-secondary">
                <p>Repository: {repoNameMap.get(selectedPR.repository_id) || selectedPR.repository_id}</p>
                <p>Branch: {selectedPR.branch_name}</p>
                <p>Created: {formatRelativeDate(selectedPR.created_at)}</p>
              </div>
              {selectedPR.commit_message && (
                <div className="rounded border border-subtle bg-app p-2.5 space-y-1">
                  <p className="text-[11px] font-medium text-ink-muted">Proposed Commit Message</p>
                  <p className="font-mono text-[11px] whitespace-pre-wrap">{selectedPR.commit_message}</p>
                </div>
              )}
              {selectedPR.body && (
                <div className="rounded border border-subtle bg-app p-2.5 space-y-1">
                  <p className="text-[11px] font-medium text-ink-muted">PR Description</p>
                  <p className="whitespace-pre-wrap text-[11px] text-ink-secondary">{selectedPR.body}</p>
                </div>
              )}
              <div className="flex flex-wrap gap-2 pt-2">
                {selectedPR.pr_url ? (
                  <a href={selectedPR.pr_url} target="_blank" rel="noreferrer">
                    <Button size="sm">
                      <span>Open on GitHub</span>
                      <ExternalLink className="h-3.5 w-3.5" />
                    </Button>
                  </a>
                ) : (
                  <Button
                    size="sm"
                    onClick={() => {
                      setSelectedPR(null);
                      if (isDemoUser) openModal({ type: "upgrade_demo" });
                    }}
                  >
                    <span>Connect your GitHub account to create a real pull request</span>
                  </Button>
                )}
                <Link to={`/app/fixes/${selectedPR.fix_id}`}>
                  <Button size="sm" variant="outline">
                    View Fix Diff
                  </Button>
                </Link>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ExternalLink, GitPullRequest, History, ScanSearch, Terminal, Wrench } from "lucide-react";
import { agentService } from "@/services/agentService";
import { useRepositories } from "@/hooks/useRepositories";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/feedback/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { formatRelativeDate } from "@/lib/utils";

type ActivityType = "all" | "sessions" | "scans" | "fixes" | "prs";

export function HistoryPage() {
  const [typeFilter, setTypeFilter] = useState<ActivityType>("all");
  const [repoFilter, setRepoFilter] = useState("");
  const [limit, setLimit] = useState(25);

  const reposQuery = useRepositories();
  const historyQuery = useQuery({
    queryKey: ["execution-history"],
    queryFn: agentService.getHistory,
  });

  const timeline = useMemo(() => {
    const data = historyQuery.data;
    if (!data) return [];
    const items: Array<{
      id: string;
      kind: Exclude<ActivityType, "all">;
      title: string;
      status: string;
      repoId: string;
      timestamp: string;
      to?: string;
      externalUrl?: string;
    }> = [];

    if (typeFilter === "all" || typeFilter === "sessions") {
      data.sessions.forEach((s) =>
        items.push({
          id: `session-${s.id}`,
          kind: "sessions",
          title: s.request,
          status: s.status,
          repoId: s.repository_id,
          timestamp: s.started_at,
          to: `/app/agents/${s.id}`,
        })
      );
    }
    if (typeFilter === "all" || typeFilter === "scans") {
      data.scans.forEach((sc) =>
        items.push({
          id: `scan-${sc.id}`,
          kind: "scans",
          title: `Scan: ${sc.files_analyzed} files • ${sc.issues_found} issues found`,
          status: sc.status,
          repoId: sc.repository_id,
          timestamp: sc.started_at,
          to: sc.session_id ? `/app/agents/${sc.session_id}` : `/app/repositories/${sc.repository_id}`,
        })
      );
    }
    if (typeFilter === "all" || typeFilter === "fixes") {
      data.fixes.forEach((fx) =>
        items.push({
          id: `fix-${fx.id}`,
          kind: "fixes",
          title: `Patch: ${fx.file_path}`,
          status: fx.approval_status,
          repoId: fx.repository_id,
          timestamp: fx.created_at,
          to: `/app/fixes/${fx.id}`,
        })
      );
    }
    if (typeFilter === "all" || typeFilter === "prs") {
      data.pull_requests.forEach((pr) =>
        items.push({
          id: `pr-${pr.id}`,
          kind: "prs",
          title: `PR #${pr.pr_number}: ${pr.title}`,
          status: pr.status,
          repoId: pr.repository_id,
          timestamp: pr.created_at,
          externalUrl: pr.pr_url,
        })
      );
    }

    return items
      .filter((i) => !repoFilter || i.repoId === repoFilter)
      .sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());
  }, [historyQuery.data, typeFilter, repoFilter]);

  const visible = timeline.slice(0, limit);

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">History</h1>
        <p className="text-xs text-ink-secondary">
          Chronological activity across agent sessions, scans, generated fixes, and pull requests.
        </p>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              { id: "all", label: "All Activity" },
              { id: "sessions", label: "Agent Sessions" },
              { id: "scans", label: "Scans" },
              { id: "fixes", label: "Fixes" },
              { id: "prs", label: "Pull Requests" },
            ] as const
          ).map((t) => (
            <Button
              key={t.id}
              size="sm"
              variant={typeFilter === t.id ? "default" : "outline"}
              onClick={() => setTypeFilter(t.id)}
            >
              {t.label}
            </Button>
          ))}
        </div>

        <Select
          value={repoFilter}
          onChange={(e) => setRepoFilter(e.target.value)}
          wrapperClassName="w-56"
          aria-label="Filter history by repository"
        >
          <option value="">All Repositories</option>
          {(reposQuery.data || []).map((r) => (
            <option key={r.id} value={r.id}>
              {r.full_name}
            </option>
          ))}
        </Select>
      </div>

      {historyQuery.isLoading ? (
        <LoadingSkeleton rows={6} />
      ) : historyQuery.error ? (
        <ErrorState
          message={historyQuery.error instanceof Error ? historyQuery.error.message : "Failed to load history"}
          onRetry={() => historyQuery.refetch()}
        />
      ) : visible.length === 0 ? (
        <EmptyState
          icon={History}
          title="No recorded activity"
          description="Connect and scan a repository to build your engineering timeline."
        />
      ) : (
        <div className="divide-y divide-subtle rounded-lg border border-subtle bg-panel">
          {visible.map((item) => {
            const Icon =
              item.kind === "sessions"
                ? Terminal
                : item.kind === "scans"
                ? ScanSearch
                : item.kind === "fixes"
                ? Wrench
                : GitPullRequest;
            return (
              <div
                key={item.id}
                className="flex items-center justify-between gap-3 px-4 py-3 text-xs"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <Icon className="h-4 w-4 shrink-0 text-primary" />
                  <div className="min-w-0">
                    <p className="truncate font-medium text-ink-primary">{item.title}</p>
                    <p className="text-[11px] text-ink-muted">
                      {formatRelativeDate(item.timestamp)}
                    </p>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <Badge variant="secondary">{item.status.replace(/_/g, " ")}</Badge>
                  {item.to && (
                    <Link to={item.to}>
                      <Button size="sm" variant="outline" className="h-7 px-2.5 text-xs">
                        Reopen
                      </Button>
                    </Link>
                  )}
                  {item.externalUrl && (
                    <a href={item.externalUrl} target="_blank" rel="noreferrer">
                      <Button size="sm" variant="outline" className="h-7 px-2.5 text-xs">
                        <span>GitHub</span>
                        <ExternalLink className="h-3 w-3" />
                      </Button>
                    </a>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {timeline.length > limit && (
        <div className="flex justify-center">
          <Button size="sm" variant="outline" onClick={() => setLimit((l) => l + 25)}>
            Load more ({timeline.length - limit} remaining)
          </Button>
        </div>
      )}
    </div>
  );
}

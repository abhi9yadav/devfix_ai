import React, { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { AlertTriangle, Search } from "lucide-react";
import { useIssues } from "@/hooks/useIssues";
import { useRepositories } from "@/hooks/useRepositories";
import { useUIStore } from "@/stores/uiStore";
import {
  EmptyState,
  ErrorState,
  LoadingSkeleton,
  SeverityBadge,
} from "@/components/feedback/FeedbackStates";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { formatRelativeDate } from "@/lib/utils";

const SEVERITY_ORDER: Record<string, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
};

export function IssuesPage() {
  const { repositoryId, issueId } = useParams<{
    repositoryId?: string;
    issueId?: string;
  }>();
  const openDrawer = useUIStore((s) => s.openDrawer);

  const [search, setSearch] = useState("");
  const [repoFilter, setRepoFilter] = useState(repositoryId || "");
  const [severity, setSeverity] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sortBy, setSortBy] = useState<"newest" | "severity" | "confidence">("newest");

  useEffect(() => {
    if (repositoryId) setRepoFilter(repositoryId);
  }, [repositoryId]);

  useEffect(() => {
    if (issueId) {
      openDrawer({ type: "issue", issueId });
    }
  }, [issueId, openDrawer]);

  const reposQuery = useRepositories();
  const issuesQuery = useIssues({
    severity: severity || undefined,
    status: statusFilter || undefined,
    repository_id: repoFilter || undefined,
    category: categoryFilter || undefined,
    q: search.trim() || undefined,
  });

  const categories = useMemo(() => {
    const s = new Set<string>();
    (issuesQuery.data || []).forEach((i) => i.category && s.add(i.category));
    return Array.from(s);
  }, [issuesQuery.data]);

  const sortedIssues = useMemo(() => {
    const list = [...(issuesQuery.data || [])];
    if (sortBy === "severity") {
      list.sort(
        (a, b) => (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9)
      );
    } else if (sortBy === "confidence") {
      list.sort((a, b) => b.confidence - a.confidence);
    }
    return list;
  }, [issuesQuery.data, sortBy]);

  return (
    <div className="mx-auto max-w-7xl space-y-5 p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Issues</h1>
        <p className="text-xs text-ink-secondary">
          Linear-style triage across confirmed static-analysis findings and AI hypotheses. Click any row to inspect in drawer.
        </p>
      </div>

      {/* Responsive Toolbar (zero overflow) */}
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-7">
        <div className="relative min-w-0 sm:col-span-2 md:col-span-3 xl:col-span-2">
          <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-muted" />
          <Input
            placeholder="Search title, file, description..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-8 text-xs"
          />
        </div>
        <Select
          value={repoFilter}
          onChange={(e) => setRepoFilter(e.target.value)}
          disabled={Boolean(repositoryId)}
          aria-label="Filter by repository"
        >
          <option value="">All Repositories</option>
          {(reposQuery.data || []).map((r) => (
            <option key={r.id} value={r.id}>
              {r.full_name}
            </option>
          ))}
        </Select>
        <Select
          value={severity}
          onChange={(e) => setSeverity(e.target.value)}
          aria-label="Filter by severity"
        >
          <option value="">All Severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </Select>
        <Select
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          aria-label="Filter by category"
        >
          <option value="">All Categories</option>
          {categories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </Select>
        <Select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by status"
        >
          <option value="">All Statuses</option>
          <option value="open">Open</option>
          <option value="fixing">Fixing</option>
          <option value="resolved">Resolved</option>
          <option value="dismissed">Dismissed</option>
        </Select>
        <Select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
          aria-label="Sort issues"
        >
          <option value="newest">Sort: Newest</option>
          <option value="severity">Sort: Severity</option>
          <option value="confidence">Sort: Confidence</option>
        </Select>
      </div>

      {issuesQuery.isLoading ? (
        <LoadingSkeleton rows={6} />
      ) : issuesQuery.error ? (
        <ErrorState
          message={issuesQuery.error instanceof Error ? issuesQuery.error.message : "Failed to load issues"}
          onRetry={() => issuesQuery.refetch()}
        />
      ) : sortedIssues.length === 0 ? (
        <EmptyState
          icon={AlertTriangle}
          title="No issues match these filters"
          description="Try clearing a filter or run a new repository scan to detect issues."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-subtle bg-panel">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-subtle bg-sidebar text-[11px] uppercase tracking-wider text-ink-muted">
              <tr>
                <th className="px-4 py-2.5 font-medium">Severity</th>
                <th className="px-4 py-2.5 font-medium">Issue Title</th>
                <th className="px-4 py-2.5 font-medium">Repository</th>
                <th className="px-4 py-2.5 font-medium">File Location</th>
                <th className="px-4 py-2.5 font-medium">Category</th>
                <th className="px-4 py-2.5 font-medium">Confidence</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 font-medium">Detected</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-subtle">
              {sortedIssues.map((issue) => (
                <tr
                  key={issue.id}
                  onClick={() => openDrawer({ type: "issue", issueId: issue.id })}
                  className="cursor-pointer transition-colors hover:bg-hover/40"
                >
                  <td className="px-4 py-3">
                    <SeverityBadge severity={issue.severity} />
                  </td>
                  <td className="px-4 py-3 font-medium text-ink-primary max-w-xs truncate">
                    <div className="flex items-center gap-2">
                      <span className="truncate">{issue.title}</span>
                      <Badge
                        variant={issue.source_type === "static_analysis" ? "success" : "outline"}
                        className="shrink-0 text-[10px]"
                      >
                        {issue.source_type === "static_analysis" ? "Static" : "AI"}
                      </Badge>
                    </div>
                  </td>
                  <td className="px-4 py-3 font-mono text-ink-secondary">
                    {issue.repository_name || issue.repository_id}
                  </td>
                  <td className="px-4 py-3 font-mono text-ink-secondary">
                    {issue.file_path}:{issue.line_start}
                  </td>
                  <td className="px-4 py-3 text-ink-secondary">{issue.category}</td>
                  <td className="px-4 py-3 font-mono text-ink-secondary">
                    {Math.round(issue.confidence * 100)}%
                  </td>
                  <td className="px-4 py-3">
                    <Badge variant="secondary">{issue.status}</Badge>
                  </td>
                  <td className="px-4 py-3 text-ink-muted">
                    {formatRelativeDate(issue.created_at)}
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

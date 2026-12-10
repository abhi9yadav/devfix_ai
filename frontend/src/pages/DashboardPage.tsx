import React from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  FolderGit2,
  GitPullRequest,
  Plus,
  ScanSearch,
  Sparkles,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useAuth } from "@/context/AuthContext";
import { useUIStore } from "@/stores/uiStore";
import { useRepositories } from "@/hooks/useRepositories";
import { agentService } from "@/services/agentService";
import { fixService } from "@/services/fixService";
import { llmService } from "@/services/llmService";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/feedback/FeedbackStates";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatRelativeDate } from "@/lib/utils";

const SEVERITY_COLORS: Record<string, string> = {
  critical: "#f87171",
  high: "#fb923c",
  medium: "#fbbf24",
  low: "#60a5fa",
};

export function DashboardPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const openModal = useUIStore((s) => s.openModal);

  const statsQuery = useQuery({
    queryKey: ["dashboard-stats"],
    queryFn: agentService.getDashboardStats,
    refetchInterval: 15000,
  });
  const reposQuery = useRepositories();
  const prsQuery = useQuery({
    queryKey: ["pull-requests"],
    queryFn: () => fixService.listPullRequests(),
  });
  const healthQuery = useQuery({
    queryKey: ["llm-health"],
    queryFn: llmService.getHealth,
    refetchInterval: 15000,
  });

  if (statsQuery.isLoading) {
    return (
      <div className="mx-auto max-w-7xl space-y-6 p-6">
        <LoadingSkeleton rows={6} />
      </div>
    );
  }

  if (statsQuery.error) {
    return (
      <div className="mx-auto max-w-7xl p-6">
        <ErrorState
          message={statsQuery.error instanceof Error ? statsQuery.error.message : "Failed to load dashboard"}
          onRetry={() => statsQuery.refetch()}
        />
      </div>
    );
  }

  const stats = statsQuery.data!;
  const repos = reposQuery.data || [];
  const openIssuesTotal = repos.reduce((acc, r) => acc + (r.open_issues_count || 0), 0);
  const hasSeverity = stats.severity_distribution.some((d) => d.count > 0);
  const firstRepo = repos[0];

  const kpis = [
    {
      label: "Connected Repositories",
      value: stats.connected_repositories,
      icon: FolderGit2,
      to: "/app/repositories",
    },
    {
      label: "Open Issues",
      value: openIssuesTotal,
      icon: AlertTriangle,
      to: "/app/issues",
    },
    {
      label: "Validated Fixes",
      value: stats.validated_fixes,
      icon: CheckCircle2,
      to: "/app/history",
    },
    {
      label: "Created Pull Requests",
      value: stats.created_pull_requests,
      icon: GitPullRequest,
      to: "/app/pull-requests",
    },
  ];

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
          <p className="text-xs text-ink-secondary">
            Welcome back, {user?.name || "Engineer"}. Monitor scans, agent pipelines, and provider health.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => openModal({ type: "connect_repo" })}
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Connect Repository</span>
          </Button>
          <Button
            size="sm"
            disabled={!firstRepo}
            onClick={() =>
              firstRepo &&
              openModal({
                type: "start_scan",
                repositoryId: firstRepo.id,
                repositoryName: firstRepo.full_name,
              })
            }
          >
            <ScanSearch className="h-3.5 w-3.5" />
            <span>Start Scan</span>
          </Button>
        </div>
      </div>

      {/* Onboarding Empty State for New Accounts */}
      {repos.length === 0 && (
        <EmptyState
          icon={Sparkles}
          title="Connect your first repository to get started"
          description="Import a GitHub repository URL, connect GitHub OAuth, or load the bundled Demo Repository to run your first AI + static analysis scan."
          action={
            <Button size="sm" onClick={() => openModal({ type: "connect_repo" })}>
              <Plus className="h-3.5 w-3.5" />
              <span>Connect Repository</span>
            </Button>
          }
        />
      )}

      {/* Compact Metric Cards */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {kpis.map((item) => {
          const Icon = item.icon;
          return (
            <Link key={item.label} to={item.to}>
              <Card className="border-subtle bg-panel transition-colors hover:border-primary/50">
                <CardContent className="p-4">
                  <div className="flex items-center justify-between text-xs text-ink-secondary">
                    <span>{item.label}</span>
                    <Icon className="h-4 w-4 text-ink-muted" />
                  </div>
                  <p className="mt-2 text-2xl font-semibold tracking-tight">{item.value}</p>
                </CardContent>
              </Card>
            </Link>
          );
        })}
      </div>

      {/* Main Content Grid */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Recent Repositories */}
        <Card className="border-subtle bg-panel lg:col-span-6">
          <CardHeader className="flex flex-row items-center justify-between py-4">
            <div>
              <CardTitle>Recent Repositories</CardTitle>
              <CardDescription>Click any repository to open its overview or IDE workspace</CardDescription>
            </div>
            <Link to="/app/repositories" className="text-xs text-primary hover:underline">
              View all
            </Link>
          </CardHeader>
          <CardContent className="divide-y divide-subtle pt-0">
            {repos.length === 0 ? (
              <p className="py-6 text-center text-xs text-ink-muted">No repositories connected.</p>
            ) : (
              repos.slice(0, 5).map((r) => (
                <div
                  key={r.id}
                  onClick={() => navigate(`/app/repositories/${r.id}`)}
                  className="flex cursor-pointer items-center justify-between py-2.5 text-xs hover:bg-hover/40 px-2 -mx-2 rounded"
                >
                  <div className="min-w-0 pr-3">
                    <p className="truncate font-mono font-medium">{r.full_name}</p>
                    <p className="text-[11px] text-ink-muted">
                      {r.language} • {r.default_branch} • Last scan {formatRelativeDate(r.last_scan_at)}
                    </p>
                  </div>
                  <Badge variant={r.open_issues_count > 0 ? "destructive" : "secondary"}>
                    {r.open_issues_count} open
                  </Badge>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        {/* Issue Severity Distribution */}
        <Card className="border-subtle bg-panel lg:col-span-6">
          <CardHeader className="py-4">
            <CardTitle>Issue Severity Distribution</CardTitle>
            <CardDescription>Detected issues across connected repositories</CardDescription>
          </CardHeader>
          <CardContent className="h-56">
            {hasSeverity ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={stats.severity_distribution}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#2a303d" />
                  <XAxis dataKey="severity" stroke="#9ca6b8" fontSize={11} />
                  <YAxis stroke="#9ca6b8" fontSize={11} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#181c25",
                      borderColor: "#2a303d",
                      borderRadius: "6px",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                    {stats.severity_distribution.map((entry) => (
                      <Cell
                        key={entry.severity}
                        fill={SEVERITY_COLORS[entry.severity] || "#818cf8"}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full flex-col items-center justify-center text-xs text-ink-muted">
                <AlertTriangle className="mb-2 h-5 w-5 opacity-40" />
                <span>Run a scan to populate severity metrics.</span>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Recent Agent Executions */}
        <Card className="border-subtle bg-panel lg:col-span-7">
          <CardHeader className="flex flex-row items-center justify-between py-4">
            <div>
              <CardTitle>Recent Agent Executions</CardTitle>
              <CardDescription>Live and historical LangGraph runs</CardDescription>
            </div>
            <Link to="/app/agents" className="text-xs text-primary hover:underline">
              All sessions
            </Link>
          </CardHeader>
          <CardContent className="divide-y divide-subtle pt-0">
            {stats.recent_sessions.length === 0 ? (
              <p className="py-6 text-center text-xs text-ink-muted">No agent sessions yet.</p>
            ) : (
              stats.recent_sessions.map((s) => (
                <Link
                  key={s.id}
                  to={`/app/agents/${s.id}`}
                  className="flex items-center justify-between py-2.5 text-xs hover:bg-hover/40 px-2 -mx-2 rounded"
                >
                  <div className="min-w-0 pr-3">
                    <p className="truncate font-medium">{s.request}</p>
                    <p className="text-[11px] text-ink-muted">
                      {s.repository_name || s.repository_id} • {s.current_agent} •{" "}
                      {formatRelativeDate(s.started_at)}
                    </p>
                  </div>
                  <Badge
                    variant={
                      s.status === "completed" || s.status === "awaiting_approval"
                        ? "success"
                        : s.status === "failed"
                        ? "destructive"
                        : s.status === "running"
                        ? "info"
                        : "warning"
                    }
                  >
                    {s.status.replace(/_/g, " ")}
                  </Badge>
                </Link>
              ))
            )}
          </CardContent>
        </Card>

        {/* Provider Health & Recent Pull Requests */}
        <div className="space-y-6 lg:col-span-5">
          <Card className="border-subtle bg-panel">
            <CardHeader className="flex flex-row items-center justify-between py-4">
              <div className="flex items-center gap-2">
                <Cpu className="h-4 w-4 text-primary" />
                <CardTitle>LLM Provider Health</CardTitle>
              </div>
              <Link to="/app/settings/ai-providers" className="text-xs text-primary hover:underline">
                Configure
              </Link>
            </CardHeader>
            <CardContent className="space-y-2 pt-0 text-xs">
              {(healthQuery.data?.providers || []).map((p) => (
                <div
                  key={p.provider}
                  className="flex items-center justify-between rounded-md border border-subtle bg-app/60 px-3 py-2"
                >
                  <div>
                    <span className="font-mono font-semibold uppercase">{p.provider}</span>
                    <p className="text-[11px] text-ink-muted">
                      {p.successful_requests}/{p.requests_attempted} ok • {p.avg_latency_ms}ms avg
                    </p>
                  </div>
                  <Badge
                    variant={
                      !p.configured
                        ? "outline"
                        : p.circuit_state === "CLOSED"
                        ? "success"
                        : "warning"
                    }
                  >
                    {p.configured ? p.circuit_state : "No key"}
                  </Badge>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card className="border-subtle bg-panel">
            <CardHeader className="flex flex-row items-center justify-between py-4">
              <CardTitle>Recent Pull Requests</CardTitle>
              <Link to="/app/pull-requests" className="text-xs text-primary hover:underline">
                View all
              </Link>
            </CardHeader>
            <CardContent className="divide-y divide-subtle pt-0 text-xs">
              {(prsQuery.data || []).length === 0 ? (
                <p className="py-4 text-center text-ink-muted">No pull requests created yet.</p>
              ) : (
                (prsQuery.data || []).slice(0, 4).map((pr) => (
                  <a
                    key={pr.id}
                    href={pr.pr_url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center justify-between py-2 hover:text-primary"
                  >
                    <span className="truncate font-medium">
                      #{pr.pr_number} {pr.title}
                    </span>
                    <Badge variant="success">{pr.status}</Badge>
                  </a>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

import React from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Bot, Terminal } from "lucide-react";
import { agentService } from "@/services/agentService";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/feedback/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatDuration, formatRelativeDate } from "@/lib/utils";

export function AgentSessionsPage() {
  const navigate = useNavigate();
  const sessionsQuery = useQuery({
    queryKey: ["agent-sessions"],
    queryFn: agentService.listSessions,
    refetchInterval: 8000,
  });

  const sessions = sessionsQuery.data || [];

  return (
    <div className="mx-auto max-w-7xl space-y-5 p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Agent Sessions</h1>
        <p className="text-xs text-ink-secondary">
          Active, paused, and historical LangGraph execution sessions across your repositories.
        </p>
      </div>

      {sessionsQuery.isLoading ? (
        <LoadingSkeleton rows={6} />
      ) : sessionsQuery.error ? (
        <ErrorState
          message={sessionsQuery.error instanceof Error ? sessionsQuery.error.message : "Failed to load sessions"}
          onRetry={() => sessionsQuery.refetch()}
        />
      ) : sessions.length === 0 ? (
        <EmptyState
          icon={Terminal}
          title="No agent sessions yet"
          description="Open a repository and start a scan or fix generation session."
          action={
            <Link to="/app/repositories">
              <Button size="sm">Browse Repositories</Button>
            </Link>
          }
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-subtle bg-panel">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-subtle bg-sidebar text-[11px] uppercase tracking-wider text-ink-muted">
              <tr>
                <th className="px-4 py-2.5 font-medium">Request</th>
                <th className="px-4 py-2.5 font-medium">Repository</th>
                <th className="px-4 py-2.5 font-medium">Current Agent</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 font-medium">Tokens</th>
                <th className="px-4 py-2.5 font-medium">Duration</th>
                <th className="px-4 py-2.5 font-medium">Started</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-subtle">
              {sessions.map((s) => {
                const dur = s.completed_at
                  ? new Date(s.completed_at).getTime() - new Date(s.started_at).getTime()
                  : Date.now() - new Date(s.started_at).getTime();
                return (
                  <tr
                    key={s.id}
                    onClick={() => navigate(`/app/agents/${s.id}`)}
                    className="cursor-pointer transition-colors hover:bg-hover/40"
                  >
                    <td className="px-4 py-3 font-medium text-ink-primary max-w-sm truncate">
                      {s.request}
                    </td>
                    <td className="px-4 py-3 font-mono text-ink-secondary">
                      {s.repository_name || s.repository_id}
                    </td>
                    <td className="px-4 py-3 font-mono text-ink-secondary">
                      <span className="inline-flex items-center gap-1.5">
                        <Bot className="h-3.5 w-3.5 text-primary" />
                        {s.current_agent}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <Badge
                        variant={
                          s.status === "completed" || s.status === "awaiting_approval"
                            ? "success"
                            : s.status === "running"
                            ? "info"
                            : s.status === "failed" || s.status === "cancelled"
                            ? "destructive"
                            : "warning"
                        }
                      >
                        {s.status.replace(/_/g, " ")}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 font-mono text-ink-secondary">
                      {s.token_usage?.total_tokens || 0}
                    </td>
                    <td className="px-4 py-3 font-mono text-ink-secondary">
                      {formatDuration(dur)}
                    </td>
                    <td className="px-4 py-3 text-ink-muted">
                      {formatRelativeDate(s.started_at)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

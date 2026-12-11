import React, { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertCircle,
  ArrowRight,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  FileCode2,
  RotateCcw,
  Terminal,
  XCircle,
} from "lucide-react";
import { useAgentStream } from "@/hooks/useAgentStream";
import { agentService } from "@/services/agentService";
import { ErrorState, LoadingSkeleton } from "@/components/feedback/FeedbackStates";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { formatDuration } from "@/lib/utils";

export function AgentExecutionPage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [collapsedSteps, setCollapsedSteps] = useState<Record<number, boolean>>({});

  const {
    session,
    isLoading,
    error,
    liveTools,
    providerEvents,
    actualProvider,
    actualModel,
    refetch,
  } = useAgentStream(sessionId);

  const cancelMutation = useMutation({
    mutationFn: () => agentService.cancelSession(sessionId!),
    onSuccess: () => {
      toast.info("Agent execution cancelled");
      qc.invalidateQueries({ queryKey: ["agent-session", sessionId] });
    },
  });

  const retryMutation = useMutation({
    mutationFn: () =>
      agentService.createSession({
        repository_id: session!.repository_id,
        request: session!.request,
      }),
    onSuccess: (next) => {
      toast.success("Retrying session");
      navigate(`/app/agents/${next.id}`);
    },
  });

  const resumeMutation = useMutation({
    mutationFn: () => agentService.resumeSession(sessionId!),
    onSuccess: () => {
      toast.success("Resuming session from saved checkpoint");
      qc.invalidateQueries({ queryKey: ["agent-session", sessionId] });
    },
  });

  if (isLoading) {
    return (
      <div className="mx-auto max-w-6xl p-6">
        <LoadingSkeleton rows={6} />
      </div>
    );
  }

  if (error || !session) {
    return (
      <div className="mx-auto max-w-6xl p-6">
        <ErrorState
          message={error instanceof Error ? error.message : "Agent session not found"}
          onRetry={() => refetch()}
        />
      </div>
    );
  }

  const durationMs =
    session.completed_at && session.started_at
      ? new Date(session.completed_at).getTime() - new Date(session.started_at).getTime()
      : Date.now() - new Date(session.started_at).getTime();

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-semibold tracking-tight">Agent Execution</h1>
            <Badge
              variant={
                session.status === "completed" || session.status === "awaiting_approval"
                  ? "success"
                  : session.status === "failed" || session.status === "cancelled"
                  ? "destructive"
                  : session.status === "running"
                  ? "info"
                  : "warning"
              }
            >
              {session.status.replace(/_/g, " ")}
            </Badge>
            {actualModel && (
              <Badge variant="outline" className="font-mono text-[11px]">
                {actualProvider}/{actualModel}
              </Badge>
            )}
          </div>
          <p className="text-xs text-ink-secondary">
            {session.repository_name || session.repository_id} • {session.request}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {session.status === "running" && (
            <Button
              variant="destructive"
              size="sm"
              onClick={() => cancelMutation.mutate()}
              disabled={cancelMutation.isPending}
            >
              <XCircle className="h-3.5 w-3.5" />
              <span>Stop</span>
            </Button>
          )}
          {(session.status === "failed" || session.status === "cancelled") && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => retryMutation.mutate()}
              disabled={retryMutation.isPending}
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Retry</span>
            </Button>
          )}
          {session.status === "paused" && (
            <Button
              size="sm"
              onClick={() => resumeMutation.mutate()}
              disabled={resumeMutation.isPending}
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Resume Execution</span>
            </Button>
          )}
          {session.fix_id && (
            <Link to={`/app/fixes/${session.fix_id}`}>
              <Button size="sm">
                <span>Review Patch Diff</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            </Link>
          )}
          {session.status === "awaiting_issue_selection" && (
            <Link to={`/app/repositories/${session.repository_id}/workspace`}>
              <Button size="sm">
                <span>Open in Workspace</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            </Link>
          )}
        </div>
      </div>

      {/* Telemetry Row */}
      {session.source_mode === "recorded_demo_fallback" && (
        <div className="rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-status-warning">
          <strong>Recorded Demo Walkthrough:</strong> Live AI providers were unavailable or the demo live AI budget was reached, so this session displays recorded demo findings/patches rather than live inference output. Validation checks still ran deterministically on disk.
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-4">
        <Card className="border-subtle bg-panel">
          <CardContent className="p-4">
            <span className="text-xs text-ink-muted">Current Agent</span>
            <p className="mt-1 flex items-center gap-1.5 font-mono text-sm font-semibold">
              <Bot className="h-4 w-4 text-primary" />
              {session.current_agent}
            </p>
          </CardContent>
        </Card>
        <Card className="border-subtle bg-panel">
          <CardContent className="p-4">
            <span className="text-xs text-ink-muted">Files Inspected</span>
            <p className="mt-1 text-sm font-semibold">{session.selected_files.length}</p>
          </CardContent>
        </Card>
        <Card className="border-subtle bg-panel">
          <CardContent className="p-4">
            <span className="text-xs text-ink-muted">Duration</span>
            <p className="mt-1 flex items-center gap-1.5 font-mono text-sm font-semibold">
              <Clock className="h-4 w-4 text-ink-muted" />
              {formatDuration(durationMs)}
            </p>
          </CardContent>
        </Card>
        <Card className="border-subtle bg-panel">
          <CardContent className="p-4">
            <span className="text-xs text-ink-muted">Token Usage</span>
            <p className="mt-1 font-mono text-sm font-semibold">
              {session.token_usage?.total_tokens || 0} tokens
            </p>
          </CardContent>
        </Card>
      </div>

      {session.status === "paused" && (
        <Card className="border-amber-500/40 bg-amber-500/10">
          <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4 text-xs">
            <div>
              <p className="font-semibold text-status-warning">
                Execution Paused — Free-Tier Models Exhausted
              </p>
              <p className="text-ink-secondary">
                LangGraph checkpoint preserved. Switch provider/model or wait for cooldown, then resume.
              </p>
            </div>
            <div className="flex gap-2">
              <Link to="/app/settings/ai-providers">
                <Button size="sm" variant="outline">
                  AI Provider Settings
                </Button>
              </Link>
              <Button size="sm" onClick={() => resumeMutation.mutate()}>
                Resume Execution
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {session.errors.length > 0 && (
        <Card className="border-red-500/30 bg-red-500/10">
          <CardContent className="p-4 space-y-1">
            {session.errors.map((err, idx) => (
              <div key={idx} className="flex items-center gap-2 text-xs text-status-error">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{err}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {providerEvents.length > 0 && (
        <Card className="border-subtle bg-panel">
          <CardHeader className="py-3">
            <CardTitle className="text-xs">Real-Time Gateway & Fallback Events</CardTitle>
          </CardHeader>
          <CardContent className="max-h-40 overflow-y-auto space-y-1 font-mono text-[11px]">
            {providerEvents.map((ev, i) => (
              <div key={i} className="flex items-center justify-between gap-2 text-ink-secondary">
                <span className="text-ink-primary">{ev.message}</span>
                <span className="shrink-0 text-ink-muted">{ev.timestamp}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="border-subtle bg-panel">
          <CardHeader className="py-4">
            <CardTitle>Execution Timeline</CardTitle>
            <CardDescription>Collapsible agent steps persisted in MongoDB</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5 pt-0">
            {session.execution_steps.length === 0 ? (
              <p className="py-6 text-center text-xs text-ink-muted">Waiting for steps...</p>
            ) : (
              session.execution_steps.map((st, idx) => {
                const isCollapsed = collapsedSteps[idx];
                return (
                  <div key={idx} className="rounded-md border border-subtle bg-app/60 text-xs">
                    <button
                      type="button"
                      onClick={() =>
                        setCollapsedSteps((prev) => ({ ...prev, [idx]: !prev[idx] }))
                      }
                      className="flex w-full items-center justify-between p-2.5 text-left"
                    >
                      <span className="flex items-center gap-2">
                        {st.status === "failed" ? (
                          <XCircle className="h-3.5 w-3.5 text-status-error" />
                        ) : (
                          <CheckCircle2 className="h-3.5 w-3.5 text-status-success" />
                        )}
                        <span className="font-mono font-semibold text-primary">{st.agent}</span>
                        <span className="font-medium">{st.title}</span>
                      </span>
                      {isCollapsed ? (
                        <ChevronRight className="h-3.5 w-3.5 text-ink-muted" />
                      ) : (
                        <ChevronDown className="h-3.5 w-3.5 text-ink-muted" />
                      )}
                    </button>
                    {!isCollapsed && (
                      <div className="border-t border-subtle px-3 py-2 text-ink-secondary">
                        {st.summary}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card className="border-subtle bg-panel">
            <CardHeader className="py-4">
              <CardTitle>Tool Calls ({liveTools.length})</CardTitle>
            </CardHeader>
            <CardContent className="max-h-72 overflow-y-auto space-y-2 pt-0">
              {liveTools.length === 0 ? (
                <p className="text-xs text-ink-muted">No tool calls recorded yet.</p>
              ) : (
                liveTools.map((tc, idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between rounded border border-subtle bg-app/60 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0 pr-2">
                      <div className="flex items-center gap-1.5">
                        <Terminal className="h-3 w-3 text-primary" />
                        <span className="font-mono font-medium">{tc.tool_name}</span>
                      </div>
                      <p className="truncate text-[11px] text-ink-secondary">{tc.summary}</p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="font-mono text-[11px] text-ink-muted">
                        {tc.duration_ms}ms
                      </span>
                      <Badge
                        variant={
                          tc.status === "completed"
                            ? "success"
                            : tc.status === "failed"
                            ? "destructive"
                            : "info"
                        }
                      >
                        {tc.status}
                      </Badge>
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card className="border-subtle bg-panel">
            <CardHeader className="py-4">
              <CardTitle>Inspected Files & Validation</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 pt-0 text-xs">
              <div className="flex flex-wrap gap-1.5">
                {session.selected_files.map((f) => (
                  <Badge key={f} variant="secondary" className="font-mono">
                    <FileCode2 className="h-3 w-3" />
                    {f}
                  </Badge>
                ))}
              </div>
              {session.validation_results && (
                <div className="space-y-1.5 border-t border-subtle pt-2">
                  {session.validation_results.checks.map((c, idx) => (
                    <div key={idx} className="flex items-center justify-between">
                      <span className="font-mono">{c.name}</span>
                      <Badge
                        variant={
                          c.status === "passed"
                            ? "success"
                            : c.status === "failed"
                            ? "destructive"
                            : "outline"
                        }
                      >
                        {c.status}
                      </Badge>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

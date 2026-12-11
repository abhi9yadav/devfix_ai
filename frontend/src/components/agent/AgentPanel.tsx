import React, { useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowUp,
  Bot,
  CheckCircle2,
  FileCode2,
  GitCompare,
  Loader2,
  Paperclip,
  Plus,
  RotateCcw,
  Square,
  Wrench,
  X,
} from "lucide-react";
import type { AgentSession, Issue } from "@/types/api";
import type { ProviderTimelineEvent } from "@/hooks/useAgentStream";
import { ModelSelector } from "@/components/providers/ModelSelector";
import { SeverityBadge } from "@/components/feedback/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

const QUICK_PROMPTS = [
  "Analyze this repository for bugs.",
  "Find missing input validation.",
  "Explain the detected issue.",
  "Generate a fix for this bug.",
  "Review the proposed patch.",
];

export function AgentPanel({
  sessions,
  activeSession,
  issues,
  attachedFile,
  providerEvents,
  actualProvider,
  actualModel,
  isPending,
  onSelectSession,
  onNewSession,
  onSubmitPrompt,
  onStopSession,
  onResumeSession,
  onOpenFile,
  onGenerateFix,
  onOpenFixTab,
  onClose,
}: {
  sessions: AgentSession[];
  activeSession: AgentSession | null;
  issues: Issue[];
  attachedFile: string | null;
  providerEvents: ProviderTimelineEvent[];
  actualProvider?: string;
  actualModel?: string;
  isPending: boolean;
  onSelectSession: (id: string) => void;
  onNewSession: () => void;
  onSubmitPrompt: (prompt: string) => void;
  onStopSession: () => void;
  onResumeSession: () => void;
  onOpenFile: (filePath: string, lineStart?: number, lineEnd?: number) => void;
  onGenerateFix: (issueId: string) => void;
  onOpenFixTab: (fixId: string) => void;
  onClose: () => void;
}) {
  const [prompt, setPrompt] = useState("");
  const [tab, setTab] = useState<"timeline" | "issues">("timeline");

  const handleSend = (text?: string) => {
    const val = (text ?? prompt).trim();
    if (!val || isPending) return;
    onSubmitPrompt(val);
    if (!text) setPrompt("");
  };

  return (
    <div className="flex h-full flex-col bg-sidebar">
      {/* Top Panel Header */}
      <div className="flex items-center justify-between gap-2 border-b border-subtle px-3 py-2">
        <div className="flex items-center gap-2 min-w-0">
          <Bot className="h-4 w-4 shrink-0 text-primary" />
          <span className="text-xs font-semibold">AI Agent</span>
        </div>
        <div className="flex items-center gap-1">
          <ModelSelector
            compact
            actualProvider={actualProvider}
            actualModel={actualModel}
          />
          <button
            type="button"
            onClick={onNewSession}
            className="rounded p-1 text-ink-secondary hover:bg-hover hover:text-ink-primary"
            title="New agent session"
            aria-label="New agent session"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-ink-secondary hover:bg-hover hover:text-ink-primary"
            title="Close AI panel"
            aria-label="Close AI panel"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Session Selector & Sub-tabs */}
      <div className="flex items-center justify-between gap-2 border-b border-subtle px-3 py-1.5">
        <select
          value={activeSession?.id || ""}
          onChange={(e) => e.target.value && onSelectSession(e.target.value)}
          className="h-7 min-w-0 flex-1 truncate rounded border border-subtle bg-elevated px-2 text-[11px] font-medium text-ink-primary focus:border-primary focus:outline-none"
        >
          <option value="">Select session ({sessions.length})...</option>
          {sessions.slice(0, 12).map((s) => (
            <option key={s.id} value={s.id}>
              {s.request.slice(0, 42)} ({s.status})
            </option>
          ))}
        </select>

        <div className="flex rounded border border-subtle bg-app p-0.5 text-[11px]">
          <button
            type="button"
            onClick={() => setTab("timeline")}
            className={`rounded px-2 py-0.5 ${
              tab === "timeline" ? "bg-elevated text-ink-primary" : "text-ink-muted"
            }`}
          >
            Agent
          </button>
          <button
            type="button"
            onClick={() => setTab("issues")}
            className={`rounded px-2 py-0.5 ${
              tab === "issues" ? "bg-elevated text-ink-primary" : "text-ink-muted"
            }`}
          >
            Issues ({issues.length})
          </button>
        </div>
      </div>

      {/* Scrollable Execution History / Issues */}
      <div className="flex-1 overflow-y-auto p-3 space-y-3 text-xs">
        {tab === "issues" ? (
          issues.length === 0 ? (
            <div className="py-10 text-center text-ink-muted space-y-2">
              <AlertTriangle className="mx-auto h-5 w-5 opacity-40" />
              <p>No issues detected for this repository yet.</p>
            </div>
          ) : (
            issues.map((issue) => (
              <div
                key={issue.id}
                onClick={() => onOpenFile(issue.file_path, issue.line_start, issue.line_end)}
                className="cursor-pointer rounded-md border border-subtle bg-panel p-3 space-y-2 hover:border-primary/40"
              >
                <div className="flex items-start justify-between gap-2">
                  <SeverityBadge severity={issue.severity} />
                  <Badge variant={issue.source_type === "static_analysis" ? "success" : "outline"}>
                    {issue.source_type === "static_analysis" ? "Static" : "AI"}
                  </Badge>
                </div>
                <p className="font-semibold leading-snug">{issue.title}</p>
                <p className="font-mono text-[11px] text-ink-muted">
                  {issue.file_path}:{issue.line_start}
                </p>
                <p className="text-[11px] text-ink-secondary line-clamp-2">{issue.root_cause}</p>
                <div className="flex items-center justify-between pt-1">
                  <Link
                    to={`/app/issues/${issue.id}`}
                    onClick={(e) => e.stopPropagation()}
                    className="text-[11px] text-primary hover:underline"
                  >
                    Inspect
                  </Link>
                  <Button
                    size="sm"
                    className="h-7 px-2.5 text-[11px]"
                    onClick={(e) => {
                      e.stopPropagation();
                      onGenerateFix(issue.id);
                    }}
                  >
                    <Wrench className="h-3 w-3" />
                    <span>Generate Fix</span>
                  </Button>
                </div>
              </div>
            ))
          )
        ) : !activeSession ? (
          <div className="space-y-3 py-4">
            <div className="rounded-md border border-subtle bg-panel p-3 space-y-1.5">
              <p className="font-semibold text-ink-primary">Autonomous Engineering Assistant</p>
              <p className="text-ink-secondary leading-relaxed">
                Start a repository scan, ask about the open file, or pick a prompt below.
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {QUICK_PROMPTS.map((qp) => (
                <button
                  key={qp}
                  type="button"
                  onClick={() => handleSend(qp)}
                  className="rounded-md border border-subtle bg-panel px-2.5 py-1 text-[11px] text-ink-secondary hover:border-primary/50 hover:text-ink-primary"
                >
                  {qp}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            {/* Active Session Card */}
            <div className="rounded-md border border-subtle bg-panel p-3 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <Badge
                  variant={
                    activeSession.status === "completed" || activeSession.status === "awaiting_approval"
                      ? "success"
                      : activeSession.status === "running"
                      ? "info"
                      : activeSession.status === "paused"
                      ? "warning"
                      : "destructive"
                  }
                >
                  {activeSession.status.replace(/_/g, " ")}
                </Badge>
                <div className="flex items-center gap-1">
                  {activeSession.status === "running" && (
                    <Button size="sm" variant="destructive" className="h-6 px-2 text-[11px]" onClick={onStopSession}>
                      <Square className="h-2.5 w-2.5" />
                      <span>Stop</span>
                    </Button>
                  )}
                  {activeSession.status === "paused" && (
                    <Button size="sm" className="h-6 px-2 text-[11px]" onClick={onResumeSession}>
                      <RotateCcw className="h-2.5 w-2.5" />
                      <span>Resume</span>
                    </Button>
                  )}
                </div>
              </div>
              <p className="font-medium text-ink-primary">{activeSession.request}</p>
              {activeSession.source_mode === "recorded_demo_fallback" && (
                <Badge variant="warning" className="text-[10px]">
                  Recorded Demo Walkthrough (live AI unavailable or budget reached)
                </Badge>
              )}
              {activeSession.status === "running" && (
                <div className="flex items-center gap-1.5 text-[11px] text-primary">
                  <Loader2 className="h-3 w-3 animate-spin" />
                  <span>Active agent: {activeSession.current_agent}</span>
                </div>
              )}
            </div>

            {/* Execution Timeline Steps */}
            <div className="space-y-1.5">
              {activeSession.execution_steps.map((step, i) => (
                <div key={i} className="flex items-start gap-2 rounded-md border border-subtle bg-panel/70 p-2.5">
                  <CheckCircle2
                    className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${
                      step.status === "failed" ? "text-status-error" : "text-status-success"
                    }`}
                  />
                  <div className="min-w-0">
                    <p className="font-medium">
                      <span className="font-mono text-primary">{step.agent}</span> · {step.title}
                    </p>
                    <p className="text-[11px] text-ink-secondary">{step.summary}</p>
                  </div>
                </div>
              ))}
            </div>

            {/* Live Gateway / Fallback Events */}
            {providerEvents.length > 0 && (
              <div className="rounded-md border border-subtle bg-app p-2.5 space-y-1 font-mono text-[11px]">
                <p className="text-[10px] font-semibold uppercase text-ink-muted">Model Routing</p>
                {providerEvents.slice(-5).map((ev, idx) => (
                  <p key={idx} className="text-ink-secondary truncate" title={ev.message}>
                    {ev.message}
                  </p>
                ))}
              </div>
            )}

            {/* Patch Ready Card */}
            {activeSession.fix_id && (
              <div className="rounded-md border border-primary/40 bg-primary/10 p-3 space-y-2">
                <p className="font-semibold text-ink-primary">Proposed Fix Ready</p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    className="h-7 text-xs"
                    onClick={() => onOpenFixTab(activeSession.fix_id!)}
                  >
                    <GitCompare className="h-3.5 w-3.5" />
                    <span>Open Diff Tab</span>
                  </Button>
                  <Link to={`/app/fixes/${activeSession.fix_id}`}>
                    <Button size="sm" variant="outline" className="h-7 text-xs">
                      Full Review →
                    </Button>
                  </Link>
                </div>
              </div>
            )}

            {/* Detected Issue Shortcut Cards */}
            {activeSession.status === "awaiting_issue_selection" && issues.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-[10px] font-semibold uppercase text-ink-muted">
                  Top Detected Issues
                </p>
                {issues.slice(0, 3).map((iss) => (
                  <div
                    key={iss.id}
                    className="rounded-md border border-subtle bg-panel p-2.5 space-y-1.5"
                  >
                    <div className="flex items-center justify-between">
                      <SeverityBadge severity={iss.severity} />
                      <button
                        type="button"
                        onClick={() => onOpenFile(iss.file_path, iss.line_start)}
                        className="font-mono text-[10px] text-ink-muted hover:text-primary"
                      >
                        {iss.file_path}:{iss.line_start}
                      </button>
                    </div>
                    <p className="font-medium">{iss.title}</p>
                    <Button
                      size="sm"
                      className="h-7 w-full text-xs"
                      onClick={() => onGenerateFix(iss.id)}
                    >
                      Review / Generate Fix
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Pinned Bottom Prompt Input */}
      <div className="shrink-0 border-t border-subtle p-2.5 bg-sidebar space-y-1.5">
        {attachedFile && (
          <div className="flex items-center gap-1.5 text-[11px] text-ink-secondary">
            <Paperclip className="h-3 w-3 text-primary" />
            <FileCode2 className="h-3 w-3" />
            <span className="truncate font-mono">{attachedFile}</span>
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
          className="relative"
        >
          <textarea
            rows={2}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder="Ask DevFix AI..."
            className="w-full resize-none rounded-md border border-subtle bg-panel py-2 pl-2.5 pr-9 text-xs text-ink-primary placeholder:text-ink-muted focus:outline-none focus:ring-1 focus:ring-ring"
          />
          <button
            type="submit"
            disabled={!prompt.trim() || isPending}
            aria-label="Send prompt"
            className="absolute bottom-2 right-2 flex h-6 w-6 items-center justify-center rounded bg-primary text-primary-foreground disabled:opacity-40"
          >
            {isPending ? <Loader2 className="h-3 w-3 animate-spin" /> : <ArrowUp className="h-3 w-3" />}
          </button>
        </form>
      </div>
    </div>
  );
}

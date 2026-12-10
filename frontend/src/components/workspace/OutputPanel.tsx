import React, { useState } from "react";
import { ChevronDown, ChevronUp, Maximize2, Minimize2, Trash2, X } from "lucide-react";
import type { AgentSession, Issue, ToolCallLog } from "@/types/api";
import { Badge } from "@/components/ui/badge";

export function OutputPanel({
  activeTab,
  session,
  toolLogs,
  issues,
  onSelectTab,
  onSelectProblem,
  onClose,
}: {
  activeTab: "activity" | "tools" | "validation" | "problems";
  session: AgentSession | null;
  toolLogs: ToolCallLog[];
  issues: Issue[];
  onSelectTab: (tab: "activity" | "tools" | "validation" | "problems") => void;
  onSelectProblem: (issue: Issue) => void;
  onClose: () => void;
}) {
  const [maximized, setMaximized] = useState(false);
  const [clearedAt, setClearedAt] = useState<number>(0);

  const visibleTools = toolLogs.filter((_, i) => i >= clearedAt);

  return (
    <div
      className={`flex flex-col border-t border-subtle bg-sidebar ${
        maximized ? "h-80" : "h-48"
      }`}
    >
      <div className="flex h-8 shrink-0 items-center justify-between border-b border-subtle px-3">
        <div className="flex items-center gap-3 text-[11px]">
          {(
            [
              { id: "activity", label: "Activity" },
              { id: "tools", label: `Tool Logs (${visibleTools.length})` },
              { id: "validation", label: "Validation" },
              { id: "problems", label: `Problems (${issues.length})` },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => onSelectTab(t.id)}
              className={`border-b-2 py-1.5 font-medium transition-colors ${
                activeTab === t.id
                  ? "border-primary text-ink-primary"
                  : "border-transparent text-ink-muted hover:text-ink-secondary"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setClearedAt(toolLogs.length)}
            className="rounded p-1 text-ink-muted hover:bg-hover hover:text-ink-primary"
            title="Clear displayed logs"
          >
            <Trash2 className="h-3 w-3" />
          </button>
          <button
            type="button"
            onClick={() => setMaximized((v) => !v)}
            className="rounded p-1 text-ink-muted hover:bg-hover hover:text-ink-primary"
            title={maximized ? "Restore height" : "Maximize output"}
          >
            {maximized ? <Minimize2 className="h-3 w-3" /> : <Maximize2 className="h-3 w-3" />}
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-ink-muted hover:bg-hover hover:text-ink-primary"
            title="Collapse output panel"
          >
            <X className="h-3 w-3" />
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-3 font-mono text-[11px]">
        {activeTab === "activity" && (
          <div className="space-y-1">
            {(session?.execution_steps || []).length === 0 ? (
              <p className="text-ink-muted">No agent activity recorded in this session.</p>
            ) : (
              session!.execution_steps.map((st, idx) => (
                <div key={idx} className="flex items-center justify-between gap-3 text-ink-secondary">
                  <span>
                    [{st.agent}] {st.title} — {st.summary}
                  </span>
                  <span className="shrink-0 text-ink-muted">{new Date(st.timestamp).toLocaleTimeString()}</span>
                </div>
              ))
            )}
          </div>
        )}

        {activeTab === "tools" && (
          <div className="space-y-1">
            {visibleTools.length === 0 ? (
              <p className="text-ink-muted">No tool logs.</p>
            ) : (
              visibleTools.map((tc, idx) => (
                <div key={idx} className="flex items-center justify-between gap-2 text-ink-secondary">
                  <span className="truncate">
                    <span className="text-primary">{tc.tool_name}</span>: {tc.summary}
                  </span>
                  <span className="shrink-0 text-ink-muted">
                    {tc.duration_ms}ms ({tc.status})
                  </span>
                </div>
              ))
            )}
          </div>
        )}

        {activeTab === "validation" && (
          <div className="space-y-1.5">
            {!session?.validation_results ? (
              <p className="text-ink-muted">No patch validation checks run in this session yet.</p>
            ) : (
              session.validation_results.checks.map((chk, idx) => (
                <div key={idx} className="flex items-center justify-between gap-2">
                  <span>
                    {chk.name}: <span className="text-ink-secondary">{chk.details}</span>
                  </span>
                  <Badge
                    variant={
                      chk.status === "passed"
                        ? "success"
                        : chk.status === "failed"
                        ? "destructive"
                        : "outline"
                    }
                  >
                    {chk.status}
                  </Badge>
                </div>
              ))
            )}
          </div>
        )}

        {activeTab === "problems" && (
          <div className="space-y-1">
            {issues.length === 0 ? (
              <p className="text-ink-muted">0 problems detected.</p>
            ) : (
              issues.map((iss) => (
                <button
                  key={iss.id}
                  type="button"
                  onClick={() => onSelectProblem(iss)}
                  className="flex w-full items-center justify-between rounded px-2 py-1 text-left hover:bg-hover"
                >
                  <span className="truncate">
                    [{iss.severity.toUpperCase()}] {iss.file_path}:{iss.line_start} — {iss.title}
                  </span>
                </button>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export function WorkspaceStatusBar({
  branch,
  language,
  isDemo,
  agentStatus,
  providerModel,
  durationText,
  onToggleOutput,
  outputOpen,
}: {
  branch: string;
  language: string;
  isDemo: boolean;
  agentStatus?: string;
  providerModel: string;
  durationText?: string;
  onToggleOutput: () => void;
  outputOpen: boolean;
}) {
  return (
    <div className="flex h-6 shrink-0 items-center justify-between border-t border-subtle bg-sidebar px-3 font-mono text-[11px] text-ink-muted">
      <div className="flex items-center gap-3 truncate">
        <span>{branch || "main"}</span>
        <span>{language}</span>
        <span>{isDemo ? "Demo (Read-Only)" : "GitHub Connected"}</span>
      </div>

      <div className="flex items-center gap-3">
        {durationText && <span className="hidden sm:inline">{durationText}</span>}
        <span className="hidden md:inline">{providerModel}</span>
        <span className="flex items-center gap-1.5">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              agentStatus === "running" ? "bg-primary animate-pulse" : "bg-status-success"
            }`}
          />
          <span>{agentStatus === "running" ? "Agent running" : "Ready"}</span>
        </span>
        <button
          type="button"
          onClick={onToggleOutput}
          className="inline-flex items-center gap-0.5 hover:text-ink-primary"
        >
          <span>Output</span>
          {outputOpen ? <ChevronDown className="h-3 w-3" /> : <ChevronUp className="h-3 w-3" />}
        </button>
      </div>
    </div>
  );
}

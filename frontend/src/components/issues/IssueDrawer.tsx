import React from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CheckCircle2, Code2, EyeOff, Loader2, Wrench, X } from "lucide-react";
import { issueService } from "@/services/issueService";
import { useUIStore } from "@/stores/uiStore";
import { useWorkspaceStore } from "@/stores/workspaceStore";
import { SeverityBadge } from "@/components/feedback/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export function IssueDrawer({ issueId }: { issueId: string }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const closeDrawer = useUIStore((s) => s.closeDrawer);
  const openTab = useWorkspaceStore((s) => s.openTab);

  const issueQuery = useQuery({
    queryKey: ["issue", issueId],
    queryFn: () => issueService.get(issueId),
  });

  const fixMutation = useMutation({
    mutationFn: () => issueService.generateFix(issueId),
    onSuccess: (res) => {
      closeDrawer();
      toast.success("Fix generation session started");
      navigate(`/app/agents/${res.session_id}`);
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Failed to start fix"),
  });

  const statusMutation = useMutation({
    mutationFn: (status: "resolved" | "dismissed") => issueService.updateStatus(issueId, status),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["issues"] });
      qc.invalidateQueries({ queryKey: ["issue", issueId] });
      toast.success("Issue status updated");
    },
  });

  const issue = issueQuery.data;

  return (
    <div className="flex h-full flex-col bg-panel text-ink-primary">
      <div className="flex items-center justify-between border-b border-subtle px-4 py-3">
        <h2 className="text-sm font-semibold">Issue Details</h2>
        <button
          type="button"
          onClick={closeDrawer}
          className="rounded p-1 text-ink-secondary hover:bg-hover hover:text-ink-primary"
          aria-label="Close drawer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
        {issueQuery.isLoading ? (
          <div className="flex justify-center py-12">
            <Loader2 className="h-5 w-5 animate-spin text-primary" />
          </div>
        ) : !issue ? (
          <p className="text-ink-muted">Issue not found.</p>
        ) : (
          <>
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <SeverityBadge severity={issue.severity} />
                <Badge variant={issue.source_type === "static_analysis" ? "success" : "outline"}>
                  {issue.source_type === "static_analysis" ? "Confirmed Static" : "AI Hypothesis"}
                </Badge>
                <Badge variant="secondary">{issue.status}</Badge>
              </div>
              <h3 className="text-base font-semibold leading-snug">{issue.title}</h3>
              <p className="font-mono text-[11px] text-ink-muted">
                {issue.file_path}:{issue.line_start}-{issue.line_end} • Confidence{" "}
                {Math.round(issue.confidence * 100)}%
              </p>
            </div>

            <div className="space-y-1">
              <p className="font-semibold text-ink-primary">Description</p>
              <p className="text-ink-secondary leading-relaxed">{issue.description}</p>
            </div>

            <div className="space-y-1">
              <p className="font-semibold text-ink-primary">Root Cause</p>
              <p className="text-ink-secondary leading-relaxed">{issue.root_cause}</p>
            </div>

            <div className="space-y-1">
              <p className="font-semibold text-ink-primary">Evidence</p>
              <pre className="overflow-x-auto rounded-md border border-subtle bg-app p-2.5 font-mono text-[11px]">
                {issue.evidence || "N/A"}
              </pre>
            </div>

            <div className="space-y-1">
              <p className="font-semibold text-ink-primary">Recommended Solution</p>
              <p className="text-ink-secondary leading-relaxed">{issue.recommended_solution}</p>
            </div>

            <div className="space-y-1">
              <p className="font-semibold text-ink-primary">Estimated Impact</p>
              <p className="text-ink-secondary">{issue.estimated_impact}</p>
            </div>
          </>
        )}
      </div>

      {issue && (
        <div className="flex flex-wrap items-center gap-2 border-t border-subtle p-3 bg-sidebar">
          <Button
            size="sm"
            onClick={() => fixMutation.mutate()}
            disabled={fixMutation.isPending}
          >
            <Wrench className="h-3.5 w-3.5" />
            <span>Generate Fix</span>
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              openTab(issue.repository_id, {
                id: `file:${issue.file_path}`,
                kind: "file",
                title: issue.file_path.split("/").pop() || issue.file_path,
                resourceId: issue.file_path,
                lineStart: issue.line_start,
                lineEnd: issue.line_end,
              });
              closeDrawer();
              navigate(`/app/repositories/${issue.repository_id}/workspace`);
            }}
          >
            <Code2 className="h-3.5 w-3.5" />
            <span>Open in Workspace</span>
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => statusMutation.mutate("resolved")}
          >
            <CheckCircle2 className="h-3.5 w-3.5 text-status-success" />
            <span>Resolve</span>
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => statusMutation.mutate("dismissed")}
          >
            <EyeOff className="h-3.5 w-3.5" />
            <span>Dismiss</span>
          </Button>
        </div>
      )}
    </div>
  );
}

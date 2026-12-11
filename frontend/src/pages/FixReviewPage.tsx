import React, { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileCode2,
  GitBranch,
  GitPullRequest,
  Loader2,
  MessageSquare,
  RefreshCw,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  X,
  XCircle,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useUIStore } from "@/stores/uiStore";
import { demoService } from "@/services/demoService";
import { fixService } from "@/services/fixService";
import { repositoryService } from "@/services/repositoryService";
import { issueService } from "@/services/issueService";
import { useRepository } from "@/hooks/useRepositories";
import { CodeDiffEditor } from "@/components/editor/CodeEditor";
import { ErrorState, LoadingSkeleton } from "@/components/feedback/FeedbackStates";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";

export function FixReviewPage() {
  const { isDemoUser } = useAuth();
  const openModal = useUIStore((s) => s.openModal);
  const { fixId } = useParams<{ fixId: string }>();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const [sideBySide, setSideBySide] = useState(true);
  const [reviseOpen, setReviseOpen] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [prModalOpen, setPrModalOpen] = useState(false);
  const [prTitle, setPrTitle] = useState("");
  const [prBody, setPrBody] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const fixQuery = useQuery({
    queryKey: ["fix", fixId],
    queryFn: () => fixService.get(fixId!),
    enabled: Boolean(fixId),
  });

  const fix = fixQuery.data;
  const repoQuery = useRepository(fix?.repository_id);
  const issueQuery = useQuery({
    queryKey: ["issue", fix?.issue_id],
    queryFn: () => issueService.get(fix!.issue_id),
    enabled: Boolean(fix?.issue_id),
  });
  const permsQuery = useQuery({
    queryKey: ["repository-permissions", fix?.repository_id],
    queryFn: () => repositoryService.getPermissions(fix!.repository_id),
    enabled: Boolean(fix?.repository_id),
  });

  const approveMutation = useMutation({
    mutationFn: () => fixService.approve(fixId!),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["fix", fixId] });
      toast.success("Fix approved for Pull Request");
    },
    onError: (err) => {
      const msg = err instanceof Error ? err.message : "Approval failed";
      setErrorMsg(msg);
      toast.error(msg);
    },
  });

  const rejectMutation = useMutation({
    mutationFn: () => fixService.reject(fixId!),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["fix", fixId] });
      toast.info("Fix rejected");
    },
  });

  const revalidateMutation = useMutation({
    mutationFn: () => fixService.validate(fixId!),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["fix", fixId] });
      toast.success("Validation completed");
    },
  });

  const reviseMutation = useMutation({
    mutationFn: () => fixService.revise(fixId!, feedback),
    onSuccess: (res) => {
      toast.success("Revision workflow started");
      navigate(`/app/agents/${res.session_id}`);
    },
    onError: (err) => setErrorMsg(err instanceof Error ? err.message : "Revision request failed"),
  });

  const createPRMutation = useMutation({
    mutationFn: () => {
      const demoFlow = Boolean(repoQuery.data?.is_demo || isDemoUser || fixQuery.data?.is_demo);
      return demoFlow
        ? demoService.createDemoPullRequest(fixId!, { title: prTitle, body: prBody })
        : fixService.createPullRequest(fixId!, { title: prTitle, body: prBody });
    },
    onSuccess: (pr) => {
      setPrModalOpen(false);
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["fix", fixId] });
      qc.invalidateQueries({ queryKey: ["pull-requests"] });
      qc.invalidateQueries({ queryKey: ["demo-session"] });
      toast.success(
        pr.is_demo
          ? `Simulated Demo Pull Request #${pr.pr_number} created`
          : `Opened Pull Request #${pr.pr_number}`
      );
    },
    onError: (err) => {
      const msg = err instanceof Error ? err.message : "PR creation failed";
      setErrorMsg(msg);
      toast.error(msg);
    },
  });

  if (fixQuery.isLoading) {
    return (
      <div className="mx-auto max-w-7xl p-6">
        <LoadingSkeleton rows={6} />
      </div>
    );
  }

  if (fixQuery.error || !fix) {
    return (
      <div className="mx-auto max-w-7xl p-6">
        <ErrorState
          message={fixQuery.error instanceof Error ? fixQuery.error.message : "Fix not found"}
          onRetry={() => fixQuery.refetch()}
        />
      </div>
    );
  }

  const repo = repoQuery.data;
  const issue = issueQuery.data;
  const isApproved = fix.approval_status === "approved";
  const isDemoFlow = Boolean(repo?.is_demo || isDemoUser || fix.is_demo);
  const alreadyHasPR = Boolean(fix.pull_request_url || fix.pull_request_number);
  const canCreatePR = isApproved && !alreadyHasPR && (isDemoFlow || Boolean(permsQuery.data?.can_push));
  const branchName = isDemoFlow ? `devfix/demo-fix-${fix.id.slice(-6)}` : `devfix/fix-${fix.id.slice(-6)}`;
  const commitMessagePreview = `${isDemoFlow ? "fix(demo)" : "fix"}: ${(issue?.title || "Automated bug fix").slice(0, 72)}\n\nValidated patch generated by DevFix AI.`;

  const openPRModal = () => {
    setPrTitle(`[DevFix AI] ${issue?.title || "Automated bug fix"}`);
    setPrBody(
      `## DevFix AI Automated Remediation\n\n` +
        `**Issue:** ${issue?.title || fix.issue_id}\n` +
        `**Target File:** \`${fix.file_path}\`\n\n` +
        `### Fix Explanation\n${fix.fix_explanation}\n\n` +
        `### Validation\n${fix.validation_results.summary}\n`
    );
    setPrModalOpen(true);
  };

  return (
    <div className="mx-auto max-w-7xl space-y-5 p-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-subtle pb-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-semibold tracking-tight">
              {issue?.title || "Fix Review"}
            </h1>
            <Badge
              variant={
                fix.approval_status === "approved"
                  ? "success"
                  : fix.approval_status === "rejected" || fix.approval_status === "stale"
                  ? "destructive"
                  : "warning"
              }
            >
              {fix.approval_status.replace(/_/g, " ")}
            </Badge>
            {repo?.is_demo && <Badge variant="warning">DEMO • Simulated PR Mode</Badge>}
            {fix.source_mode === "recorded_demo_fallback" && (
              <Badge variant="outline">Recorded Demo Walkthrough</Badge>
            )}
          </div>
          <p className="font-mono text-xs text-ink-secondary">
            {repo?.full_name || fix.repository_id} •{" "}
            <GitBranch className="inline h-3 w-3" /> {repo?.default_branch || "main"} @{" "}
            {fix.base_commit_sha.slice(0, 7)} • {fix.changed_files.length || 1} file changed
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => revalidateMutation.mutate()}
            disabled={revalidateMutation.isPending}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Re-validate</span>
          </Button>
          <Button size="sm" variant="outline" onClick={() => setReviseOpen((v) => !v)}>
            <MessageSquare className="h-3.5 w-3.5" />
            <span>Request Changes</span>
          </Button>
          <Button
            size="sm"
            variant="destructive"
            onClick={() => rejectMutation.mutate()}
            disabled={rejectMutation.isPending || alreadyHasPR}
          >
            <ThumbsDown className="h-3.5 w-3.5" />
            <span>Reject Fix</span>
          </Button>
          <Button
            size="sm"
            variant={isApproved ? "secondary" : "default"}
            onClick={() => approveMutation.mutate()}
            disabled={approveMutation.isPending || isApproved || alreadyHasPR}
          >
            <ThumbsUp className="h-3.5 w-3.5" />
            <span>{isApproved ? "Approved" : "Approve Fix"}</span>
          </Button>
          <Button
            size="sm"
            className="bg-emerald-600 text-white hover:bg-emerald-700"
            onClick={openPRModal}
            disabled={!canCreatePR}
            title={
              !isApproved
                ? "Approve the exact patch first"
                : !isDemoFlow && !permsQuery.data?.can_push
                ? permsQuery.data?.reason || "GitHub push permission required"
                : isDemoFlow
                ? "Preview simulated Demo Pull Request"
                : "Create branch and Pull Request"
            }
          >
            <GitPullRequest className="h-3.5 w-3.5" />
            <span>{isDemoFlow ? "Preview Demo Pull Request" : "Create Pull Request"}</span>
          </Button>
        </div>
      </div>

      {fix.approval_status === "stale" && (
        <div className="flex items-center gap-2 rounded-md border border-red-500/30 bg-red-500/10 p-3 text-xs text-status-error">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>
            The repository base commit changed after patch generation. Previous approval was invalidated—please request a revision or regenerate the fix.
          </span>
        </div>
      )}

      {errorMsg && (
        <div className="flex items-center gap-2 rounded-md border border-red-500/30 bg-red-500/10 p-3 text-xs text-status-error">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {(fix.pull_request_url || (isDemoFlow && fix.pull_request_number)) && (
        <Card className="border-emerald-500/30 bg-emerald-500/10">
          <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4 text-xs">
            <div className="flex flex-wrap items-center gap-2 text-status-success">
              <GitPullRequest className="h-4 w-4" />
              {fix.pull_request_url ? (
                <span>
                  Pull Request #{fix.pull_request_number} opened on branch{" "}
                  <code className="font-mono">{fix.branch_name}</code>
                </span>
              ) : (
                <span>
                  <Badge variant="warning" className="mr-2">Demo Pull Request</Badge>
                  Simulated PR #{fix.pull_request_number} on branch{" "}
                  <code className="font-mono">{fix.branch_name || branchName}</code> (no external GitHub repo modified)
                </span>
              )}
            </div>
            {fix.pull_request_url ? (
              <a href={fix.pull_request_url} target="_blank" rel="noreferrer">
                <Button size="sm" variant="outline">
                  <span>View on GitHub</span>
                  <ExternalLink className="h-3.5 w-3.5" />
                </Button>
              </a>
            ) : (
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  isDemoUser ? openModal({ type: "upgrade_demo" }) : navigate("/app/settings/github")
                }
              >
                <span>Connect your GitHub account to create a real pull request</span>
              </Button>
            )}
          </CardContent>
        </Card>
      )}

      {reviseOpen && (
        <Card className="border-subtle bg-panel">
          <CardHeader className="py-3">
            <CardTitle className="text-sm">Request Changes</CardTitle>
            <CardDescription>
              Provide revision instructions to rerun Fix Generation on this issue.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <textarea
              rows={3}
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
              placeholder="Describe what should be updated in the patch..."
              className="w-full rounded-md border border-subtle bg-app p-2.5 text-xs"
            />
            <div className="flex gap-2">
              <Button
                size="sm"
                onClick={() => reviseMutation.mutate()}
                disabled={feedback.trim().length < 3 || reviseMutation.isPending}
              >
                Submit Revision
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setReviseOpen(false)}>
                Cancel
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* 3-Region Review Workspace */}
      <div className="grid gap-4 lg:grid-cols-12">
        {/* Left: Changed File Tree */}
        <Card className="border-subtle bg-panel lg:col-span-3">
          <CardHeader className="border-b border-subtle py-3">
            <CardTitle className="text-xs uppercase tracking-wider text-ink-muted">
              Changed Files
            </CardTitle>
          </CardHeader>
          <CardContent className="p-2 space-y-1 text-xs">
            {(fix.changed_files.length > 0
              ? fix.changed_files
              : [{ path: fix.file_path, additions: 0, deletions: 0 }]
            ).map((cf) => (
              <div
                key={cf.path}
                className="flex items-center justify-between rounded bg-elevated px-2.5 py-2 font-mono"
              >
                <span className="flex min-w-0 items-center gap-1.5">
                  <FileCode2 className="h-3.5 w-3.5 shrink-0 text-primary" />
                  <span className="truncate">{cf.path}</span>
                </span>
                <span className="ml-2 shrink-0 text-[11px]">
                  <span className="text-status-success">+{cf.additions}</span>{" "}
                  <span className="text-status-error">-{cf.deletions}</span>
                </span>
              </div>
            ))}
          </CardContent>
        </Card>

        {/* Center: Monaco Diff Editor */}
        <Card className="overflow-hidden border-subtle bg-panel lg:col-span-6">
          <div className="flex items-center justify-between border-b border-subtle px-3 py-2 text-xs">
            <span className="font-mono">{fix.file_path}</span>
            <div className="flex items-center gap-1">
              <Button
                size="sm"
                variant={sideBySide ? "secondary" : "ghost"}
                className="h-6 px-2 text-[11px]"
                onClick={() => setSideBySide(true)}
              >
                Side-by-Side
              </Button>
              <Button
                size="sm"
                variant={!sideBySide ? "secondary" : "ghost"}
                className="h-6 px-2 text-[11px]"
                onClick={() => setSideBySide(false)}
              >
                Unified
              </Button>
            </div>
          </div>
          <div className="h-[480px]">
            <CodeDiffEditor
              filePath={fix.file_path}
              original={fix.original_code}
              modified={fix.modified_code}
              sideBySide={sideBySide}
            />
          </div>
        </Card>

        {/* Right: Root Cause, Validation & Review */}
        <div className="space-y-4 lg:col-span-3">
          <Card className="border-subtle bg-panel">
            <CardHeader className="py-3">
              <CardTitle className="text-xs">Root Cause & Fix Summary</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs text-ink-secondary">
              {issue?.root_cause && (
                <p>
                  <strong className="text-ink-primary">Root Cause:</strong> {issue.root_cause}
                </p>
              )}
              <p>
                <strong className="text-ink-primary">Patch:</strong> {fix.fix_explanation}
              </p>
            </CardContent>
          </Card>

          <Card className="border-subtle bg-panel">
            <CardHeader className="py-3">
              <CardTitle className="text-xs">Validation Results</CardTitle>
              <CardDescription>{fix.validation_results.summary}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-1.5 text-xs">
              {fix.validation_results.checks.map((chk, idx) => (
                <div key={idx} className="rounded border border-subtle bg-app/50 p-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-medium">{chk.name}</span>
                    {chk.status === "passed" ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-status-success" />
                    ) : chk.status === "failed" ? (
                      <XCircle className="h-3.5 w-3.5 text-status-error" />
                    ) : (
                      <Badge variant="outline">skipped</Badge>
                    )}
                  </div>
                  <p className="mt-0.5 text-[11px] text-ink-muted">{chk.details}</p>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card className="border-subtle bg-panel">
            <CardHeader className="flex flex-row items-center justify-between py-3">
              <CardTitle className="text-xs">Review & Risk</CardTitle>
              <Badge
                variant={
                  fix.review_results.risk_level === "low"
                    ? "success"
                    : fix.review_results.risk_level === "medium"
                    ? "warning"
                    : "destructive"
                }
              >
                {fix.review_results.risk_level} risk
              </Badge>
            </CardHeader>
            <CardContent className="space-y-2 text-xs text-ink-secondary">
              <div className="flex items-center gap-1.5 text-ink-primary">
                <ShieldCheck className="h-3.5 w-3.5 text-primary" />
                <span>Addresses issue: {fix.review_results.addresses_issue ? "Yes" : "No"}</span>
              </div>
              <p>{fix.review_results.summary}</p>
              <Link
                to={`/app/agents/${fix.session_id}`}
                className="inline-block text-primary hover:underline"
              >
                View originating agent session →
              </Link>
            </CardContent>
          </Card>
        </div>
      </div>

      {/* Create Pull Request Confirmation Modal */}
      {prModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-[2px] p-4">
          <div className="fixed inset-0" onClick={() => setPrModalOpen(false)} />
          <div
            role="dialog"
            aria-modal="true"
            className="relative z-10 w-full max-w-lg rounded-lg border border-subtle bg-panel p-5 text-ink-primary shadow-2xl space-y-4 text-xs"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold">
                  {isDemoFlow ? "Demo Pull Request Preview" : "Confirm Pull Request Creation"}
                </h2>
                {isDemoFlow && <Badge variant="warning">Simulated</Badge>}
              </div>
              <button
                type="button"
                onClick={() => setPrModalOpen(false)}
                className="rounded p-1 hover:bg-hover"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {isDemoFlow && (
              <div className="rounded border border-amber-500/30 bg-amber-500/10 p-2.5 text-[11px] text-status-warning">
                Demo mode creates an isolated simulated Pull Request record only. No branches or PRs are pushed to GitHub.
              </div>
            )}

            <div className="grid grid-cols-2 gap-2 rounded-md border border-subtle bg-app p-3 font-mono text-[11px]">
              <div>
                <span className="text-ink-muted">Source Branch</span>
                <p className="text-primary">{branchName}</p>
              </div>
              <div>
                <span className="text-ink-muted">Target Branch</span>
                <p>{repo?.default_branch || "main"}</p>
              </div>
            </div>

            <div className="rounded-md border border-subtle bg-app p-3 space-y-1 text-[11px]">
              <span className="text-ink-muted font-medium">Proposed Commit Message & Changed Files</span>
              <p className="font-mono whitespace-pre-wrap text-ink-primary">{commitMessagePreview}</p>
              <p className="text-ink-muted font-mono pt-1">
                {(fix.changed_files || [{ path: fix.file_path, additions: 0, deletions: 0 }])
                  .map((cf) => `${cf.path} (+${cf.additions}/-${cf.deletions})`)
                  .join(", ")}
              </p>
            </div>

            <div className="space-y-1.5">
              <label className="font-medium">Pull Request Title</label>
              <Input value={prTitle} onChange={(e) => setPrTitle(e.target.value)} />
            </div>

            <div className="space-y-1.5">
              <label className="font-medium">Description</label>
              <textarea
                rows={5}
                value={prBody}
                onChange={(e) => setPrBody(e.target.value)}
                className="w-full rounded-md border border-subtle bg-app p-2.5 font-mono text-[11px]"
              />
            </div>

            <div className="flex items-center justify-between pt-2">
              <span className="text-status-success">✓ Human approval verified</span>
              <div className="flex gap-2">
                <Button variant="ghost" size="sm" onClick={() => setPrModalOpen(false)}>
                  Cancel
                </Button>
                <Button
                  size="sm"
                  className="bg-emerald-600 text-white hover:bg-emerald-700"
                  disabled={createPRMutation.isPending || !prTitle.trim()}
                  onClick={() => createPRMutation.mutate()}
                >
                  {createPRMutation.isPending ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <GitPullRequest className="h-3.5 w-3.5" />
                  )}
                  <span>{isDemoFlow ? "Create Demo Pull Request" : "Create Pull Request"}</span>
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

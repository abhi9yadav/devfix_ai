import React from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Bot,
  Eye,
  FolderGit2,
  Loader2,
  RotateCcw,
  ScanSearch,
  Sparkles,
  UserPlus,
  X,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useUIStore } from "@/stores/uiStore";
import { useWorkspaceStore } from "@/stores/workspaceStore";
import { demoService } from "@/services/demoService";
import { repositoryService } from "@/services/repositoryService";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

export function DemoBanner() {
  const { isDemoUser } = useAuth();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const dismissed = useUIStore((s) => s.demoBannerDismissed);
  const setDismissed = useUIStore((s) => s.setDemoBannerDismissed);
  const openModal = useUIStore((s) => s.openModal);
  const resetWorkspace = useWorkspaceStore((s) => s.resetRepoWorkspace);

  const demoQuery = useQuery({
    queryKey: ["demo-session"],
    queryFn: demoService.getSession,
    enabled: isDemoUser,
    refetchInterval: 30000,
  });

  const scanMutation = useMutation({
    mutationFn: (repoId: string) =>
      repositoryService.startScan(
        repoId,
        "Analyze this repository for bugs, missing input validation, boundary errors, and async safety issues."
      ),
    onSuccess: (scan) => {
      qc.invalidateQueries({ queryKey: ["demo-session"] });
      qc.invalidateQueries({ queryKey: ["agent-sessions"] });
      qc.invalidateQueries({ queryKey: ["repositories"] });
      toast.success("Demo repository scan started");
      if (scan.session_id) navigate(`/app/agents/${scan.session_id}`);
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Failed to start scan"),
  });

  const exampleFixMutation = useMutation({
    mutationFn: demoService.getExampleFix,
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["demo-session"] });
      qc.invalidateQueries({ queryKey: ["issues"] });
      navigate(`/app/fixes/${res.fix_id}`);
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Failed to load example fix"),
  });

  const resetMutation = useMutation({
    mutationFn: demoService.reset,
    onSuccess: (fresh) => {
      if (fresh.demo_repository?.id) {
        resetWorkspace(fresh.demo_repository.id);
      }
      qc.invalidateQueries();
      toast.success("Demo workspace reset to initial state");
      navigate("/app/dashboard");
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Failed to reset demo"),
  });

  if (!isDemoUser || dismissed) return null;

  const demo = demoQuery.data;
  const demoRepoId = demo?.demo_repository?.id;

  return (
    <div className="border-b border-primary/30 bg-primary/5 px-4 py-2.5 text-xs">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2.5">
        <div className="flex min-w-0 items-start gap-2.5 sm:items-center">
          <Badge variant="default" className="shrink-0">
            <Sparkles className="h-3 w-3" />
            Demo Workspace
          </Badge>
          <p className="text-ink-secondary">
            You&apos;re exploring DevFix AI in demo mode. Try repository analysis, generate fixes
            and experience the complete AI-powered development workflow.
          </p>
          {demo && (
            <span className="hidden xl:inline shrink-0 font-mono text-[11px] text-ink-muted">
              • Sessions {demo.usage.agent_sessions_started}/{demo.limits.max_agent_sessions} • Live AI{" "}
              {demo.limits.remaining_llm_calls}/{demo.limits.max_llm_calls} left
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            size="sm"
            className="h-7 px-2.5 text-[11px]"
            disabled={!demoRepoId || scanMutation.isPending}
            onClick={() => demoRepoId && scanMutation.mutate(demoRepoId)}
          >
            {scanMutation.isPending ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <ScanSearch className="h-3 w-3" />
            )}
            <span>Run First Scan</span>
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="h-7 px-2.5 text-[11px]"
            disabled={!demoRepoId}
            onClick={() => demoRepoId && navigate(`/app/repositories/${demoRepoId}/workspace`)}
          >
            <FolderGit2 className="h-3 w-3" />
            <span>Explore Repository</span>
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="h-7 px-2.5 text-[11px]"
            disabled={!demoRepoId}
            onClick={() =>
              demoRepoId && navigate(`/app/repositories/${demoRepoId}/workspace?ai=1`)
            }
          >
            <Bot className="h-3 w-3" />
            <span>Try AI Agent</span>
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="h-7 px-2.5 text-[11px]"
            disabled={exampleFixMutation.isPending}
            onClick={() => exampleFixMutation.mutate()}
          >
            {exampleFixMutation.isPending ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <Eye className="h-3 w-3" />
            )}
            <span>View Example Fix</span>
          </Button>
          <Button
            size="sm"
            variant="ghost"
            className="h-7 px-2 text-[11px]"
            disabled={resetMutation.isPending}
            onClick={() => resetMutation.mutate()}
          >
            {resetMutation.isPending ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <RotateCcw className="h-3 w-3" />
            )}
            <span>Reset Demo</span>
          </Button>
          <Button
            size="sm"
            variant="secondary"
            className="h-7 px-2.5 text-[11px]"
            onClick={() => openModal({ type: "upgrade_demo" })}
          >
            <UserPlus className="h-3 w-3" />
            <span>Create Your Account</span>
          </Button>
          <button
            type="button"
            onClick={() => setDismissed(true)}
            className="ml-1 rounded p-1 text-ink-muted hover:bg-hover hover:text-ink-primary"
            aria-label="Dismiss demo onboarding banner"
            title="Dismiss banner"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}

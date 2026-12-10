import React, { useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Group, Panel, Separator } from "react-resizable-panels";
import { toast } from "sonner";
import {
  Bot,
  Copy,
  ExternalLink,
  FileCode2,
  GitBranch,
  PanelBottom,
  PanelLeft,
  PanelRight,
  Plus,
  RotateCcw,
  ScanSearch,
  Sparkles,
  Wrench,
} from "lucide-react";
import { useRepository } from "@/hooks/useRepositories";
import { useWorkspace } from "@/hooks/useWorkspace";
import { useAgentStream } from "@/hooks/useAgentStream";
import { useLLMPreferences } from "@/hooks/useLLMPreferences";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";
import { repositoryService } from "@/services/repositoryService";
import { agentService } from "@/services/agentService";
import { issueService } from "@/services/issueService";
import { fixService } from "@/services/fixService";
import { FileExplorer } from "@/components/workspace/FileExplorer";
import { EditorTabBar } from "@/components/workspace/EditorTabBar";
import { CodeDiffEditor, CodeEditor } from "@/components/editor/CodeEditor";
import { AgentPanel } from "@/components/agent/AgentPanel";
import { OutputPanel, WorkspaceStatusBar } from "@/components/workspace/OutputPanel";
import { ErrorState } from "@/components/feedback/FeedbackStates";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { formatDuration, inferLanguage } from "@/lib/utils";

export function WorkspacePage() {
  const { repositoryId } = useParams<{ repositoryId: string }>();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const searchInputRef = useRef<HTMLInputElement>(null);
  const [mobilePane, setMobilePane] = useState<"editor" | "explorer" | "agent">("editor");

  const repoQuery = useRepository(repositoryId);
  const repo = repoQuery.data;

  const ws = useWorkspace(repositoryId, repo?.default_branch);
  const snap = ws.snapshot;
  const activeBranch = snap?.activeBranch || repo?.default_branch || "main";

  useKeyboardShortcuts({
    onFocusFileSearch: () => {
      if (!snap?.explorerVisible) ws.toggleExplorer();
      setTimeout(() => searchInputRef.current?.focus(), 50);
    },
  });

  const branchesQuery = useQuery({
    queryKey: ["repository-branches", repositoryId],
    queryFn: () => repositoryService.getBranches(repositoryId!),
    enabled: Boolean(repositoryId),
  });

  const treeQuery = useQuery({
    queryKey: ["repository-tree", repositoryId, activeBranch],
    queryFn: () => repositoryService.getTree(repositoryId!, activeBranch),
    enabled: Boolean(repositoryId),
  });

  const issuesQuery = useQuery({
    queryKey: ["repository-issues", repositoryId],
    queryFn: () => repositoryService.getIssues(repositoryId!),
    enabled: Boolean(repositoryId),
  });

  const sessionsQuery = useQuery({
    queryKey: ["agent-sessions"],
    queryFn: agentService.listSessions,
  });

  const repoSessions = useMemo(
    () => (sessionsQuery.data || []).filter((s) => s.repository_id === repositoryId),
    [sessionsQuery.data, repositoryId]
  );

  const activeSessionId =
    snap?.activeAgentSessionId || (repoSessions[0] ? repoSessions[0].id : null);

  const stream = useAgentStream(activeSessionId);
  const { preferences } = useLLMPreferences();

  const activeTab = ws.activeTab;
  const activeFilePath = activeTab?.kind === "file" ? activeTab.resourceId : null;
  const activeFixId = activeTab?.kind === "fix" ? activeTab.resourceId : null;

  const fileQuery = useQuery({
    queryKey: ["repository-file", repositoryId, activeFilePath, activeBranch],
    queryFn: () => repositoryService.getFile(repositoryId!, activeFilePath!, activeBranch),
    enabled: Boolean(repositoryId && activeFilePath),
  });

  const fixQuery = useQuery({
    queryKey: ["fix", activeFixId],
    queryFn: () => fixService.get(activeFixId!),
    enabled: Boolean(activeFixId),
  });

  const scanMutation = useMutation({
    mutationFn: (promptText?: string) =>
      repositoryService.startScan(
        repositoryId!,
        promptText,
        activeFilePath ? [activeFilePath] : []
      ),
    onSuccess: (scan) => {
      qc.invalidateQueries({ queryKey: ["agent-sessions"] });
      if (scan.session_id) {
        ws.updateState({ activeAgentSessionId: scan.session_id, agentPanelVisible: true });
      }
      toast.success("Agent execution started");
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Failed to start scan"),
  });

  const fixMutation = useMutation({
    mutationFn: (issueId: string) => issueService.generateFix(issueId),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["agent-sessions"] });
      ws.updateState({ activeAgentSessionId: res.session_id, agentPanelVisible: true });
      toast.success("Fix generation started");
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Failed to generate fix"),
  });

  const stopMutation = useMutation({
    mutationFn: () => agentService.cancelSession(activeSessionId!),
    onSuccess: () => {
      toast.info("Cancellation requested");
      stream.refetch();
    },
  });

  const resumeMutation = useMutation({
    mutationFn: () => agentService.resumeSession(activeSessionId!),
    onSuccess: () => {
      toast.success("Resuming workflow from checkpoint");
      stream.refetch();
    },
  });

  const openFileTab = (filePath: string, lineStart?: number, lineEnd?: number) => {
    ws.openTab({
      id: `file:${filePath}`,
      kind: "file",
      title: filePath.split("/").pop() || filePath,
      resourceId: filePath,
      lineStart,
      lineEnd,
    });
    setMobilePane("editor");
  };

  const openFixTab = (fixId: string) => {
    ws.openTab({
      id: `fix:${fixId}`,
      kind: "fix",
      title: `Review Fix #${fixId.slice(-4)}`,
      resourceId: fixId,
    });
    setMobilePane("editor");
  };

  const activeFileIssues = useMemo(
    () => (issuesQuery.data || []).filter((i) => i.file_path === activeFilePath),
    [issuesQuery.data, activeFilePath]
  );

  const durationText = stream.session?.started_at
    ? formatDuration(
        (stream.session.completed_at
          ? new Date(stream.session.completed_at).getTime()
          : Date.now()) - new Date(stream.session.started_at).getTime()
      )
    : undefined;

  const providerLabel = stream.actualProvider
    ? `${stream.actualProvider} / ${stream.actualModel}`
    : preferences
    ? `${preferences.routing_mode} · ${preferences.preferred_provider}`
    : "Auto";

  if (repoQuery.error) {
    return (
      <div className="p-6">
        <ErrorState
          message={repoQuery.error instanceof Error ? repoQuery.error.message : "Repository not found"}
          onRetry={() => repoQuery.refetch()}
        />
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col overflow-hidden bg-app">
      {/* Repository Toolbar */}
      <div className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-subtle bg-sidebar px-3">
        <div className="flex min-w-0 items-center gap-2">
          <span className="truncate font-mono text-xs font-semibold text-ink-primary">
            {repo?.full_name || "Loading..."}
          </span>
          {repo?.is_demo && <Badge variant="warning">DEMO</Badge>}
          <div className="flex items-center gap-1 rounded border border-subtle bg-panel px-1.5 py-0.5 text-xs">
            <GitBranch className="h-3 w-3 text-ink-muted" />
            <select
              value={activeBranch}
              onChange={(e) => ws.updateState({ activeBranch: e.target.value })}
              className="bg-transparent font-mono text-[11px] focus:outline-none"
              aria-label="Select branch"
            >
              {(branchesQuery.data || [repo?.default_branch || "main"]).map((b) => (
                <option key={b} value={b} className="bg-panel">
                  {b}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Mobile View Switcher */}
        <div className="flex rounded border border-subtle bg-app p-0.5 text-[11px] lg:hidden">
          {(["explorer", "editor", "agent"] as const).map((pane) => (
            <button
              key={pane}
              type="button"
              onClick={() => setMobilePane(pane)}
              className={`rounded px-2 py-0.5 capitalize ${
                mobilePane === pane ? "bg-elevated text-ink-primary" : "text-ink-muted"
              }`}
            >
              {pane}
            </button>
          ))}
        </div>

        {/* Desktop Toolbar Actions */}
        <div className="flex items-center gap-1.5">
          <Button
            size="sm"
            className="h-7 px-2.5 text-xs"
            onClick={() => scanMutation.mutate(undefined)}
            disabled={scanMutation.isPending}
          >
            <ScanSearch className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Scan Repository</span>
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="hidden sm:inline-flex h-7 px-2.5 text-xs"
            onClick={() => ws.updateState({ activeAgentSessionId: null, agentPanelVisible: true })}
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New Session</span>
          </Button>

          <div className="hidden lg:flex items-center gap-0.5 border-l border-subtle pl-1.5">
            <Button
              size="icon"
              variant={snap?.explorerVisible ? "secondary" : "ghost"}
              className="h-7 w-7"
              onClick={ws.toggleExplorer}
              title="Toggle Explorer (Ctrl+Shift+E)"
            >
              <PanelLeft className="h-3.5 w-3.5" />
            </Button>
            <Button
              size="icon"
              variant={snap?.outputPanelVisible ? "secondary" : "ghost"}
              className="h-7 w-7"
              onClick={() => ws.toggleOutputPanel()}
              title="Toggle Output Panel"
            >
              <PanelBottom className="h-3.5 w-3.5" />
            </Button>
            <Button
              size="icon"
              variant={snap?.agentPanelVisible ? "secondary" : "ghost"}
              className="h-7 w-7"
              onClick={ws.toggleAgentPanel}
              title="Toggle AI Agent Panel (Ctrl+Shift+L)"
            >
              <PanelRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      </div>

      {/* Main Workspace Area */}
      <div className="flex min-h-0 flex-1 flex-col">
        {/* Desktop 3-pane Resizable IDE */}
        <div className="hidden min-h-0 flex-1 lg:flex">
          <Group orientation="horizontal" className="h-full w-full">
            {snap?.explorerVisible && (
              <>
                <Panel defaultSize="20%" minSize="15%" maxSize="35%">
                  <FileExplorer
                    nodes={treeQuery.data || []}
                    issues={issuesQuery.data || []}
                    expandedFolders={snap.expandedFolders}
                    selectedFilePath={activeFilePath}
                    loading={treeQuery.isLoading}
                    searchInputRef={searchInputRef}
                    onToggleFolder={ws.toggleFolder}
                    onSelectFile={(path) => openFileTab(path)}
                    onRefresh={() => treeQuery.refetch()}
                  />
                </Panel>
                <Separator className="w-1 bg-subtle/40 hover:bg-primary/60 transition-colors" />
              </>
            )}

            <Panel minSize="30%">
              <div className="flex h-full flex-col overflow-hidden">
                <EditorTabBar
                  tabs={snap?.openTabs || []}
                  activeTabId={snap?.activeTabId || null}
                  onSelect={(tabId) => ws.updateState({ activeTabId: tabId })}
                  onClose={ws.closeTab}
                  onCloseOthers={ws.closeOtherTabs}
                  onCloseAll={ws.closeAllTabs}
                  onPin={ws.pinTab}
                />

                {/* File Breadcrumbs & Quick Actions */}
                {activeFilePath && (
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-subtle bg-panel/60 px-3 py-1.5 text-[11px]">
                    <div className="flex items-center gap-2 font-mono text-ink-secondary">
                      <span>{activeFilePath}</span>
                      {fileQuery.data?.sha && (
                        <span className="text-ink-muted">@{fileQuery.data.sha.slice(0, 7)}</span>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => {
                          if (fileQuery.data?.content) {
                            navigator.clipboard.writeText(fileQuery.data.content);
                            toast.success("Copied file content");
                          }
                        }}
                        className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-ink-secondary hover:bg-hover hover:text-ink-primary"
                      >
                        <Copy className="h-3 w-3" />
                        <span>Copy</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => scanMutation.mutate(`Explain ${activeFilePath}`)}
                        className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-ink-secondary hover:bg-hover hover:text-ink-primary"
                      >
                        <Bot className="h-3 w-3 text-primary" />
                        <span>Explain</span>
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          scanMutation.mutate(`Find bugs and edge cases in ${activeFilePath}`)
                        }
                        className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-ink-secondary hover:bg-hover hover:text-ink-primary"
                      >
                        <Sparkles className="h-3 w-3 text-primary" />
                        <span>Find Issues</span>
                      </button>
                      {!repo?.is_demo && repo?.repository_url && (
                        <a
                          href={`${repo.repository_url}/blob/${activeBranch}/${activeFilePath}`}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-ink-secondary hover:bg-hover hover:text-ink-primary"
                        >
                          <ExternalLink className="h-3 w-3" />
                          <span>GitHub</span>
                        </a>
                      )}
                    </div>
                  </div>
                )}

                {/* Active File Issue Banner */}
                {activeFilePath && activeFileIssues.length > 0 && (
                  <div className="flex flex-wrap items-center gap-2 border-b border-amber-500/25 bg-amber-500/5 px-3 py-1 text-[11px]">
                    <span className="font-medium text-status-warning">
                      {activeFileIssues.length} issue(s):
                    </span>
                    {activeFileIssues.slice(0, 3).map((iss) => (
                      <button
                        key={iss.id}
                        type="button"
                        onClick={() => fixMutation.mutate(iss.id)}
                        className="inline-flex items-center gap-1 rounded border border-amber-500/30 bg-panel px-2 py-0.5 hover:border-primary"
                      >
                        <Wrench className="h-2.5 w-2.5 text-primary" />
                        <span>
                          L{iss.line_start}: {iss.title}
                        </span>
                      </button>
                    ))}
                  </div>
                )}

                {/* Editor / Diff / Empty Canvas */}
                <div className="min-h-0 flex-1">
                  {!activeTab ? (
                    <div className="flex h-full flex-col items-center justify-center p-6 text-center text-xs text-ink-secondary space-y-3">
                      <FileCode2 className="h-9 w-9 text-ink-muted opacity-50" />
                      <div className="space-y-1">
                        <p className="text-sm font-medium text-ink-primary">
                          Repository Workspace Ready
                        </p>
                        <p className="max-w-md text-ink-muted">
                          Select a source file from the Explorer, press <kbd className="font-mono">Ctrl+K</kbd> to jump to a resource, or scan the repository with DevFix AI.
                        </p>
                      </div>
                      <div className="flex gap-2">
                        <Button size="sm" onClick={() => scanMutation.mutate(undefined)}>
                          <ScanSearch className="h-3.5 w-3.5" />
                          <span>Scan Repository</span>
                        </Button>
                        {(snap?.recentlyClosedTabs || []).length > 0 && (
                          <Button size="sm" variant="outline" onClick={ws.reopenClosedTab}>
                            <RotateCcw className="h-3.5 w-3.5" />
                            <span>Reopen Closed Tab</span>
                          </Button>
                        )}
                      </div>
                    </div>
                  ) : activeTab.kind === "fix" ? (
                    fixQuery.data ? (
                      <div className="flex h-full flex-col">
                        <div className="flex items-center justify-between border-b border-subtle bg-panel px-3 py-1.5 text-xs">
                          <span className="font-mono">{fixQuery.data.file_path}</span>
                          <Button
                            size="sm"
                            className="h-7 text-xs"
                            onClick={() => navigate(`/app/fixes/${fixQuery.data!.id}`)}
                          >
                            Open Full Approval & PR Page →
                          </Button>
                        </div>
                        <div className="min-h-0 flex-1">
                          <CodeDiffEditor
                            filePath={fixQuery.data.file_path}
                            original={fixQuery.data.original_code}
                            modified={fixQuery.data.modified_code}
                          />
                        </div>
                      </div>
                    ) : (
                      <div className="flex h-full items-center justify-center text-xs text-ink-muted">
                        Loading patch diff...
                      </div>
                    )
                  ) : fileQuery.error ? (
                    <div className="p-4">
                      <ErrorState
                        message={
                          fileQuery.error instanceof Error
                            ? fileQuery.error.message
                            : "Failed to load file"
                        }
                        onRetry={() => fileQuery.refetch()}
                      />
                    </div>
                  ) : (
                    <CodeEditor
                      filePath={activeTab.resourceId}
                      content={fileQuery.data?.content || ""}
                      lineStart={activeTab.lineStart}
                    />
                  )}
                </div>

                {snap?.outputPanelVisible && (
                  <OutputPanel
                    activeTab={snap.outputPanelTab}
                    session={stream.session}
                    toolLogs={stream.liveTools}
                    issues={issuesQuery.data || []}
                    onSelectTab={(t) => ws.toggleOutputPanel(t)}
                    onSelectProblem={(iss) => openFileTab(iss.file_path, iss.line_start, iss.line_end)}
                    onClose={() => ws.toggleOutputPanel()}
                  />
                )}
              </div>
            </Panel>

            {snap?.agentPanelVisible && (
              <>
                <Separator className="w-1 bg-subtle/40 hover:bg-primary/60 transition-colors" />
                <Panel defaultSize="28%" minSize="22%" maxSize="45%">
                  <AgentPanel
                    sessions={repoSessions}
                    activeSession={stream.session}
                    issues={issuesQuery.data || []}
                    attachedFile={activeFilePath}
                    providerEvents={stream.providerEvents}
                    actualProvider={stream.actualProvider}
                    actualModel={stream.actualModel}
                    isPending={scanMutation.isPending || fixMutation.isPending}
                    onSelectSession={(id) => ws.updateState({ activeAgentSessionId: id })}
                    onNewSession={() => ws.updateState({ activeAgentSessionId: null })}
                    onSubmitPrompt={(text) => scanMutation.mutate(text)}
                    onStopSession={() => stopMutation.mutate()}
                    onResumeSession={() => resumeMutation.mutate()}
                    onOpenFile={openFileTab}
                    onGenerateFix={(id) => fixMutation.mutate(id)}
                    onOpenFixTab={openFixTab}
                    onClose={ws.toggleAgentPanel}
                  />
                </Panel>
              </>
            )}
          </Group>
        </div>

        {/* Mobile Single-Pane View (< 1024px) */}
        <div className="min-h-0 flex-1 lg:hidden">
          {mobilePane === "explorer" && (
            <FileExplorer
              nodes={treeQuery.data || []}
              issues={issuesQuery.data || []}
              expandedFolders={snap?.expandedFolders || []}
              selectedFilePath={activeFilePath}
              loading={treeQuery.isLoading}
              onToggleFolder={ws.toggleFolder}
              onSelectFile={(path) => openFileTab(path)}
              onRefresh={() => treeQuery.refetch()}
            />
          )}
          {mobilePane === "editor" && (
            <div className="flex h-full flex-col">
              <EditorTabBar
                tabs={snap?.openTabs || []}
                activeTabId={snap?.activeTabId || null}
                onSelect={(tabId) => ws.updateState({ activeTabId: tabId })}
                onClose={ws.closeTab}
                onCloseOthers={ws.closeOtherTabs}
                onCloseAll={ws.closeAllTabs}
                onPin={ws.pinTab}
              />
              <div className="min-h-0 flex-1">
                {activeFilePath ? (
                  <CodeEditor
                    filePath={activeFilePath}
                    content={fileQuery.data?.content || ""}
                  />
                ) : (
                  <div className="flex h-full items-center justify-center p-6 text-xs text-ink-muted">
                    Switch to Explorer to open a file, or Agent to start a scan.
                  </div>
                )}
              </div>
            </div>
          )}
          {mobilePane === "agent" && (
            <AgentPanel
              sessions={repoSessions}
              activeSession={stream.session}
              issues={issuesQuery.data || []}
              attachedFile={activeFilePath}
              providerEvents={stream.providerEvents}
              actualProvider={stream.actualProvider}
              actualModel={stream.actualModel}
              isPending={scanMutation.isPending || fixMutation.isPending}
              onSelectSession={(id) => ws.updateState({ activeAgentSessionId: id })}
              onNewSession={() => ws.updateState({ activeAgentSessionId: null })}
              onSubmitPrompt={(text) => scanMutation.mutate(text)}
              onStopSession={() => stopMutation.mutate()}
              onResumeSession={() => resumeMutation.mutate()}
              onOpenFile={openFileTab}
              onGenerateFix={(id) => fixMutation.mutate(id)}
              onOpenFixTab={openFixTab}
              onClose={() => setMobilePane("editor")}
            />
          )}
        </div>
      </div>

      {/* Workspace Status Bar */}
      <WorkspaceStatusBar
        branch={activeBranch}
        language={activeFilePath ? inferLanguage(activeFilePath) : repo?.language || "plaintext"}
        isDemo={Boolean(repo?.is_demo)}
        agentStatus={stream.session?.status}
        providerModel={providerLabel}
        durationText={durationText}
        outputOpen={Boolean(snap?.outputPanelVisible)}
        onToggleOutput={() => ws.toggleOutputPanel()}
      />
    </div>
  );
}

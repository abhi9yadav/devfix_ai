import React, { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  FileCode2,
  Folder,
  FolderOpen,
  RefreshCw,
  Search,
} from "lucide-react";
import type { Issue, RepoTreeNode } from "@/types/api";
import { Input } from "@/components/ui/input";
import { LoadingSkeleton } from "@/components/feedback/FeedbackStates";

interface TreeItem {
  name: string;
  path: string;
  type: "tree" | "blob";
  children: TreeItem[];
}

function buildHierarchy(nodes: RepoTreeNode[]): TreeItem[] {
  const root: TreeItem = { name: "", path: "", type: "tree", children: [] };
  const dirMap = new Map<string, TreeItem>([["", root]]);

  const ensureDir = (dirPath: string): TreeItem => {
    if (dirMap.has(dirPath)) return dirMap.get(dirPath)!;
    const parts = dirPath.split("/");
    const name = parts[parts.length - 1];
    const parentPath = parts.slice(0, -1).join("/");
    const parent = ensureDir(parentPath);
    const node: TreeItem = { name, path: dirPath, type: "tree", children: [] };
    parent.children.push(node);
    dirMap.set(dirPath, node);
    return node;
  };

  for (const n of nodes) {
    if (n.type === "tree") {
      ensureDir(n.path);
    } else {
      const parts = n.path.split("/");
      const parentPath = parts.slice(0, -1).join("/");
      const parent = ensureDir(parentPath);
      parent.children.push({ name: n.name, path: n.path, type: "blob", children: [] });
    }
  }

  const sortTree = (items: TreeItem[]) => {
    items.sort((a, b) => {
      if (a.type !== b.type) return a.type === "tree" ? -1 : 1;
      return a.name.localeCompare(b.name);
    });
    items.forEach((i) => i.type === "tree" && sortTree(i.children));
  };
  sortTree(root.children);
  return root.children;
}

function FileBadge({ name }: { name: string }) {
  const lower = name.toLowerCase();
  if (lower.endsWith(".py")) return <span className="w-4 text-[10px] font-bold text-blue-400">PY</span>;
  if (lower.endsWith(".ts") || lower.endsWith(".tsx"))
    return <span className="w-4 text-[10px] font-bold text-sky-400">TS</span>;
  if (lower.endsWith(".js") || lower.endsWith(".jsx"))
    return <span className="w-4 text-[10px] font-bold text-amber-400">JS</span>;
  return <FileCode2 className="h-3.5 w-3.5 shrink-0 text-ink-muted" />;
}

export function FileExplorer({
  nodes,
  issues,
  expandedFolders,
  selectedFilePath,
  loading,
  searchInputRef,
  onToggleFolder,
  onSelectFile,
  onRefresh,
}: {
  nodes: RepoTreeNode[];
  issues: Issue[];
  expandedFolders: string[];
  selectedFilePath: string | null;
  loading: boolean;
  searchInputRef?: React.RefObject<HTMLInputElement>;
  onToggleFolder: (path: string) => void;
  onSelectFile: (path: string) => void;
  onRefresh: () => void;
}) {
  const [query, setQuery] = useState("");

  const issueCountByFile = useMemo(() => {
    const map = new Map<string, number>();
    for (const iss of issues) {
      if (iss.status === "open" || iss.status === "fixing") {
        map.set(iss.file_path, (map.get(iss.file_path) || 0) + 1);
      }
    }
    return map;
  }, [issues]);

  const hierarchy = useMemo(() => buildHierarchy(nodes), [nodes]);

  const flatMatches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return null;
    return nodes.filter((n) => n.type === "blob" && n.path.toLowerCase().includes(q));
  }, [nodes, query]);

  const renderNode = (item: TreeItem, depth: number) => {
    if (item.type === "tree") {
      const expanded = expandedFolders.includes(item.path);
      return (
        <div key={item.path}>
          <button
            type="button"
            onClick={() => onToggleFolder(item.path)}
            style={{ paddingLeft: `${depth * 12 + 8}px` }}
            className="flex w-full items-center gap-1.5 rounded px-2 py-1 text-left text-xs text-ink-secondary hover:bg-hover/60 hover:text-ink-primary"
          >
            {expanded ? (
              <ChevronDown className="h-3 w-3 shrink-0" />
            ) : (
              <ChevronRight className="h-3 w-3 shrink-0" />
            )}
            {expanded ? (
              <FolderOpen className="h-3.5 w-3.5 shrink-0 text-primary/80" />
            ) : (
              <Folder className="h-3.5 w-3.5 shrink-0 text-primary/80" />
            )}
            <span className="truncate">{item.name}</span>
          </button>
          {expanded && item.children.map((child) => renderNode(child, depth + 1))}
        </div>
      );
    }

    const issueCnt = issueCountByFile.get(item.path) || 0;
    const active = selectedFilePath === item.path;
    return (
      <button
        key={item.path}
        type="button"
        onClick={() => onSelectFile(item.path)}
        style={{ paddingLeft: `${depth * 12 + 22}px` }}
        className={`flex w-full items-center justify-between rounded px-2 py-1 text-left font-mono text-xs transition-colors ${
          active
            ? "bg-elevated text-ink-primary"
            : "text-ink-secondary hover:bg-hover/60 hover:text-ink-primary"
        }`}
      >
        <span className="flex min-w-0 items-center gap-1.5">
          <FileBadge name={item.name} />
          <span className="truncate">{item.name}</span>
        </span>
        {issueCnt > 0 && (
          <span className="ml-1 rounded bg-red-500/20 px-1.5 text-[10px] font-semibold text-status-error">
            {issueCnt}
          </span>
        )}
      </button>
    );
  };

  return (
    <div className="flex h-full flex-col bg-sidebar">
      <div className="flex items-center justify-between border-b border-subtle px-3 py-2">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
          Explorer
        </span>
        <button
          type="button"
          onClick={onRefresh}
          className="rounded p-1 text-ink-muted hover:bg-hover hover:text-ink-primary"
          title="Refresh repository tree"
          aria-label="Refresh repository tree"
        >
          <RefreshCw className="h-3 w-3" />
        </button>
      </div>

      <div className="border-b border-subtle p-2">
        <div className="relative">
          <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-ink-muted" />
          <Input
            ref={searchInputRef}
            placeholder="Filter files..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="h-7 pl-7 text-xs"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-1.5 space-y-0.5">
        {loading ? (
          <LoadingSkeleton rows={6} />
        ) : flatMatches ? (
          flatMatches.length === 0 ? (
            <p className="py-6 text-center text-xs text-ink-muted">No matching files.</p>
          ) : (
            flatMatches.map((n) => (
              <button
                key={n.path}
                type="button"
                onClick={() => onSelectFile(n.path)}
                className={`flex w-full items-center justify-between rounded px-2 py-1 text-left font-mono text-xs ${
                  selectedFilePath === n.path
                    ? "bg-elevated text-ink-primary"
                    : "text-ink-secondary hover:bg-hover/60"
                }`}
              >
                <span className="truncate">{n.path}</span>
              </button>
            ))
          )
        ) : hierarchy.length === 0 ? (
          <p className="py-6 text-center text-xs text-ink-muted">Empty repository tree.</p>
        ) : (
          hierarchy.map((item) => renderNode(item, 0))
        )}
      </div>
    </div>
  );
}

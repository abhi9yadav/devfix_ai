import React, { useState } from "react";
import { FileCode2, GitCompare, Pin, Terminal, X } from "lucide-react";
import type { WorkspaceTab } from "@/stores/workspaceStore";

export function EditorTabBar({
  tabs,
  activeTabId,
  onSelect,
  onClose,
  onCloseOthers,
  onCloseAll,
  onPin,
}: {
  tabs: WorkspaceTab[];
  activeTabId: string | null;
  onSelect: (tabId: string) => void;
  onClose: (tabId: string) => void;
  onCloseOthers: (tabId: string) => void;
  onCloseAll: () => void;
  onPin: (tabId: string) => void;
}) {
  const [contextMenu, setContextMenu] = useState<{
    tabId: string;
    x: number;
    y: number;
  } | null>(null);

  if (tabs.length === 0) return null;

  return (
    <div className="relative flex h-9 shrink-0 items-center overflow-x-auto border-b border-subtle bg-sidebar">
      {tabs.map((tab) => {
        const active = tab.id === activeTabId;
        const Icon =
          tab.kind === "fix"
            ? GitCompare
            : tab.kind === "session"
            ? Terminal
            : FileCode2;
        return (
          <div
            key={tab.id}
            role="tab"
            aria-selected={active}
            onClick={() => onSelect(tab.id)}
            onDoubleClick={() => onPin(tab.id)}
            onContextMenu={(e) => {
              e.preventDefault();
              setContextMenu({ tabId: tab.id, x: e.clientX, y: e.clientY });
            }}
            className={`group flex h-full cursor-pointer items-center gap-1.5 border-r border-subtle px-3 font-mono text-xs transition-colors ${
              active
                ? "border-b-2 border-b-primary bg-app text-ink-primary"
                : "text-ink-secondary hover:bg-hover/60 hover:text-ink-primary"
            }`}
          >
            <Icon className="h-3.5 w-3.5 shrink-0 text-primary/80" />
            <span className="max-w-[160px] truncate">{tab.title}</span>
            {tab.pinned && <Pin className="h-2.5 w-2.5 text-primary" />}
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onClose(tab.id);
              }}
              className="rounded p-0.5 text-ink-muted opacity-70 hover:bg-hover hover:text-ink-primary group-hover:opacity-100"
              aria-label={`Close ${tab.title}`}
            >
              <X className="h-3 w-3" />
            </button>
          </div>
        );
      })}

      {contextMenu && (
        <>
          <div className="fixed inset-0 z-40" onClick={() => setContextMenu(null)} />
          <div
            style={{ top: contextMenu.y, left: contextMenu.x }}
            className="fixed z-50 w-40 rounded-md border border-subtle bg-elevated p-1 text-xs shadow-xl"
          >
            <button
              type="button"
              onClick={() => {
                onClose(contextMenu.tabId);
                setContextMenu(null);
              }}
              className="w-full rounded px-2.5 py-1.5 text-left hover:bg-hover"
            >
              Close
            </button>
            <button
              type="button"
              onClick={() => {
                onCloseOthers(contextMenu.tabId);
                setContextMenu(null);
              }}
              className="w-full rounded px-2.5 py-1.5 text-left hover:bg-hover"
            >
              Close Others
            </button>
            <button
              type="button"
              onClick={() => {
                onCloseAll();
                setContextMenu(null);
              }}
              className="w-full rounded px-2.5 py-1.5 text-left hover:bg-hover"
            >
              Close All
            </button>
          </div>
        </>
      )}
    </div>
  );
}

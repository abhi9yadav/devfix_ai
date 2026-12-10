import React, { Suspense, lazy } from "react";
import { Loader2 } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { inferLanguage } from "@/lib/utils";

const MonacoEditor = lazy(() => import("@monaco-editor/react"));
const MonacoDiffEditor = lazy(() =>
  import("@monaco-editor/react").then((m) => ({ default: m.DiffEditor }))
);

export function CodeEditor({
  filePath,
  content,
  lineStart,
}: {
  filePath: string;
  content: string;
  lineStart?: number;
}) {
  const { theme } = useAuth();

  return (
    <Suspense
      fallback={
        <div className="flex h-full items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-primary" />
        </div>
      }
    >
      <MonacoEditor
        height="100%"
        language={inferLanguage(filePath)}
        theme={theme === "dark" ? "vs-dark" : "light"}
        value={content}
        onMount={(editor) => {
          if (lineStart && lineStart > 0) {
            editor.revealLineInCenter(lineStart);
            editor.setPosition({ lineNumber: lineStart, column: 1 });
          }
        }}
        options={{
          readOnly: true,
          minimap: { enabled: false },
          fontSize: 13,
          fontFamily: "JetBrains Mono, Fira Code, monospace",
          scrollBeyondLastLine: false,
          lineNumbers: "on",
          renderLineHighlight: "all",
        }}
      />
    </Suspense>
  );
}

export function CodeDiffEditor({
  filePath,
  original,
  modified,
  sideBySide = true,
}: {
  filePath: string;
  original: string;
  modified: string;
  sideBySide?: boolean;
}) {
  const { theme } = useAuth();

  return (
    <Suspense
      fallback={
        <div className="flex h-full items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-primary" />
        </div>
      }
    >
      <MonacoDiffEditor
        height="100%"
        language={inferLanguage(filePath)}
        theme={theme === "dark" ? "vs-dark" : "light"}
        original={original}
        modified={modified}
        options={{
          readOnly: true,
          renderSideBySide: sideBySide,
          minimap: { enabled: false },
          fontSize: 13,
          fontFamily: "JetBrains Mono, Fira Code, monospace",
          hideUnchangedRegions: { enabled: true },
        }}
      />
    </Suspense>
  );
}

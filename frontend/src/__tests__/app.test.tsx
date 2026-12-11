import { describe, expect, it, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom";
import { AuthProvider } from "@/context/AuthContext";
import { LandingPage } from "@/pages/LandingPage";
import { LoginPage } from "@/pages/LoginPage";
import { formatDuration, inferLanguage } from "@/lib/utils";
import { useWorkspaceStore } from "@/stores/workspaceStore";

describe("Utility helpers", () => {
  it("infers Monaco editor languages from file paths", () => {
    expect(inferLanguage("src/app.py")).toBe("python");
    expect(inferLanguage("src/App.tsx")).toBe("typescript");
    expect(inferLanguage("index.js")).toBe("javascript");
    expect(inferLanguage("README.md")).toBe("markdown");
  });

  it("formats execution durations cleanly", () => {
    expect(formatDuration(450)).toBe("450ms");
    expect(formatDuration(2500)).toBe("2.5s");
  });
});

describe("Core Pages", () => {
  it("renders LandingPage hero and workflow stages", () => {
    render(
      <MemoryRouter>
        <AuthProvider>
          <LandingPage />
        </AuthProvider>
      </MemoryRouter>
    );
    expect(
      screen.getByText(/From Bugs to Pull Requests, Powered by AI\./i)
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Try Live Demo/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/1\. Planner/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/4\. Human Approval & PR/i).length).toBeGreaterThan(0);
  });

  it("renders Google, GitHub, and Try Live Demo buttons on LoginPage", () => {
    render(
      <MemoryRouter>
        <AuthProvider>
          <LoginPage />
        </AuthProvider>
      </MemoryRouter>
    );
    expect(screen.getByText(/Continue with Google/i)).toBeInTheDocument();
    expect(screen.getByText(/Continue with GitHub/i)).toBeInTheDocument();
    expect(screen.getByText(/Try Live Demo/i)).toBeInTheDocument();
  });
});

describe("Workspace Store", () => {
  beforeEach(() => {
    useWorkspaceStore.setState({ byRepo: {}, activeRepositoryId: null });
  });

  it("isolates tabs per repository and supports open, pin, close, and reopen", () => {
    const store = useWorkspaceStore.getState();
    store.openTab("repo-a", {
      id: "file:src/main.py",
      kind: "file",
      title: "main.py",
      resourceId: "src/main.py",
    });
    store.openTab("repo-b", {
      id: "file:index.ts",
      kind: "file",
      title: "index.ts",
      resourceId: "index.ts",
    });

    const repoA = useWorkspaceStore.getState().getSnapshot("repo-a");
    const repoB = useWorkspaceStore.getState().getSnapshot("repo-b");
    expect(repoA.openTabs).toHaveLength(1);
    expect(repoA.openTabs[0].resourceId).toBe("src/main.py");
    expect(repoB.openTabs).toHaveLength(1);
    expect(repoB.openTabs[0].resourceId).toBe("index.ts");

    store.pinTab("repo-a", "file:src/main.py");
    expect(useWorkspaceStore.getState().getSnapshot("repo-a").openTabs[0].pinned).toBe(true);

    store.closeTab("repo-a", "file:src/main.py");
    expect(useWorkspaceStore.getState().getSnapshot("repo-a").openTabs).toHaveLength(0);
    expect(useWorkspaceStore.getState().getSnapshot("repo-a").recentlyClosedTabs).toHaveLength(1);

    store.reopenClosedTab("repo-a");
    expect(useWorkspaceStore.getState().getSnapshot("repo-a").openTabs).toHaveLength(1);
    expect(useWorkspaceStore.getState().getSnapshot("repo-a").activeTabId).toBe("file:src/main.py");
  });
});

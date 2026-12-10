# DevFix AI — Complete Frontend Architecture & UI Implementation Plan

## 1. Design System Tokens (`frontend/src/index.css`)
- **Dark-First Canvas & Surfaces**:
  - `--bg-app`: `#0D0F14`
  - `--bg-sidebar`: `#13161D`
  - `--bg-panel`: `#181C25`
  - `--bg-elevated`: `#202530`
  - `--bg-hover`: `#252B37`
  - `--border-subtle`: `#2A303D`
- **Typography & Semantic Colors**:
  - `--text-primary`: `#E6EAF2`, `--text-secondary`: `#9CA6B8`, `--text-muted`: `#697386`
  - `--accent-primary`: `#818CF8`, `--btn-primary`: `#6366F1`
  - `--status-success`: `#34D399`, `--status-warning`: `#FBBF24`, `--status-error`: `#F87171`, `--status-info`: `#60A5FA`
- **Light Theme**: Full CSS variable overrides under `:root:not(.dark)`.
- **Motion & Spacing**: `4px` base grid, `1px` borders, `6–10px` border radii, `120–180ms` restrained transitions, `@media (prefers-reduced-motion: reduce)` respected.

## 2. Layout Architecture
1. **`PublicLayout`**: Public navbar + footer (no app sidebar) for `/`, `/login`, `/auth/callback`, `/privacy`.
2. **`AppLayout`**: Persistent `AppSidebar` (`224px` expanded / `56px` collapsed, mobile drawer) + `AppHeader` (`52px`, breadcrumbs, command search trigger, global `ModelSelector`, running agent badge, notifications, theme toggle, user menu) + `CommandPalette` (`Ctrl/Cmd+K`) + `Sonner` toast container + global `DrawerContainer` & `ModalContainer`.
3. **`RepositoryWorkspaceLayout`**: Full-height IDE layout inside the persistent shell using `react-resizable-panels` (`FileExplorer` | `EditorTabBar` + `CodeEditor`/`DiffEditor` | `AgentPanel`) + collapsible bottom `OutputPanel` + `WorkspaceStatusBar`.
4. **`SettingsLayout`**: Nested secondary settings navigation inside `AppLayout` across `/app/settings/*`.

## 3. Route Inventory (Lazy-Loaded + Error Boundaries)
- **Public**: `/` (`LandingPage`), `/login` (`LoginPage`), `/auth/callback` (`AuthCallbackPage`), `/privacy` (`PrivacyPage`), `/unauthorized` (`UnauthorizedPage`)
- **Authenticated (`/app`)**:
  - `/app` → redirect `/app/dashboard`
  - `/app/dashboard` (`DashboardPage`)
  - `/app/repositories` (`RepositoriesPage`)
  - `/app/repositories/:repositoryId` (`RepositoryOverviewPage`)
  - `/app/repositories/:repositoryId/workspace` (`WorkspacePage`)
  - `/app/repositories/:repositoryId/issues` (`IssuesPage` scoped to repo)
  - `/app/issues` (`IssuesPage`) & `/app/issues/:issueId` (`IssuesPage` with auto-opened drawer)
  - `/app/agents` (`AgentSessionsPage`) & `/app/agents/:sessionId` (`AgentExecutionPage`)
  - `/app/fixes/:fixId` (`FixReviewPage`)
  - `/app/pull-requests` (`PullRequestsPage`)
  - `/app/history` (`HistoryPage`)
  - `/app/settings/*` (`ProfileSettingsPage`, `GitHubSettingsPage`, `AIProvidersPage`, `AppearanceSettingsPage`, `PrivacySettingsPage`)
  - Legacy redirects: `/auth` → `/login`, `/dashboard` → `/app/dashboard`, `/repositories` → `/app/repositories`, `/issues` → `/app/issues`, `/history` → `/app/history`, `/ai-providers` → `/app/settings/ai-providers`, `/settings` → `/app/settings/profile`, `/sessions/:id` → `/app/agents/:id`, `/fixes/:id` → `/app/fixes/:id`.

## 4. State & Service Architecture
- **Zustand Stores**:
  - `workspaceStore.ts`: Per-repository isolated workspace state (`openTabs`, `activeTabId`, `recentlyClosedTabs`, `expandedFolders`, `selectedFilePath`, `activeBranch`, `explorerVisible`, `agentPanelVisible`, `outputPanelVisible`, `panelSizes`, `activeAgentSessionId`, `selectedIssueId`).
  - `uiStore.ts`: Global UI state (`sidebarCollapsed`, `commandPaletteOpen`, `shortcutsModalOpen`, `activeModal`, `activeDrawer`, `notifications`).
- **Services (`src/services/`)**: `apiClient.ts`, `repositoryService.ts`, `agentService.ts`, `issueService.ts`, `fixService.ts`, `llmService.ts`.
- **Hooks (`src/hooks/`)**: `useAgentStream.ts`, `useWorkspace.ts`, `useRepositories.ts`, `useIssues.ts`, `useLLMPreferences.ts`, `useKeyboardShortcuts.ts`.

## 5. Phased Execution Order
1. Backend helper endpoints (branches, repo scans/fixes, PR list, custom PR title/body).
2. Design tokens, Zustand stores, services, hooks, and UI primitives.
3. Layouts (`PublicLayout`, `AppLayout`, `RepositoryWorkspaceLayout`, `SettingsLayout`), `AppSidebar`, `AppHeader`, `CommandPalette`.
4. Public pages, Dashboard, Repositories table + Connect Modal, Repository Overview.
5. Full IDE Repository Workspace (multi-tab Monaco, FileExplorer, AgentPanel, OutputPanel, StatusBar).
6. Issues table + IssueDrawer, AgentSessions + AgentExecution SSE timeline, FixReview DiffEditor + Approval/PR modals, PullRequests, History, and all 5 Settings subsections.
7. Route code-splitting, ErrorBoundary, responsive verification, Vitest suite & production build.

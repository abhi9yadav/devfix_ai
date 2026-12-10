# DevFix AI — UI/UX & System Design Specification

## 1. Design Philosophy

DevFix AI is designed as a high-density, precision developer engineering environment inspired by **Linear**, **GitHub**, **Cursor**, and **Vercel**.

- **Dark-First Palette** (with optional Light Mode toggle persisted in user preferences & `localStorage`):
  - **Canvas Background**: `#09090B` (Zinc 950)
  - **Surface / Panel**: `#111114` / `#18181B` (Zinc 900)
  - **Subtle Borders**: `1px solid #27272A` (Zinc 800)
  - **Primary Accent**: Indigo / Violet (`#6366F1` / `#7C3AED`)
  - **Semantic Status Colors**:
    - Success / Validated / PR Merged: `#10B981` (Emerald 500)
    - Warning / Medium Severity / Pending Review: `#F59E0B` (Amber 500)
    - Critical / Error / Rejected: `#EF4444` (Red 500)
    - Info / Running Agent: `#3B82F6` (Blue 500)
- **Typography**:
  - UI Font: `Inter` (loaded via Google Fonts / system fallback)
  - Monospace Code & Diffs: `JetBrains Mono` / `Fira Code` / `ui-monospace`
- **Interaction Principles**:
  - Crisp `1px` borders instead of heavy drop shadows or excessive glassmorphism.
  - Real data only — zero fake charts or placeholder KPI numbers.
  - Keyboard-friendly navigation (`Cmd/Ctrl + K` quick file search in workspace, `Esc` to close drawers).
  - Clear distinction between **Confirmed Static Analysis** badges and **AI Hypothesis** badges.

---

## 2. Application Routes & Pages

| Route | Auth | Page | Primary Purpose |
| :--- | :--- | :--- | :--- |
| `/` | Public | Landing Page | Branding, hero ("From Bugs to Pull Requests, Powered by AI."), interactive workflow stepper, feature grid, GitHub integration overview, CTA |
| `/auth` | Public | Authentication | Google Sign-In, GitHub Sign-In, demo mode entry, loading & error states |
| `/dashboard` | Protected | Dashboard | Live user stats (repos, scans, issues, validated fixes, PRs), severity distribution chart (Recharts), recent sessions & activity |
| `/repositories` | Protected | Repositories | Connect GitHub OAuth, import public repo URL or select GitHub repo, view language/branch/last scan/open issues, trigger scan, disconnect |
| `/repositories/:id` | Protected | Repository Workspace | 3-pane IDE workspace: Left (File Tree + Search), Center (Monaco Editor + Issue Gutter Markers + Tabs), Right (AI Assistant, Issues, Agent Status, Tool Activity, Fix Action) |
| `/issues` | Protected | Issues Explorer | Searchable, filterable table/cards (Severity, Category, Repo, Language, Status) with View Details, Generate Fix, Dismiss, Mark Resolved |
| `/sessions/:id` | Protected | Agent Execution | Live SSE execution stream: active agent, plan steps, tool calls, inspected files, validation results, errors, duration, token usage, Cancel/Retry |
| `/fixes/:id` | Protected | Fix Review | Side-by-side Monaco Diff Editor, changed file stats (`+N / -M`), root cause, fix explanation, validation & review reports, Approve / Reject / Request Changes / Create PR |
| `/history` | Protected | Execution History | Past scans, fixes, sessions, and created PRs with direct links to reopen sessions or open GitHub PRs |
| `/settings` | Protected | Settings | Profile, GitHub OAuth status & disconnect, LLM provider/model selector, theme toggle, account data deletion |

---

## 3. IDE Repository Workspace Layout

```text
+-----------------------------------------------------------------------------------+
| Top Bar: DevFix Logo | Repo: owner/repo (branch) | Scan Repo | Demo/Live | User   |
+-------------------+-----------------------------------+---------------------------+
| LEFT PANEL (260px)| CENTER PANEL (Flex)               | RIGHT PANEL (360px)       |
|                   |                                   |                           |
| [Search files...] | [tab: app.py x] [tab: auth.ts]    | Tabs: Issues | Agent | Log|
| v src/            | 1  def calculate_discount(p, d):  |                           |
|   > api/          | 2    # [HIGH] Boundary check bug  | [CRITICAL] Missing check  |
|   • main.py   [2] | 3    return p - d                 | Line 2-3 • Static + AI    |
|   • utils.py  [1] | 4                                 | Root Cause: ...           |
| • package.json    | (Monaco Editor with inline issue  | [Generate Fix ->]         |
|                   |  glyphs & original/modified diff) |                           |
+-------------------+-----------------------------------+---------------------------+
```

---

## 4. Real-Time SSE Event Contract

`GET /api/v1/agents/sessions/{id}/stream` emits structured `text/event-stream` events:

- `session_started`: `{ session_id, repository_id, request }`
- `plan_created`: `{ execution_plan, selected_files }`
- `agent_changed`: `{ agent: "planner" | "explorer" | "detector" | "fixer" | "validator" | "reviewer" | "github", summary }`
- `tool_called`: `{ tool_name, status: "started" | "completed" | "failed", duration_ms, summary }`
- `issue_detected`: `{ issue }`
- `patch_generated`: `{ fix_id, changed_files, additions, deletions }`
- `validation_completed`: `{ passed, checks, retry_count }`
- `review_completed`: `{ approved_by_reviewer, risk_level, summary }`
- `awaiting_approval`: `{ fix_id, session_id }`
- `pr_created`: `{ pr_url, pr_number, branch_name }`
- `session_completed`: `{ status, duration_ms, token_usage }`
- `error`: `{ message, recoverable }`

---

## 5. Demo Mode (Read-Only & Safe Exploration)

To allow users and evaluators to test DevFix AI immediately without granting GitHub write permissions:
- A built-in **Demo Repository** (`demo-repository/` bundled in the project and importable with one click) contains realistic Python and TypeScript bugs (incorrect return values, missing input validation, off-by-one boundary error, missing error handling, broken async handling, failing unit tests).
- All demo entities are explicitly badged **`DEMO`** in the UI.
- In read-only demo mode, users can run real AI scans, view root causes, generate and validate real patches, and inspect diffs; PR creation requires connecting a writable GitHub repo (or clearly prompts for GitHub authorization).

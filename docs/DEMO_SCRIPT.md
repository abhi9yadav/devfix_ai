# DevFix AI — 2–3 Minute Demo Video Script

## 0:00–0:25 — Problem & Product Overview
- **Screen**: DevFix AI Landing Page (`/`)
- **Narration**: "Engineering teams waste hours triaging unfamiliar bugs, verifying edge cases, and drafting clean pull requests. **DevFix AI** automates the full bug-to-PR lifecycle using a stateful LangGraph agent pipeline with strict human approval before any repository write."
- **Action**: Click through the interactive workflow tabs (`1. Planner` -> `2. Static + AI Detector` -> `3. Fix & Validate` -> `4. Human Approval & PR`), then click **Get Started**.

## 0:25–0:55 — Firebase Auth & GitHub App Authorization
- **Screen**: Login Page (`/login`) -> Repositories Page (`/app/repositories`)
- **Narration**: "Sign in securely with Google or GitHub via Firebase Authentication verified server-side on every request. Repository access is authorized separately through our scoped **DevFix GitHub App (`devfixai`)** using short-lived installation tokens—or explore immediately with **Import Demo Repository**."
- **Action**: Connect GitHub App (or import Demo Repository), then click **Open Workspace**.

## 0:55–1:30 — Multi-Provider Gateway, BYOK & Live Agent Scan
- **Screen**: Header Model Selector & Settings (`/app/settings/ai-providers`) -> Workspace (`/app/repositories/:id/workspace`)
- **Narration**: "In the header selector and AI Provider Settings, choose **Automatic** routing across Groq and OpenRouter free tiers or add personal **Bring Your Own Key (BYOK)** providers—encrypted server-side with AES-256-GCM and protected against SSRF. Let's click **Scan Repository**."
- **Action**: Switch/inspect models in the grouped ModelSelector (`Automatic`, `Built-in Free Models`, `My Providers`), trigger scan, and open the live **Agent Execution** SSE trace (`/app/agents/:sessionId`) showing Planner, Explorer, Bug Detection, tool calls, and automatic fallback events if rate-limited.

## 1:30–2:10 — Root Cause Analysis & Automated Fix Generation
- **Screen**: Issues Page (`/app/issues`) -> Fix Review Page (`/app/fixes/:fixId`)
- **Narration**: "Findings clearly distinguish **Confirmed Static Analysis** (AST, Ruff, Bandit, Tree-sitter) from **AI Hypotheses**, complete with line ranges and root-cause evidence. Selecting **Generate Fix** synthesizes a minimal patch, validates syntax and static checks with up to 3 automatic retries, and produces an independent risk review."
- **Action**: Open **Fix Review** to inspect the side-by-side Monaco Diff Editor, validation checks, and risk summary.

## 2:10–2:45 — Human Approval, Stale SHA Check & GitHub PR Creation
- **Screen**: Fix Review Page -> Pull Requests (`/app/pull-requests`) & History (`/app/history`)
- **Narration**: "Nothing touches GitHub until you click **Approve Fix**. DevFix verifies repository write permissions and the live HEAD commit SHA so stale patches are never merged. Clicking **Create Pull Request** creates a dedicated `devfix/*` branch, commits the patch, opens the live GitHub PR, and logs every action in MongoDB Atlas."

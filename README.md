# DevFix AI — Autonomous Software Engineering Agent

**From Bugs to Pull Requests, Powered by AI.**

DevFix AI is a full-stack, human-in-the-loop software engineering platform that connects to GitHub repositories through a scoped GitHub App (`devfixai`), understands codebases with AST/Tree-sitter/static analysis and a stateful LangGraph multi-agent pipeline, explains line-level root causes, synthesizes and validates targeted patches, presents side-by-side code diffs in Monaco Editor, and opens real GitHub Pull Requests only after explicit human approval.

---

## Problem Statement

Engineering teams spend substantial time triaging issues across unfamiliar repositories, distinguishing real bugs from noise, verifying edge cases, and drafting safe patches. DevFix AI automates repository inspection, bug detection, patch generation, validation, and PR creation while preserving strict human control over repository writes, credential privacy, and external AI model routing.

---

## Core Functionality

- **Stateful LangGraph Multi-Agent Pipeline**: Specialized **Planner**, **Repository Explorer**, **Bug Detection**, **Fix Generation**, **Validation** (bounded up to 3 automatic retries), and **Review** nodes with persisted checkpoints (`graph_state`) for pause/resume recovery.
- **Confirmed Static Analysis vs. AI Hypotheses**: Combines Python `ast`, Ruff, Bandit, and Tree-sitter (JS/TS) with LLM reasoning, explicitly separating deterministic static findings from AI hypotheses.
- **IDE-Inspired Repository Workspace**: Resizable file explorer tree, search, tabbed Monaco Editor, inline issue markers, AI agent timeline panel, and bottom validation/output panel.
- **Multi-Provider LLM Gateway & Automatic Fallback**: Centralized `AsyncOpenAI`-based gateway supporting built-in **Groq** and **OpenRouter** with dynamic model discovery, free-tier enforcement (`LLM_FREE_ONLY`), per-model/per-provider cooldowns, circuit breakers (`CLOSED`/`OPEN`/`HALF_OPEN`), and SSE fallback notifications.
- **Bring Your Own Key (BYOK) & Universal Providers**: Users can add, test, rotate, enable/disable, and select personal provider keys across OpenAI, Groq, OpenRouter, Google Gemini (native adapter), Anthropic (native adapter), DeepSeek, Together AI, Mistral AI, Hugging Face, and admin-approved OpenAI-compatible HTTPS endpoints.
- **Scoped GitHub App Integration (`devfixai`)**: Separated Firebase Authentication (Google & GitHub identity) from GitHub App repository authorization using RS256 App JWTs, short-lived installation access tokens, state verification, and public read-only demo support.
- **Human-in-the-Loop Diff Review & PR Creation**: Side-by-side / unified Monaco Diff Editor, Approve / Reject / Request Changes workflows, live base-commit SHA stale-patch invalidation, and non-default branch PR creation.

---

## Architecture Diagram

```mermaid
flowchart LR
    UI["React + Vite + Monaco UI (Vercel)"] -->|Firebase ID Token + SSE| API["FastAPI Backend /api/v1 (Render)"]
    API --> LG["LangGraph Multi-Agent Orchestrator"]
    LG --> Tools["14-Tool Modular Registry"]
    Tools --> SA["AST / Tree-sitter / Ruff / Bandit"]
    Tools --> GH["GitHub REST API v3 (App JWT + Installation Token)"]
    LG --> GW["Multi-Provider LLM Gateway + BYOK Vault"]
    GW --> BuiltIn["Groq / OpenRouter (Free-Tier Guarded)"]
    GW --> BYOK["Personal Keys: OpenAI / Anthropic / Gemini / Custom HTTPS"]
    API --> DB["MongoDB Atlas"]
```

### Agent Workflow Diagram

```mermaid
flowchart TD
    Req["User Request"] --> Plan["Planner Agent"]
    Plan --> Explore["Repository Explorer Agent"]
    Explore --> Detect["Bug Detection Agent (Static + LLM)"]
    Detect --> Report["Issue Report -> User Selects Issue"]
    Report --> Fix["Fix Generation Agent"]
    Fix --> Val["Validation Agent (Syntax / Diff / Static)"]
    Val -->|Validation Failed, retries < 3| Fix
    Val -->|Validation Passed| Rev["Review Agent"]
    Rev --> Approve{"Explicit Human Approval"}
    Approve -->|Revision Requested| Fix
    Approve -->|Approved + SHA Fresh| GitHub["GitHub Branch + Commit + Pull Request"]
```

---

## Technology Stack

- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, React Router v6, TanStack Query v5, Zustand, Monaco Editor (`@monaco-editor/react`), `react-resizable-panels`, Recharts, Lucide Icons, Sonner, Firebase Web SDK.
- **Backend**: Python 3.12, FastAPI, Pydantic v2, LangGraph, Motor / PyMongo (`MongoDB Atlas`), Firebase Admin SDK, `httpx`, `openai` (`AsyncOpenAI`), `PyJWT[crypto]`, `cryptography` (AES-256-GCM & Fernet), `ruff`, `bandit`, `unidiff`, `tree-sitter`.
- **MCP Integration**: Official `mcp` Python SDK ([mcp-server/server.py](mcp-server/server.py)) exposing read-only demo/static analysis tools.
- **Deployment & CI/CD**: Vercel ([frontend/vercel.json](frontend/vercel.json)), Render ([render.yaml](render.yaml)), Docker ([docker-compose.yml](docker-compose.yml)), GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

---

## Security Architecture

- **Firebase Authentication**: Server-side Firebase Admin ID token verification on every protected REST and SSE route; popup sign-in on desktop to prevent browser partitioned-storage errors.
- **Per-User Ownership & Erasure**: All MongoDB records filter by authenticated `user_id`. `DELETE /api/v1/users/me` removes repositories, scans, issues, fixes, sessions, pull requests, BYOK provider configs, LLM preferences, usage logs, and OAuth states.
- **BYOK Vault & Key Rotation**: Personal API keys are encrypted at rest with AES-256-GCM keyed by external `LLM_ENCRYPTION_MASTER_KEY` with key versioning (`LLM_ENCRYPTION_KEY_VERSION`) and rotation history (`LLM_ENCRYPTION_PREVIOUS_KEYS`), masked in API responses, and scrubbed from exceptions/logs.
- **SSRF Protection**: Custom provider endpoints must use HTTPS, match official preset hosts or administrator `LLM_ALLOWED_CUSTOM_HOSTS`, pass DNS resolution checks blocking loopback/private/link-local/reserved IPs, and disable HTTP redirects (`follow_redirects=False`).
- **Repository & GitHub Guardrails**: Sensitive files (`.env*`, `serviceAccountKey*.json`, `*.pem`, `*.key`) are blocked from reading, detected secrets are redacted before LLM prompts, repository contents are delimited as untrusted data, direct commits to `main`/`master`/default branches are rejected, and base-commit SHA changes invalidate prior approvals.
- **Paid Inference & Private Repo Controls**: `LLM_FREE_ONLY=true` by default prevents paid fallback; personal paid fallback and external processing of private repositories both require explicit opt-in consent.

---

## Local Installation

### Prerequisites
- Python 3.12+
- Node.js 20+
- MongoDB Atlas cluster URI (or local MongoDB for dev)
- Firebase project (Google / GitHub providers + Admin SDK credentials)
- At least one AI credential: server `GROQ_API_KEY` / `OPENROUTER_API_KEY`, or personal BYOK keys added in-app
- Optional for live GitHub repo sync & PRs: GitHub App credentials (`GITHUB_APP_ID`, `GITHUB_APP_SLUG=devfixai`, `GITHUB_APP_PRIVATE_KEY`)

### 1. Single Root Environment Configuration
Copy [.env.example](.env.example) to `.env` in the repository root and configure your values. Both backend (`pydantic-settings`) and frontend (`vite.config.ts` `envDir: ".."`) read from the single root `.env` locally, while Vercel and Render inject environment variables independently in production.

### 2. Backend Setup
```bash
py -3.12 -m venv backend/.venv
backend/.venv/Scripts/activate   # macOS/Linux: source backend/.venv/bin/activate
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload --port 8000
```
OpenAPI docs are served at `http://localhost:8000/docs`.

### 3. Frontend Setup
```bash
cd frontend
npm ci
npm run dev
```

### 4. MCP Server (Optional)
```bash
backend/.venv/Scripts/python.exe mcp-server/server.py
```

---

## Key API Endpoints (`/api/v1`)

- **System**: `GET /health`, `GET /ready`
- **Users**: `GET /api/v1/users/me`, `PATCH /api/v1/users/me`, `DELETE /api/v1/users/me`
- **GitHub App**: `GET /api/v1/github/status`, `GET /api/v1/github/connect`, `GET /api/v1/github/callback`, `POST /api/v1/github/refresh`, `GET /api/v1/github/repositories`, `DELETE /api/v1/github/connection`
- **Repositories**: `POST /api/v1/repositories`, `GET /api/v1/repositories`, `GET /api/v1/repositories/{id}`, `DELETE /api/v1/repositories/{id}`, `GET /api/v1/repositories/{id}/tree`, `GET /api/v1/repositories/{id}/file`, `GET /api/v1/repositories/{id}/branches`
- **Scans & Issues**: `POST /api/v1/repositories/{id}/scan`, `GET /api/v1/scans/{id}`, `GET /api/v1/repositories/{id}/issues`, `GET /api/v1/issues`, `PATCH /api/v1/issues/{id}`
- **Agents & SSE**: `POST /api/v1/agents/sessions`, `GET /api/v1/agents/sessions`, `GET /api/v1/agents/sessions/{id}`, `GET /api/v1/agents/sessions/{id}/stream`, `POST /api/v1/agents/sessions/{id}/cancel`, `POST /api/v1/agents/sessions/{id}/resume`
- **Fixes & PRs**: `POST /api/v1/issues/{id}/fix`, `GET /api/v1/fixes/{id}`, `POST /api/v1/fixes/{id}/validate`, `POST /api/v1/fixes/{id}/approve`, `POST /api/v1/fixes/{id}/reject`, `POST /api/v1/fixes/{id}/revise`, `POST /api/v1/fixes/{id}/pull-request`, `GET /api/v1/pull-requests`
- **One-Click Demo Workspace**: `POST /api/v1/demo/initialize`, `GET /api/v1/demo/session`, `POST /api/v1/demo/reset`, `GET /api/v1/demo/repository`, `POST /api/v1/demo/example-fix`, `POST /api/v1/demo/pull-requests`
- **LLM Gateway & BYOK**: `GET /api/v1/llm/presets`, `GET /api/v1/llm/providers`, `GET /api/v1/llm/models`, `POST /api/v1/llm/models/refresh`, `GET/PATCH /api/v1/llm/preferences`, `GET /api/v1/llm/health`, `GET /api/v1/llm/usage`, `GET /api/v1/llm/usage/summary`, `GET /api/v1/llm/fallback-history`, `GET/POST /api/v1/llm/custom-providers`, `GET/PATCH/DELETE /api/v1/llm/custom-providers/{id}`, `POST /api/v1/llm/custom-providers/{id}/test`, `GET/POST /api/v1/llm/custom-providers/{id}/models(/refresh)`, `POST /api/v1/llm/custom-providers/{id}/rotate-key`

---

## One-Click Demo Mode & Evaluators

Recruiters and evaluators can click **Try Live Demo** on the landing page navbar, hero section, or `/login` without registering or providing API keys:
- Uses Firebase Anonymous Authentication verified server-side (`user_type: "demo"`), automatically initializes an isolated copy of `demo-repository/` (`sample-buggy-app`), and enforces configurable MongoDB TTL expiration (`DEMO_SESSION_TTL_HOURS`) plus per-session and IP-level abuse budgets (`DEMO_MAX_AGENT_SESSIONS`, `DEMO_MAX_LLM_CALLS`).
- Falls back cleanly to transparently labeled **Recorded Demo Walkthrough** findings/patches when live AI providers are unavailable or exhausted, supports simulated **Demo Pull Request** previews without touching real GitHub repositories, and upgrades seamlessly to a permanent Google/GitHub account while preserving demo history.

---

## Testing Commands

```bash
# Backend linter
backend/.venv/Scripts/ruff.exe check --config backend/pyproject.toml backend/app backend/tests

# Backend test suite
backend/.venv/Scripts/pytest.exe -c backend/pyproject.toml backend/tests -q

# Frontend typecheck, build & unit tests
cd frontend && npm run build && npm test
```

---

## Deployment

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for full Render, Vercel, MongoDB Atlas, Firebase, and GitHub App configuration steps, and [docs/PRE_PUSH_AUDIT.md](docs/PRE_PUSH_AUDIT.md) for the pre-push verification report.

---

## Known Limitations & Future Improvements

- **Free-Tier Execution Environment**: Validation in the MVP free-tier environment intentionally performs unified diff parsing, AST/Tree-sitter syntax validation, Ruff, and Bandit static analysis without running untrusted arbitrary repository test suites directly on the backend host.
- **Render Free-Tier Cold Starts & Single-Worker Memory**: In-memory SSE subscriber buses and process-local rate limiters operate per backend instance; scaling horizontally across multiple workers should migrate SSE pub/sub and rate limiting to Redis.
- **Future Improvements**: Isolated ephemeral container sandboxes (e.g., Firecracker/gVisor workers) for full test execution, webhook-driven automatic PR re-validation, and self-hosted local-tunnel gateways for private on-prem inference endpoints.

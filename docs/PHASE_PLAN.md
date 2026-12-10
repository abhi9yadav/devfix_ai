# DevFix AI — Phase-Wise Implementation Plan

## External Credentials & Environment Inventory

### Already Available in Workspace
- `MONGODB_URI`, `MONGODB_USERNAME`, `MONGODB_PASSWORD` (in root `.env`)
- `GROQ_API_TOKEN` (in root `.env`)
- `VITE_FIREBASE_*` config values (in root `.env`)
- `backend/serviceAccountKey.json` (Firebase Admin service account)

### Required / Optional External Credentials
- `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_REDIRECT_URI`: Required for live GitHub OAuth sign-in / private repos / Pull Request creation. Public repo read-only scanning and demo mode work without OAuth credentials (optional unauthenticated/public GitHub API fallback with rate-limit awareness).
- `TOKEN_ENCRYPTION_KEY`: Fernet key generated securely for local/prod encryption of GitHub OAuth tokens.
- `LLM_PROVIDER` (`groq` or `openrouter`), `LLM_MODEL` (configurable, e.g. `llama-3.3-70b-versatile` on Groq), `LLM_API_KEY` (maps cleanly from `GROQ_API_TOKEN`).

---

## Phase 1: Foundation
- [ ] Monorepo folder structure (`backend/`, `frontend/`, `mcp-server/`, `demo-repository/`, `docs/`, `.github/workflows/`)
- [ ] Root `.gitignore` protecting `.env`, `serviceAccountKey.json`, keys, virtualenvs, `node_modules`
- [ ] `.env.example` files for backend and frontend
- [ ] Backend FastAPI core: Pydantic `Settings` with env validation, CORS, security headers, rate limiter, structured logging, `/health` & `/ready`
- [ ] MongoDB Atlas connection (`motor`) with schema indexes across all 9 collections
- [ ] Firebase Admin JWT verification & user provisioning (`GET /api/v1/users/me`, `PATCH /api/v1/users/me`, `DELETE /api/v1/users/me`)
- [ ] Frontend Vite + React + TypeScript + Tailwind + shadcn-style UI primitives + React Router + TanStack Query
- [ ] Firebase Client SDK (`frontend/src/lib/firebase.ts` replacing empty `firbase.js`) with Google & GitHub Auth
- [ ] Protected routes, AppShell sidebar/header layout, Landing Page, Auth Page, Settings Page

## Phase 2: GitHub Integration & Repository Explorer
- [ ] GitHub OAuth endpoints (`connect`, `callback`, `repositories`, `connection` delete) with OAuth state verification & Fernet token encryption
- [ ] SSRF-safe repository URL validation & public GitHub repo import (`POST /api/v1/repositories`)
- [ ] Repository tree & file fetch endpoints with sensitive-file exclusions, size caps, and secret redaction
- [ ] Repositories page (connect GitHub, import URL, demo repo import, list/status/disconnect)
- [ ] IDE-inspired Repository Workspace (left file explorer + search, center Monaco editor + tabs, right AI/issues panel)

## Phase 3: AI Repository Analysis (LangGraph + Tools)
- [ ] Provider-agnostic LLM client supporting Groq and OpenRouter (configurable model & function calling)
- [ ] Modular Tool Registry (14 tools with Pydantic schemas, timeouts, logging, authorization)
- [ ] Prompt-injection delimiters & secret redaction pipeline
- [ ] Static analyzers: Python `ast` + `ruff` + `bandit`; JS/TS tree-sitter/structural analyzer
- [ ] LangGraph `Planner` -> `Explorer` -> `Detector` workflow with MongoDB state persistence & loop/token guards
- [ ] Scan API (`POST /api/v1/repositories/{id}/scan`, `GET /api/v1/scans/{id}`, `GET /api/v1/repositories/{id}/issues`)
- [ ] Issues page with filters, actions (view, fix, dismiss, resolve), and confirmed-static vs AI-hypothesis distinction

## Phase 4: Automated Code Fixing & Validation
- [ ] LangGraph `Fixer` -> `Validator` (up to 3 retries) -> `Reviewer` workflow
- [ ] Patch application dry-run, syntax validation, static analysis delta check, honest sandbox reporting
- [ ] Fix endpoints (`POST /api/v1/issues/{id}/fix`, `GET /api/v1/fixes/{id}`, `validate`, `approve`, `reject`, `revise`)
- [ ] Fix Review Page with Monaco Side-by-Side Diff Editor, +/- line counts, validation/review panels, and HITL actions

## Phase 5: GitHub Pull Requests
- [ ] Approval & permission verification (`check_repository_permissions`)
- [ ] Stale-patch detection (`base_commit_sha` comparison against live GitHub branch HEAD)
- [ ] Dedicated feature branch creation (default branch protected), commit, and PR creation (`POST /api/v1/fixes/{id}/pull-request`)
- [ ] Audit log & `pull_requests` MongoDB collection persistence

## Phase 6: Real-Time SSE, Analytics, History & Polish
- [ ] SSE endpoint (`GET /api/v1/agents/sessions/{id}/stream`) + cancel endpoint
- [ ] Agent Execution Page with live SSE timeline, tool calls, inspected files, token usage, cancel/retry
- [ ] Dashboard stats endpoint (`GET /api/v1/dashboard/stats`) & Recharts severity/activity visualizations
- [ ] Execution History page & Settings page (preferences, theme, data deletion)
- [ ] MCP Server (`mcp-server/`) exposing safe read-only & analysis tools

## Phase 7: Demo Repository, Testing, CI/CD & Deployment Docs
- [ ] `demo-repository/` with Python & TypeScript intentional bugs, failing unit tests, and expected behavior docs
- [ ] Backend `pytest` suite (auth, ownership, SSRF/path traversal, secret redaction, tool schemas, agent limits, LLM parsing, patch/stale-check, PR flow)
- [ ] Frontend Vitest / TypeScript build & component tests
- [ ] `Dockerfile`, `docker-compose.yml`, Render/Vercel deployment configs, `.github/workflows/ci.yml`
- [ ] Comprehensive `README.md`, `docs/DEMO_SCRIPT.md`, and final verification report

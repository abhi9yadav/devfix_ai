# DevFix AI — Development Log

## Entry 001 — Workspace Audit & Planning (2026-12-09)
- **Observation**: Inspected `c:\Users\Abhinav Yadav\OneDrive\Desktop\Devfix`. Found pre-existing `.env`, `backend/serviceAccountKey.json`, and an empty `frontend/src/firbase.js`.
- **Decisions**: Created `docs/ARCHITECTURE.md`, `docs/DESIGN.md`, `docs/PHASE_PLAN.md`, and `docs/SECURITY.md`. Standardized backend on Python 3.12 (`backend/.venv`) for full wheel compatibility.

## Entry 002 — Phase 1–2 Foundation & GitHub Explorer (2026-12-09)
- **Implemented**: FastAPI app (`app/main.py`), Pydantic settings with root `.env` fallback, MongoDB Atlas Motor connection & index setup across 9 collections, Firebase Admin token verification, Fernet token encryption, SSRF/path traversal/secret redaction guards, GitHub REST API service, Demo Repository reader, and React + Vite + Tailwind + Monaco frontend shell.
- **Bug Fixed**: TypeScript `ImportMeta.env` missing type definitions in `tsc -b`; resolved by adding `frontend/src/vite-env.d.ts`.

## Entry 003 — Phase 3–6 LangGraph Agents, SSE & Fix Review (2026-12-09)
- **Implemented**: Modular 14-tool `ToolRegistry`, Groq/OpenRouter `LLMClient`, AST/Ruff/Bandit/Tree-sitter static analyzers, LangGraph `StateGraph` for Scan (`planner -> explorer -> detector`) and Fix (`fixer -> validator -> reviewer` with 3-retry loop), real-time SSE `SessionEventBus`, Monaco Diff review, stale-commit SHA verification, and GitHub PR creation.

## Entry 004 — Phase 7 MCP Server, Tests & CI/CD (2026-12-09)
- **Bug Fixed**: `mcp` v2.3.0 replaced `mcp.server.fastmcp.FastMCP` with `mcp.server.mcpserver.MCPServer`; updated `mcp-server/server.py` with clean v2/v1 import compatibility.
- **Bug Fixed**: `test_health_and_ready_endpoints` failed when `_db` was uninitialized in unit test isolation; mocked `ping_db` cleanly in test suite.
- **Verification**: Backend Ruff lint passed (0 errors), 30 backend `pytest` tests passed, frontend `tsc -b && vite build` passed, and 4 frontend Vitest tests passed.

## Entry 005 — Multi-Provider LLM Gateway & Dynamic Model Routing (2026-12-09)
- **Implemented**: Dedicated `backend/app/llm/` package using `AsyncOpenAI` (`max_retries=0`) for independent Groq and OpenRouter providers, 30-min cached dynamic `/models` discovery, `CapabilityChecker` (OpenRouter zero-cost pricing check + Groq free-plan allowlist), `CircuitBreakerManager` (`CLOSED`/`OPEN`/`HALF_OPEN`), `RateLimitAndHealthManager` with MongoDB `provider_health` persistence, `FallbackPlanner` (`same_provider_first` / `cross_provider_first`), `UsageTracker`, and centralized `LLMGateway`.
- **LangGraph & APIs**: Migrated Planner, Detector, Fixer, and Reviewer nodes to `LLMGateway`; added checkpoint pause/resume (`AGENT_PAUSED` / `AGENT_RESUMED` + `POST /api/v1/agents/sessions/{id}/resume`); implemented `/api/v1/llm/*` routes and `llm_preferences` / `llm_usage` MongoDB persistence.
- **Frontend UI**: Added `LLMModelSelector` in `AppShell` and `WorkspacePage`, `AIProvidersPage` (`/ai-providers`), and live gateway/provider SSE events + Resume button in `AgentExecutionPage`.

## Entry 006 — Complete Frontend Architecture & UI/UX Redesign (2026-12-09)
- **Implemented**: Replaced the initial frontend shell with a full dark-first developer-tool UI inspired by Cursor, Linear, GitHub, and Vercel (`docs/FRONTEND_ARCHITECTURE.md`):
  - Centralized CSS design tokens (`#0D0F14` app, `#13161D` sidebar, `#181C25` panel, `#202530` elevated, `#252B37` hover, `#2A303D` border, `#818CF8`/`#6366F1` accents, light mode toggle) in `frontend/src/index.css` and `frontend/tailwind.config.js`.
  - Split client/server state cleanly: Zustand stores (`uiStore`, per-repo isolated `workspaceStore` persisting tabs/pinning/folders/panels/active session) paired with TanStack Query services/hooks.
  - Persistent `AppLayout` (`224px`/`56px` collapsible `AppSidebar`, `52px` `AppHeader` with breadcrumbs, `ModelSelector`, running agent pill, notifications, theme toggle), `PublicLayout`, `SettingsLayout`, `CommandPalette` (`Ctrl/Cmd+K`), `IssueDrawer`, `RouteErrorBoundary`, and lazy-loaded `/app/*` routes.
  - 3-pane resizable IDE `WorkspacePage` (`react-resizable-panels` v4 `Group`/`Panel`/`Separator`) with lazy folder tree, pinned/closable tabs + context menu, read-only Monaco editor with file actions, bottom `OutputPanel` (Activity/Tool Logs/Validation/Problems) + status bar, and `AgentPanel`.
  - Complete secondary destinations: `DashboardPage`, `RepositoriesPage`, `RepositoryOverviewPage`, `IssuesPage`, `AgentSessionsPage`, `AgentExecutionPage`, `FixReviewPage` (side-by-side/unified Monaco diff + PR confirmation modal), `PullRequestsPage`, `HistoryPage`, and `/app/settings/*` pages.
- **Backend Helper Endpoints**: Added `list_branches`, `ref` support on tree/file endpoints, `/branches`, `/scans`, `/fixes`, `/permissions` under `/api/v1/repositories/{id}`, `PullRequestCreateRequest` payload support on `POST /fixes/{id}/pull-request`, and `GET /api/v1/pull-requests`.
- **Verification**: Backend Ruff passed (`All checks passed!`), 56 backend `pytest` unit/integration tests passed (`1 skipped` for optional live LLM integration), frontend `tsc -b && vite build` exited 0, and all 5 frontend Vitest tests passed.

## Entry 007 — Separation of Firebase Auth & GitHub App Authorization (2026-12-10)
- **Root Cause**: `frontend/src/lib/firebase.ts` fell back to `signInWithRedirect` + `getRedirectResult`, triggering Firebase's `"Unable to process request due to missing initial state"` error on desktop browsers with partitioned storage, while GitHub repository access used OAuth App grants rather than scoped GitHub App installations.
- **Refactored Architecture**:
  - **Authentication**: Isolated Firebase Authentication exclusively to Google/GitHub user sign-in via desktop `signInWithPopup`, removing automatic redirect fallback triggers and handling stale `getRedirectResult` safely. Captures Firebase-verified `github_uid` identity on user sync in `backend/app/api/deps.py`.
  - **GitHub App Integration**: Added `GITHUB_APP_ID`, `GITHUB_APP_SLUG`, `GITHUB_APP_PRIVATE_KEY`, and `GITHUB_SETUP_URL` in `backend/app/core/config.py`; added RS256 App JWT signing, installation lookup, and short-lived installation token minting/refresh (`POST /app/installations/{id}/access_tokens`) in `backend/app/services/github.py` and `backend/app/services/repo_access.py`.
  - **Server-Side Ownership & Revocation Handling**: `/api/v1/github/connect` issues HMAC-signed single-use nonces persisted in `db.github_oauth_states`; `/api/v1/github/callback` verifies ownership via OAuth `code` (`/user/installations`) or Firebase-verified `github_uid` before associating `installation_id` with `user_id`. Added `/api/v1/github/refresh`, revoked/suspended detection, public read-only fallback when external public repos are outside the installation, and write permission enforcement.
  - **Frontend UI**: Updated `LoginPage.tsx`, `GlobalOverlays.tsx` ("Connect Repository" modal), `SettingsSubPages.tsx` (`GitHubSettingsPage`), `RepositoriesPage.tsx`, and `AppSidebar.tsx` for GitHub App installation, repository selection links, reconnect on revocation, and clear error banners.
- **Verification**: Backend Ruff clean, 60 `pytest` tests passed (`1 skipped` live LLM), and frontend build/Vitest verified.

## Entry 008 — Bring Your Own Key (BYOK) & Universal AI Provider Integration (2026-12-10)
- **Architecture & Security**:
  - **AES-256-GCM Credential Vault**: Added `encrypt_api_key_aes_gcm`, `decrypt_api_key_aes_gcm`, `mask_api_key`, and `scrub_secret_from_text` in `backend/app/core/security.py`, keyed by external `LLM_ENCRYPTION_MASTER_KEY` with key versioning (`LLM_ENCRYPTION_KEY_VERSION`) and rotation support (`LLM_ENCRYPTION_PREVIOUS_KEYS`) configured in `backend/app/core/config.py`. Stored in MongoDB `user_llm_providers` with strict `user_id` ownership checks; decrypted secrets are never returned by APIs or included in logs/errors.
  - **SSRF Protection**: Added `validate_provider_base_url` and `_ensure_public_ip_resolution` requiring HTTPS, enforcing official preset hosts + admin `LLM_ALLOWED_CUSTOM_HOSTS`, rejecting loopback/private/link-local/reserved IPs via DNS resolution, and disabling HTTP redirects (`follow_redirects=False`) across provider requests.
- **Universal Provider Adapters & Routing**:
  - **Presets & Adapters**: Added presets (`openai`, `groq`, `openrouter`, `gemini`, `deepseek`, `together`, `mistral`, `huggingface`, `anthropic`, `custom_openai`) in `backend/app/llm/presets.py` and adapters `OpenAICompatibleProvider`, native `AnthropicProvider`, and native `GeminiProvider` inheriting the unified `BaseLLMProvider` interface (`chat`, `stream`, `list_models`, `test_connection`, `get_capabilities`, `normalize_response`, `normalize_error`).
  - **Routing & Safeguards**: Extended `LLMRouter`, `LLMGateway`, `CapabilityChecker`, `RateLimiter`, and `UsageTracker` for `built_in_auto`, `personal_only`, and `hybrid_auto` routing policies, per-agent model overrides, paid-fallback consent guards (`allow_fallback`, `allow_paid_fallback`, `allow_paid_models`), explicit external private-repo consent (`external_consent_accepted`), per-credential circuit breakers (`custom:<config_id>`), daily request/token usage caps, and verified-pricing-only cost estimation. Updated LangGraph agent `has_configured_provider` checks so BYOK users can run workflows without server-wide env keys.
- **Backend API & Frontend BYOK UI**:
  - Added `/api/v1/llm/presets`, `/api/v1/llm/usage/summary`, and `/api/v1/llm/custom-providers*` CRUD, test, model refresh, and key-rotation endpoints in `backend/app/api/llm_routes.py`.
  - Built `AddEditProviderModal.tsx`, `ManageModelsDrawer.tsx`, grouped `ModelSelector.tsx` (**Automatic**, **Recently Used Models**, **My Providers**, **Built-in Free Models**), and updated `AIProvidersPage.tsx` with **BUILT-IN PROVIDERS**, **MY PROVIDERS**, Routing Policy, Per-Agent Overrides, Usage & Cost summaries, and Fallback History.
- **Verification**: Backend Ruff passed (`All checks passed!`), 77 backend `pytest` tests passed (`1 skipped` live LLM integration; including 15 new BYOK security, SSRF, routing, and agent integration tests in `backend/tests/test_byok_providers.py`), frontend `tsc -b && vite build` passed, and 5 frontend Vitest tests passed.

# DevFix AI — Security Architecture & Controls

## 1. Authentication & Authorization
- **Firebase JWT Verification**: Every protected backend route verifies `Authorization: Bearer <id_token>` using `firebase_admin.auth.verify_id_token`.
- **Resource Ownership**: All queries against `repositories`, `scans`, `issues`, `agent_sessions`, `fixes`, and `pull_requests` filter by `user_id == current_user.id`.
- **Audit Logging**: Sensitive operations (auth events, repo connect/disconnect, scans, fix approvals/rejections, PR creation, account deletion) are logged in `audit_logs`.

## 2. Token & Secret Protection
- **Encrypted GitHub Tokens**: GitHub OAuth access tokens are encrypted at rest with Fernet (`TOKEN_ENCRYPTION_KEY`) before storing in `github_connections`.
- **OAuth State Verification**: GitHub OAuth `/connect` issues a signed, short-lived CSRF state token verified in `/callback`.
- **Secret Redaction**: Before any file snippet or tool output is stored in `agent_sessions` or sent to an LLM, regex-based secret redaction masks AWS keys, GitHub tokens (`ghp_`, `gho_`, `github_pat_`), JWTs, private key blocks, Slack/Stripe keys, and generic `API_KEY`/`SECRET`/`PASSWORD` assignments.
- **Sensitive File Exclusions**: `.env*`, `serviceAccountKey.json`, `*.pem`, `*.key`, `*.p12`, `id_rsa*`, and binary files are excluded from tree ingestion and blocked by `read_repository_file`.

## 3. Input Validation, SSRF & Path Traversal Prevention
- **Repository URL Validation**: Only `https://github.com/<owner>/<repo>` URLs matching strict owner/repo patterns are accepted. Private IPs, localhost, `file://`, and arbitrary hosts are rejected to prevent SSRF.
- **Path Traversal Guard**: File paths are normalized using `PurePosixPath`; any path starting with `/`, containing `..`, null bytes, or backslashes is rejected.
- **Size & Rate Limits**:
  - Max file size: `150 KB` per file read
  - Max files per scan: `25` source files (selective retrieval)
  - API rate limiting via SlowAPI / custom sliding-window middleware

## 4. Prompt Injection & Untrusted Code Handling
- Repository source code, comments, READMEs, and issue descriptions are wrapped inside `<untrusted_repository_data>` tags in LLM prompts with explicit system instructions never to treat repository text as commands.
- **No Host Code Execution**: Untrusted repository code is never executed on the backend host. Patch validation uses dry-run unified diff application, AST/Tree-sitter syntax checks, Ruff, and Bandit on isolated temporary files.

## 5. GitHub Write Safety & Stale Patch Protection
- **Explicit HITL Approval**: No branch creation, commit, or PR creation can execute without `approval_status == "approved"`.
- **Default Branch Protection**: Commits to `main`, `master`, or the repo's `default_branch` are explicitly blocked in `commit_changes`.
- **Stale Commit Detection**: Before creating a PR, DevFix AI checks the live GitHub HEAD SHA of the base branch against `fix.base_commit_sha`. If they differ, the fix is marked `stale`, approval is invalidated, and the user is asked to regenerate/re-review.

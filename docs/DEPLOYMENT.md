# DevFix AI — Production Deployment Guide

This guide covers deploying **DevFix AI** across **Render** (FastAPI backend), **Vercel** (React/Vite frontend), **MongoDB Atlas** (database), **Firebase Authentication**, and the **GitHub App (`devfixai`)**.

---

## 1. MongoDB Atlas Setup

1. Create a MongoDB Atlas cluster (M0 Free Tier works for development/MVP) and database `devfix_ai`.
2. Create a database user with `readWrite` permissions on `devfix_ai`.
3. Under **Network Access**, allow Render's outbound dynamic IPs (`0.0.0.0/0` unless using Render static egress IPs) because Render free-tier web services do not have fixed outbound IPs.
4. Copy the SRV connection string (`mongodb+srv://<user>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority`).

---

## 2. Backend Deployment on Render

Configured in [render.yaml](../render.yaml):

- **Service Type**: Web Service
- **Environment / Runtime**: Docker
- **Root Directory**: *(leave empty / repository root)*
- **Dockerfile Path**: `./backend/Dockerfile`
- **Docker Build Context Directory**: `.`
- **Health Check Path**: `/health`
- **Readiness Endpoint**: `/ready`
- **Port Binding**: Dynamically binds `0.0.0.0:${PORT:-8000}` via container `CMD`

### Required Render Environment Variables
Set all sensitive variables directly in the Render Dashboard (`sync: false` in `render.yaml`):

| Variable | Notes |
| --- | --- |
| `ENVIRONMENT` | `production` (triggers mandatory startup validation in `lifespan`) |
| `MONGODB_URI` | MongoDB Atlas SRV connection string |
| `MONGODB_DATABASE` | `devfix_ai` |
| `FIREBASE_PROJECT_ID` | Your Firebase project ID |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | Single-line JSON string of your Firebase service account credentials |
| `GITHUB_APP_ID` | Numeric GitHub App ID |
| `GITHUB_APP_SLUG` | `devfixai` |
| `GITHUB_APP_PRIVATE_KEY` | RSA `.pem` private key contents (multiline PEM or `\n`-escaped) |
| `GITHUB_SETUP_URL` | `https://<your-backend>.onrender.com/api/v1/github/callback` |
| `GITHUB_CLIENT_ID` | GitHub App OAuth Client ID (for linking existing installations) |
| `GITHUB_CLIENT_SECRET` | GitHub App OAuth Client Secret |
| `GROQ_API_KEY` | Built-in Groq API key (optional if users use BYOK/OpenRouter) |
| `OPENROUTER_API_KEY` | Built-in OpenRouter API key (optional if users use BYOK/Groq) |
| `LLM_FREE_ONLY` | `true` (recommended default) |
| `TOKEN_ENCRYPTION_KEY` | Dedicated URL-safe base64 Fernet key (do **not** rotate casually if tokens exist) |
| `OAUTH_STATE_SECRET` | High-entropy random hex string for HMAC OAuth state signing |
| `LLM_ENCRYPTION_MASTER_KEY` | Dedicated high-entropy master key for AES-256-GCM BYOK encryption |
| `LLM_ENCRYPTION_KEY_VERSION` | `v1` |
| `LLM_ALLOWED_CUSTOM_HOSTS` | Comma-separated additional approved HTTPS hostnames for custom OpenAI endpoints (optional) |
| `FRONTEND_URL` | `https://<your-frontend>.vercel.app` (no trailing slash) |
| `BACKEND_URL` | `https://<your-backend>.onrender.com` (no trailing slash) |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins if using preview/custom domains |

> **Render Free-Tier Notes**: Free-tier services sleep after 15 minutes of inactivity and use an ephemeral filesystem. All durable data (repositories, sessions, Graph checkpoints, fixes, PRs, encrypted BYOK keys) is persisted in MongoDB Atlas. Long agent runs that lose their SSE connection can be resumed automatically from MongoDB state via `POST /api/v1/agents/sessions/{id}/resume` or the EventSource reconnect logic.

---

## 3. Frontend Deployment on Vercel

Configured in [frontend/vercel.json](../frontend/vercel.json):

- **Framework Preset**: Vite
- **Root Directory**: `frontend`
- **Build Command**: `npm run build` (`tsc -b && vite build`)
- **Output Directory**: `dist`
- **SPA Routing & Popup Auth Headers**: `frontend/vercel.json` serves `Cross-Origin-Opener-Policy: same-origin-allow-popups` for Firebase `signInWithPopup` and rewrites `/(.*)` to `/index.html` for React Router deep links.

### Required Vercel Environment Variables (`VITE_*` public client config only)

- `VITE_API_BASE_URL=https://<your-backend>.onrender.com/api/v1`
- `VITE_FIREBASE_API_KEY=...`
- `VITE_FIREBASE_AUTH_DOMAIN=...`
- `VITE_FIREBASE_PROJECT_ID=...`
- `VITE_FIREBASE_STORAGE_BUCKET=...`
- `VITE_FIREBASE_MESSAGING_SENDER_ID=...`
- `VITE_FIREBASE_APP_ID=...`

> Never place backend secrets (`FIREBASE_SERVICE_ACCOUNT_JSON`, `GITHUB_CLIENT_SECRET`, `GROQ_API_KEY`, `TOKEN_ENCRYPTION_KEY`, `LLM_ENCRYPTION_MASTER_KEY`) in Vercel environment variables.

---

## 4. Firebase Authentication Configuration

1. Open **Firebase Console -> Authentication -> Sign-in method** and ensure **Google**, **GitHub**, and **Anonymous** (required for **Try Live Demo**) are enabled.
2. Open **Firebase Console -> Authentication -> Settings -> Authorized domains** and add:
   - Your production Vercel domain (e.g., `<your-app>.vercel.app`)
   - Any custom frontend domain
   - `localhost` (for local development)

---

## 5. GitHub App (`devfixai`) Production Configuration

In **GitHub -> Settings -> Developer settings -> GitHub Apps -> devfixai**:

- **Setup URL**: `https://<your-backend>.onrender.com/api/v1/github/callback`
- **Callback URL (User authorization)**: `https://<your-backend>.onrender.com/api/v1/github/callback`
- **Redirect on update**: Checked
- **Request user authorization (OAuth) during installation**: Recommended enabled (allows seamless installation linking without requiring uninstall)
- **Repository permissions**:
  - **Contents**: Read and write (branch creation & file commits on non-default branches)
  - **Pull requests**: Read and write (opening pull requests)
  - **Metadata**: Read-only (mandatory)
- **Private keys**: Generate a `.pem` private key and store it in Render as `GITHUB_APP_PRIVATE_KEY`.

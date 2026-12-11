from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import get_settings
from app.schemas.user import serialize_doc, utcnow
from app.services.audit import log_audit_event
from app.services.events import event_bus
from app.services.github import DemoRepositoryReader
from app.services.repo_access import fetch_repo_head_sha
from app.services.static_analysis import (
    build_unified_diff,
    run_static_checks,
    verify_unified_diff_parses,
)

# Recorded demo findings mapped strictly to the immutable bundled demo-repository files.
# Used ONLY when DEMO_ALLOW_LIVE_AI is disabled, no free-tier providers are configured/available,
# or the demo session/IP LLM budget is exhausted — never fabricated as live AI output.
RECORDED_DEMO_FINDINGS: list[dict[str, Any]] = [
    {
        "title": "[Recorded Demo] calculate_discounted_price returns discount amount instead of final price",
        "description": "The function computes price * (discount_percent / 100.0) and returns the discount amount directly instead of subtracting it from price.",
        "severity": "high",
        "category": "logic_error",
        "source_type": "ai_hypothesis",
        "file_path": "python_service/pricing.py",
        "line_start": 6,
        "line_end": 11,
        "root_cause": "Returning discount_amount instead of price * (1 - discount_percent / 100.0) violates pricing contract and breaks unit tests.",
        "evidence": "return round(discount_amount, 2) on line 11 of python_service/pricing.py",
        "confidence": 0.99,
        "recommended_solution": "Validate that price >= 0 and 0 <= discount_percent <= 100, then return round(price * (1 - discount_percent / 100.0), 2).",
        "estimated_impact": "Fixes incorrect customer pricing calculations and resolves failing pricing unit tests.",
        "language": "python",
    },
    {
        "title": "[Recorded Demo] paginate_items has off-by-one boundary error skipping first item",
        "description": "The start index calculation adds + 1 ((page - 1) * page_size + 1), skipping the first element on every page.",
        "severity": "medium",
        "category": "boundary_error",
        "source_type": "ai_hypothesis",
        "file_path": "python_service/pricing.py",
        "line_start": 14,
        "line_end": 21,
        "root_cause": "Adding + 1 turns 0-based Python list slicing into a 1-based offset, dropping index 0 on page 1.",
        "evidence": "start = (page - 1) * page_size + 1 on line 19",
        "confidence": 0.98,
        "recommended_solution": "Compute start = (page - 1) * page_size and return items[start : start + page_size].",
        "estimated_impact": "Restores accurate pagination slices without missing records.",
        "language": "python",
    },
    {
        "title": "[Recorded Demo] parse_order_total lacks missing-key and ValueError handling",
        "description": "Direct dictionary indexing payload['total'] and unguarded float() conversion crash on empty or malformed payloads.",
        "severity": "medium",
        "category": "error_handling",
        "source_type": "ai_hypothesis",
        "file_path": "python_service/pricing.py",
        "line_start": 24,
        "line_end": 28,
        "root_cause": "Missing payload.get('total') default and TypeError/ValueError try-except guard.",
        "evidence": "raw_total = payload['total']; return float(raw_total)",
        "confidence": 0.96,
        "recommended_solution": "Read payload.get('total', 0.0) and safely coerce inside a try/except (TypeError, ValueError) block.",
        "estimated_impact": "Prevents KeyError/ValueError exceptions on optional or invalid payloads.",
        "language": "python",
    },
    {
        "title": "[Recorded Demo] loadDisplayName misses await on fetchUserProfile and null check",
        "description": "Calling fetchUserProfile(userId) without await yields a Promise object cast via 'as unknown', and non-null assertion profile!.name! crashes when profile is null.",
        "severity": "high",
        "category": "async_null_safety",
        "source_type": "ai_hypothesis",
        "file_path": "ts_service/userLoader.ts",
        "line_start": 18,
        "line_end": 23,
        "root_cause": "Missing await keyword and unsafe TypeScript non-null assertions (!) bypass null checks.",
        "evidence": "const profile = fetchUserProfile(userId) as unknown as UserProfile | null;",
        "confidence": 0.99,
        "recommended_solution": "Await fetchUserProfile(userId) and guard profile?.name with a fallback string when null.",
        "estimated_impact": "Eliminates Promise dereferencing bugs and runtime TypeError crashes.",
        "language": "typescript",
    },
]

_FIXED_PRICING_PY = '''from __future__ import annotations

from typing import Any


def calculate_discounted_price(price: float, discount_percent: float) -> float:
    """Return final price after applying discount_percent (0-100)."""
    if price < 0 or not (0 <= discount_percent <= 100):
        raise ValueError("Price must be non-negative and discount_percent must be between 0 and 100.")
    final_price = price * (1.0 - (discount_percent / 100.0))
    return round(final_price, 2)


def paginate_items(items: list[Any], page: int, page_size: int) -> list[Any]:
    """Return 1-indexed page slice of items."""
    if page < 1 or page_size < 1:
        return []
    start = (page - 1) * page_size
    end = start + page_size
    return items[start:end]


def parse_order_total(payload: dict[str, Any]) -> float:
    """Extract and parse numeric order total from request payload."""
    raw_total = payload.get("total", 0.0)
    if raw_total is None:
        return 0.0
    try:
        return float(raw_total)
    except (TypeError, ValueError):
        return 0.0
'''

_FIXED_USER_LOADER_TS = '''export interface UserProfile {
  id: string;
  name: string | null;
  role: string;
}

async function fetchUserProfile(userId: string): Promise<UserProfile | null> {
  if (!userId) {
    return null;
  }
  return Promise.resolve({
    id: userId,
    name: "Ada Lovelace",
    role: "engineer",
  });
}

export async function loadDisplayName(userId: string): Promise<string> {
  const profile = await fetchUserProfile(userId);
  if (!profile || !profile.name) {
    return "Unknown User";
  }
  return profile.name.trim();
}
'''


def hash_client_ip(client_ip: str) -> str:
    secret = get_settings().resolved_oauth_secret.encode("utf-8")
    raw = (client_ip or "unknown").strip().encode("utf-8")
    return hmac.new(secret, raw, hashlib.sha256).hexdigest()[:24]


def _parse_dt(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=UTC)
    if isinstance(raw, str) and raw:
        try:
            dt = datetime.fromisoformat(raw)
            return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def demo_expiry_for_user(user: dict[str, Any] | None) -> datetime | None:
    if not user or user.get("user_type") != "demo":
        return None
    parsed = _parse_dt(user.get("demo_expires_at"))
    if parsed:
        return parsed
    return utcnow() + timedelta(hours=get_settings().demo_session_ttl_hours)


class DemoService:
    """Manages isolated demo workspaces, TTL persistence, abuse-resistant budgets, and simulated PRs."""

    async def _get_or_init_demo_repo(
        self,
        user: dict[str, Any],
        db: AsyncIOMotorDatabase,
        expires_at: datetime | None,
    ) -> dict[str, Any]:
        uid = user["id"]
        full_name = "devfix-demo/sample-buggy-app"
        existing = await db.repositories.find_one({"user_id": uid, "full_name": full_name})
        if existing:
            return serialize_doc(existing)  # type: ignore[return-value]

        now = utcnow()
        doc: dict[str, Any] = {
            "user_id": uid,
            "github_repository_id": None,
            "name": "sample-buggy-app",
            "owner": "devfix-demo",
            "full_name": full_name,
            "repository_url": "https://github.com/devfix-demo/sample-buggy-app",
            "default_branch": "main",
            "language": "Python / TypeScript",
            "is_demo": True,
            "last_scan_at": None,
            "created_at": now,
        }
        if expires_at is not None:
            doc["expires_at"] = expires_at
        res = await db.repositories.insert_one(doc)
        doc["_id"] = res.inserted_id
        return serialize_doc(doc)  # type: ignore[return-value]

    async def initialize_demo_session(
        self,
        user: dict[str, Any],
        db: AsyncIOMotorDatabase,
        *,
        client_ip: str = "",
    ) -> dict[str, Any]:
        settings = get_settings()
        if not settings.demo_mode_enabled:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Demo workspace mode is currently disabled.",
            )

        uid = user["id"]
        expires_at = demo_expiry_for_user(user)
        repo = await self._get_or_init_demo_repo(user, db, expires_at)
        now = utcnow()
        ip_h = hash_client_ip(client_ip)

        session_doc = await db.demo_sessions.find_one({"user_id": uid})
        if not session_doc:
            # Enforce anti-abuse session creation cap per IP per hour
            if ip_h:
                ip_doc = await db.demo_ip_usage.find_one({"ip_hash": ip_h})
                if ip_doc and int(ip_doc.get("sessions_created", 0)) >= settings.demo_max_sessions_per_ip_hour:
                    ip_exp = _parse_dt(ip_doc.get("expires_at"))
                    if not ip_exp or ip_exp > now:
                        raise HTTPException(
                            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Too many demo sessions initialized from this network recently. Please wait before starting a new demo.",
                        )
                await db.demo_ip_usage.update_one(
                    {"ip_hash": ip_h},
                    {
                        "$inc": {"sessions_created": 1},
                        "$setOnInsert": {
                            "llm_calls": 0,
                            "created_at": now,
                            "expires_at": now + timedelta(hours=1),
                        },
                    },
                    upsert=True,
                )

            session_doc = {
                "user_id": uid,
                "firebase_uid": user.get("firebase_uid", ""),
                "ip_hash": ip_h,
                "demo_repository_id": repo["id"],
                "created_at": now,
                "expires_at": expires_at or (now + timedelta(hours=settings.demo_session_ttl_hours)),
                "usage": {
                    "agent_sessions_started": 0,
                    "llm_calls": 0,
                    "fixes_generated": 0,
                    "pull_requests_previewed": 0,
                },
            }
            ins = await db.demo_sessions.insert_one(session_doc)
            session_doc["_id"] = ins.inserted_id
            await log_audit_event(
                user_id=uid,
                action="demo.session_initialized",
                resource_type="demo_session",
                resource_id=str(ins.inserted_id),
                ip_address=client_ip,
            )
        elif session_doc.get("demo_repository_id") != repo["id"]:
            await db.demo_sessions.update_one(
                {"user_id": uid},
                {"$set": {"demo_repository_id": repo["id"]}},
            )
            session_doc["demo_repository_id"] = repo["id"]

        return await self.build_session_payload(user, session_doc, repo, db, client_ip=client_ip)

    async def build_session_payload(
        self,
        user: dict[str, Any],
        session_doc: dict[str, Any],
        repo: dict[str, Any],
        db: AsyncIOMotorDatabase,
        *,
        client_ip: str = "",
    ) -> dict[str, Any]:
        settings = get_settings()
        uid = user["id"]
        serialized = serialize_doc(session_doc) or {}
        usage = dict(serialized.get("usage") or {})

        open_issues = await db.issues.count_documents({"repository_id": repo["id"], "user_id": uid, "status": "open"})
        latest_fix = await db.fixes.find_one({"user_id": uid}, sort=[("created_at", -1)])
        latest_session = await db.agent_sessions.find_one({"user_id": uid}, sort=[("started_at", -1)])
        pr_count = await db.pull_requests.count_documents({"user_id": uid})

        ip_llm_calls = 0
        ip_h = serialized.get("ip_hash") or hash_client_ip(client_ip)
        if ip_h:
            ip_doc = await db.demo_ip_usage.find_one({"ip_hash": ip_h})
            if ip_doc:
                ip_llm_calls = int(ip_doc.get("llm_calls", 0))

        effective_llm_calls = max(int(usage.get("llm_calls", 0)), ip_llm_calls)
        return {
            "demo_session_id": serialized.get("id", ""),
            "user_id": uid,
            "user_type": user.get("user_type", "demo"),
            "created_at": serialized.get("created_at"),
            "expires_at": serialized.get("expires_at"),
            "demo_repository": {
                **repo,
                "open_issues_count": open_issues,
            },
            "latest_session_id": str(latest_session["_id"]) if latest_session else None,
            "latest_fix_id": str(latest_fix["_id"]) if latest_fix else None,
            "pull_requests_count": pr_count,
            "usage": {
                "agent_sessions_started": int(usage.get("agent_sessions_started", 0)),
                "llm_calls": int(usage.get("llm_calls", 0)),
                "effective_network_llm_calls": effective_llm_calls,
                "fixes_generated": int(usage.get("fixes_generated", 0)),
                "pull_requests_previewed": int(usage.get("pull_requests_previewed", 0)),
            },
            "limits": {
                "max_agent_sessions": settings.demo_max_agent_sessions,
                "max_llm_calls": settings.demo_max_llm_calls,
                "allow_live_ai": settings.demo_allow_live_ai,
                "allow_real_github_writes": settings.demo_allow_real_github_writes,
                "remaining_agent_sessions": max(
                    0, settings.demo_max_agent_sessions - int(usage.get("agent_sessions_started", 0))
                ),
                "remaining_llm_calls": max(0, settings.demo_max_llm_calls - effective_llm_calls),
            },
            "recorded_walkthrough_available": True,
        }

    async def reset_demo_workspace(
        self,
        user: dict[str, Any],
        db: AsyncIOMotorDatabase,
        *,
        client_ip: str = "",
    ) -> dict[str, Any]:
        uid = user["id"]
        # Safely cancel any active running sessions before purging isolated demo records
        running = await db.agent_sessions.find({"user_id": uid, "status": "running"}).to_list(length=50)
        for sess in running:
            sid = str(sess["_id"])
            event_bus.mark_cancelled(sid)
            await event_bus.publish(
                sid,
                "error",
                {"message": "Demo workspace reset by visitor", "terminal": True},
            )

        for coll in ("pull_requests", "fixes", "agent_sessions", "issues", "scans", "repositories"):
            await db[coll].delete_many({"user_id": uid})

        # Note: intentionally do NOT reset `llm_calls` or `demo_ip_usage` so repeated demo resets
        # cannot bypass the server-side shared API credential budget.
        expires_at = demo_expiry_for_user(user)
        repo = await self._get_or_init_demo_repo(user, db, expires_at)
        session_doc = await db.demo_sessions.find_one({"user_id": uid})
        if session_doc:
            await db.demo_sessions.update_one(
                {"user_id": uid},
                {
                    "$set": {
                        "demo_repository_id": repo["id"],
                        "usage.agent_sessions_started": 0,
                        "usage.fixes_generated": 0,
                        "usage.pull_requests_previewed": 0,
                    }
                },
            )
            session_doc = await db.demo_sessions.find_one({"user_id": uid})
        else:
            return await self.initialize_demo_session(user, db, client_ip=client_ip)

        await log_audit_event(
            user_id=uid,
            action="demo.workspace_reset",
            resource_type="demo_session",
            resource_id=str(session_doc["_id"]),
            ip_address=client_ip,
        )
        return await self.build_session_payload(user, session_doc, repo, db, client_ip=client_ip)

    async def check_and_consume_agent_session_quota(
        self,
        user: dict[str, Any],
        db: AsyncIOMotorDatabase,
    ) -> None:
        if user.get("user_type") != "demo":
            return
        settings = get_settings()
        uid = user["id"]
        session_doc = await db.demo_sessions.find_one({"user_id": uid})
        if not session_doc:
            await self.initialize_demo_session(user, db)
            session_doc = await db.demo_sessions.find_one({"user_id": uid})
        usage = (session_doc or {}).get("usage") or {}
        started = int(usage.get("agent_sessions_started", 0))
        if started >= settings.demo_max_agent_sessions:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Demo agent session limit reached ({settings.demo_max_agent_sessions} sessions). "
                    "Reset your demo workspace or create a permanent account to continue."
                ),
            )
        await db.demo_sessions.update_one(
            {"user_id": uid},
            {"$inc": {"usage.agent_sessions_started": 1}},
        )

    async def check_live_ai_allowed(
        self,
        user_id: str,
        db: AsyncIOMotorDatabase | None,
    ) -> tuple[bool, str]:
        if db is None or not user_id or not ObjectId.is_valid(user_id):
            return True, ""
        user_doc = await db.users.find_one({"_id": ObjectId(user_id)})
        if not user_doc or user_doc.get("user_type") != "demo":
            return True, ""

        settings = get_settings()
        if not settings.demo_allow_live_ai:
            return False, "Live AI is disabled for demo sessions by server configuration; showing recorded demo walkthrough."

        session_doc = await db.demo_sessions.find_one({"user_id": user_id})
        sess_calls = int(((session_doc or {}).get("usage") or {}).get("llm_calls", 0))
        ip_calls = 0
        ip_h = (session_doc or {}).get("ip_hash")
        if ip_h:
            ip_doc = await db.demo_ip_usage.find_one({"ip_hash": ip_h})
            if ip_doc:
                ip_calls = int(ip_doc.get("llm_calls", 0))

        max_calls = settings.demo_max_llm_calls
        if max(sess_calls, ip_calls) >= max_calls:
            return (
                False,
                f"Demo live AI budget ({max_calls} calls) reached; using recorded demo results instead of live inference.",
            )
        return True, ""

    async def record_demo_llm_call(self, user_id: str, db: AsyncIOMotorDatabase | None) -> None:
        if db is None or not user_id or not ObjectId.is_valid(user_id):
            return
        user_doc = await db.users.find_one({"_id": ObjectId(user_id)})
        if not user_doc or user_doc.get("user_type") != "demo":
            return
        session_doc = await db.demo_sessions.find_one({"user_id": user_id})
        await db.demo_sessions.update_one(
            {"user_id": user_id},
            {"$inc": {"usage.llm_calls": 1}},
        )
        ip_h = (session_doc or {}).get("ip_hash")
        if ip_h:
            now = utcnow()
            await db.demo_ip_usage.update_one(
                {"ip_hash": ip_h},
                {
                    "$inc": {"llm_calls": 1},
                    "$setOnInsert": {
                        "sessions_created": 1,
                        "created_at": now,
                        "expires_at": now + timedelta(hours=1),
                    },
                },
                upsert=True,
            )

    def get_recorded_findings_for_files(self, target_files: list[str] | set[str]) -> list[dict[str, Any]]:
        if not target_files:
            return [dict(item) for item in RECORDED_DEMO_FINDINGS]
        return [dict(item) for item in RECORDED_DEMO_FINDINGS if item["file_path"] in target_files]

    def get_recorded_fix_for_issue(
        self, file_path: str, issue: dict[str, Any], original_code: str
    ) -> tuple[str, str]:
        if file_path == "python_service/pricing.py":
            return (
                _FIXED_PRICING_PY,
                "Recorded Demo Walkthrough (live AI unavailable or budget reached): "
                "Added input validation to calculate_discounted_price and corrected the return formula "
                "to subtract the discount, fixed the +1 pagination boundary offset in paginate_items, "
                "and guarded missing/malformed total values in parse_order_total.",
            )
        if file_path == "ts_service/userLoader.ts":
            return (
                _FIXED_USER_LOADER_TS,
                "Recorded Demo Walkthrough (live AI unavailable or budget reached): "
                "Added missing await on fetchUserProfile(userId) and safe null checking for profile.name.",
            )
        return (
            original_code,
            "Recorded Demo Walkthrough: No precomputed patch template available for this file.",
        )

    async def get_demo_repository_snapshot(
        self,
        user: dict[str, Any],
        db: AsyncIOMotorDatabase,
    ) -> dict[str, Any]:
        session_info = await self.initialize_demo_session(user, db)
        reader = DemoRepositoryReader()
        tree = reader.get_tree()
        return {
            "repository": session_info["demo_repository"],
            "tree": tree,
        }

    async def get_or_create_example_fix(
        self,
        user: dict[str, Any],
        db: AsyncIOMotorDatabase,
        *,
        client_ip: str = "",
    ) -> dict[str, Any]:
        """Return an existing fix or build a deterministic recorded demo walkthrough fix."""
        uid = user["id"]
        session_info = await self.initialize_demo_session(user, db, client_ip=client_ip)
        repo = session_info["demo_repository"]

        existing_fix = await db.fixes.find_one({"user_id": uid, "repository_id": repo["id"]}, sort=[("created_at", -1)])
        if existing_fix:
            return {
                "fix_id": str(existing_fix["_id"]),
                "issue_id": existing_fix["issue_id"],
                "session_id": existing_fix["session_id"],
                "repository_id": repo["id"],
                "source_mode": existing_fix.get("source_mode", "recorded_demo_fallback"),
            }

        reader = DemoRepositoryReader()
        file_data = reader.get_file_content("python_service/pricing.py")
        original_code = file_data["content"]
        modified_code, explanation = self.get_recorded_fix_for_issue(
            "python_service/pricing.py", RECORDED_DEMO_FINDINGS[0], original_code
        )
        diff_info = build_unified_diff("python_service/pricing.py", original_code, modified_code)
        diff_ok, diff_msg = verify_unified_diff_parses(diff_info["unified_diff"])
        static_after = run_static_checks("python_service/pricing.py", modified_code, "python")
        syntax_valid = bool(static_after.get("structure", {}).get("syntax_valid", True))
        findings = static_after.get("findings", [])

        checks = [
            {
                "name": "patch_apply",
                "status": "passed" if diff_ok else "failed",
                "details": diff_msg,
            },
            {
                "name": "syntax_ast",
                "status": "passed" if syntax_valid else "failed",
                "details": "Python AST syntax verification passed." if syntax_valid else "Syntax check failed.",
            },
            {
                "name": "static_analysis",
                "status": "passed" if not findings else "failed",
                "details": "Ruff and Bandit reported 0 findings on modified code."
                if not findings
                else f"Detected {len(findings)} remaining static issue(s).",
            },
        ]
        val_passed = all(c["status"] == "passed" for c in checks)

        now = utcnow()
        exp = demo_expiry_for_user(user)
        base_sha = await fetch_repo_head_sha(repo, uid, db)
        scan_doc: dict[str, Any] = {
            "repository_id": repo["id"],
            "user_id": uid,
            "status": "completed",
            "files_analyzed": 2,
            "issues_found": 1,
            "session_id": "",
            "error_message": None,
            "is_demo": True,
            "started_at": now,
            "completed_at": now,
        }
        if exp is not None:
            scan_doc["expires_at"] = exp
        scan_ins = await db.scans.insert_one(scan_doc)

        sample = RECORDED_DEMO_FINDINGS[0]
        issue_doc: dict[str, Any] = {
            "repository_id": repo["id"],
            "scan_id": str(scan_ins.inserted_id),
            "user_id": uid,
            "title": sample["title"],
            "description": sample["description"],
            "severity": sample["severity"],
            "category": sample["category"],
            "source_type": "ai_hypothesis",
            "file_path": sample["file_path"],
            "line_start": sample["line_start"],
            "line_end": sample["line_end"],
            "root_cause": sample["root_cause"],
            "evidence": sample["evidence"],
            "confidence": sample["confidence"],
            "recommended_solution": sample["recommended_solution"],
            "estimated_impact": sample["estimated_impact"],
            "language": sample["language"],
            "repository_name": repo["full_name"],
            "status": "fixing",
            "is_demo": True,
            "created_at": now,
        }
        if exp is not None:
            issue_doc["expires_at"] = exp
        issue_ins = await db.issues.insert_one(issue_doc)

        session_doc: dict[str, Any] = {
            "user_id": uid,
            "repository_id": repo["id"],
            "repository_name": repo["full_name"],
            "request": f"Guided Demo Walkthrough: {sample['title']}",
            "status": "awaiting_approval",
            "current_agent": "reviewer",
            "execution_plan": [
                {"step": "Inspect demo repository tree", "rationale": "Locate pricing.py"},
                {"step": "Load recorded demo walkthrough fix", "rationale": "Zero-quota preview"},
                {"step": "Validate patch with real AST/Ruff/Bandit checks", "rationale": "Honest local verification"},
            ],
            "execution_steps": [
                {
                    "agent": "fixer",
                    "title": "Loaded recorded walkthrough patch",
                    "status": "completed",
                    "summary": "Used recorded demo walkthrough patch for python_service/pricing.py (not live AI output).",
                    "timestamp": now.isoformat(),
                },
                {
                    "agent": "validator",
                    "title": "Real AST & static validation completed",
                    "status": "completed",
                    "summary": "Verified unified diff, Python AST syntax, Ruff, and Bandit on modified code.",
                    "timestamp": now.isoformat(),
                },
            ],
            "tool_call_history": [],
            "selected_files": ["python_service/pricing.py"],
            "validation_results": {
                "passed": val_passed,
                "checks": checks,
                "retry_count": 0,
                "summary": "Real AST, diff, and static checks completed on recorded walkthrough patch.",
            },
            "review_results": {
                "approved": val_passed,
                "risk_level": "low",
                "addresses_issue": True,
                "unnecessary_changes": False,
                "summary": "Recorded Demo Walkthrough: Minimal diff resolves pricing, boundary, and payload validation bugs.",
                "recommendations": [],
            },
            "errors": [],
            "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "fix_id": None,
            "pull_request_url": None,
            "source_mode": "recorded_demo_fallback",
            "is_demo": True,
            "started_at": now,
            "completed_at": now,
        }
        if exp is not None:
            session_doc["expires_at"] = exp
        sess_ins = await db.agent_sessions.insert_one(session_doc)

        fix_doc: dict[str, Any] = {
            "user_id": uid,
            "repository_id": repo["id"],
            "issue_id": str(issue_ins.inserted_id),
            "session_id": str(sess_ins.inserted_id),
            "base_commit_sha": base_sha,
            "file_path": "python_service/pricing.py",
            "file_sha": file_data.get("sha", ""),
            "original_code": original_code,
            "modified_code": modified_code,
            "unified_diff": diff_info["unified_diff"],
            "changed_files": [
                {
                    "path": "python_service/pricing.py",
                    "additions": diff_info["additions"],
                    "deletions": diff_info["deletions"],
                }
            ],
            "fix_explanation": explanation,
            "validation_results": session_doc["validation_results"],
            "review_results": session_doc["review_results"],
            "approval_status": "pending",
            "approved_at": None,
            "pull_request_url": None,
            "pull_request_number": None,
            "branch_name": None,
            "source_mode": "recorded_demo_fallback",
            "is_demo": True,
            "created_at": now,
        }
        if exp is not None:
            fix_doc["expires_at"] = exp
        fix_ins = await db.fixes.insert_one(fix_doc)

        await db.agent_sessions.update_one(
            {"_id": sess_ins.inserted_id},
            {"$set": {"fix_id": str(fix_ins.inserted_id)}},
        )
        await db.scans.update_one(
            {"_id": scan_ins.inserted_id},
            {"$set": {"session_id": str(sess_ins.inserted_id)}},
        )
        await db.repositories.update_one(
            {"_id": ObjectId(repo["id"])},
            {"$set": {"last_scan_at": now}},
        )

        return {
            "fix_id": str(fix_ins.inserted_id),
            "issue_id": str(issue_ins.inserted_id),
            "session_id": str(sess_ins.inserted_id),
            "repository_id": repo["id"],
            "source_mode": "recorded_demo_fallback",
        }

    async def create_simulated_demo_pr(
        self,
        *,
        user: dict[str, Any],
        fix_id: str,
        title: str | None,
        body: str | None,
        db: AsyncIOMotorDatabase,
        client_ip: str = "",
    ) -> dict[str, Any]:
        uid = user["id"]
        if not ObjectId.is_valid(fix_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fix not found")
        fix_doc = await db.fixes.find_one({"_id": ObjectId(fix_id), "user_id": uid})
        if not fix_doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fix not found")
        if fix_doc.get("approval_status") != "approved":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Explicit human approval is required before previewing a Demo Pull Request.",
            )

        repo_doc = await db.repositories.find_one(
            {"_id": ObjectId(fix_doc["repository_id"]), "user_id": uid}
        )
        if not repo_doc or not repo_doc.get("is_demo"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Simulated PRs are only available for the isolated Demo Repository.",
            )

        existing_pr = await db.pull_requests.find_one({"fix_id": fix_id, "user_id": uid})
        if existing_pr:
            return serialize_doc(existing_pr)  # type: ignore[return-value]

        issue_doc = await db.issues.find_one({"_id": ObjectId(fix_doc["issue_id"])})
        issue_title = issue_doc.get("title", "Automated bug fix") if issue_doc else "Automated bug fix"
        branch_name = f"devfix/demo-fix-{fix_id[-6:]}"
        commit_message = f"fix(demo): {issue_title[:72]}\n\nValidated patch generated in DevFix AI Demo Workspace."
        pr_title = (title or "").strip() or f"[Demo PR] {issue_title[:90]}"
        pr_body = (body or "").strip() or (
            f"## DevFix AI Demo Pull Request Preview\n\n"
            f"**Simulated Notice:** No branches, commits, or PRs were created on GitHub.\n"
            f"**Issue:** {issue_title}\n"
            f"**Target File:** `{fix_doc['file_path']}`\n\n"
            f"### Fix Summary\n{fix_doc.get('fix_explanation', '')}\n\n"
            f"### Validation & Review\n"
            f"- Validation: {fix_doc.get('validation_results', {}).get('summary', '')}\n"
            f"- Review Risk: {fix_doc.get('review_results', {}).get('risk_level', 'low').upper()}\n"
            f"- Human Approval: Confirmed"
        )

        existing_count = await db.pull_requests.count_documents({"user_id": uid})
        pr_number = 100 + existing_count + 1
        now = utcnow()
        expires_at = demo_expiry_for_user(user)
        pr_doc: dict[str, Any] = {
            "user_id": uid,
            "repository_id": fix_doc["repository_id"],
            "fix_id": fix_id,
            "branch_name": branch_name,
            "pr_number": pr_number,
            "pr_url": "",
            "title": pr_title,
            "body": pr_body,
            "commit_message": commit_message,
            "changed_files": fix_doc.get("changed_files") or [{"path": fix_doc["file_path"], "additions": 0, "deletions": 0}],
            "validation_summary": fix_doc.get("validation_results", {}).get("summary", ""),
            "is_demo": True,
            "status": "simulated_demo",
            "created_at": now,
        }
        if expires_at is not None:
            pr_doc["expires_at"] = expires_at

        ins = await db.pull_requests.insert_one(pr_doc)
        pr_doc["_id"] = ins.inserted_id

        await db.fixes.update_one(
            {"_id": ObjectId(fix_id)},
            {
                "$set": {
                    "pull_request_number": pr_number,
                    "branch_name": branch_name,
                    "is_demo": True,
                }
            },
        )
        await db.issues.update_one(
            {"_id": ObjectId(fix_doc["issue_id"])},
            {"$set": {"status": "resolved"}},
        )
        await db.agent_sessions.update_one(
            {"_id": ObjectId(fix_doc["session_id"])},
            {"$set": {"status": "completed", "completed_at": now}},
        )
        await db.demo_sessions.update_one(
            {"user_id": uid},
            {"$inc": {"usage.pull_requests_previewed": 1}},
        )
        await log_audit_event(
            user_id=uid,
            action="demo.pull_request_previewed",
            resource_type="pull_request",
            resource_id=str(ins.inserted_id),
            metadata={"branch": branch_name, "pr_number": pr_number},
            ip_address=client_ip,
        )
        return serialize_doc(pr_doc)  # type: ignore[return-value]


demo_service = DemoService()

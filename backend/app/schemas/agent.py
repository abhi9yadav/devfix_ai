from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

SeverityType = Literal["critical", "high", "medium", "low"]
IssueStatusType = Literal["open", "fixing", "resolved", "dismissed"]
ApprovalStatusType = Literal["pending", "approved", "rejected", "revision_requested", "stale"]


class ScanCreate(BaseModel):
    request: str = Field(
        default="Scan repository for bugs, security vulnerabilities, and reliability issues.",
        max_length=2000,
    )
    target_files: list[str] = Field(default_factory=list)


class ScanOut(BaseModel):
    id: str
    repository_id: str
    user_id: str
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    files_analyzed: int = 0
    issues_found: int = 0
    session_id: str = ""
    error_message: str | None = None
    started_at: datetime | str
    completed_at: datetime | str | None = None


class IssueOut(BaseModel):
    id: str
    repository_id: str
    scan_id: str
    user_id: str
    title: str
    description: str
    severity: SeverityType
    category: str
    source_type: Literal["static_analysis", "ai_hypothesis"]
    file_path: str
    line_start: int
    line_end: int
    root_cause: str
    evidence: str
    confidence: float = Field(ge=0.0, le=1.0)
    recommended_solution: str
    estimated_impact: str
    status: IssueStatusType = "open"
    language: str = ""
    repository_name: str = ""
    created_at: datetime | str


class IssueUpdate(BaseModel):
    status: IssueStatusType


class AgentSessionCreate(BaseModel):
    repository_id: str
    request: str = Field(min_length=3, max_length=2000)
    issue_id: str | None = None


class ExecutionStep(BaseModel):
    agent: str
    title: str
    status: Literal["pending", "running", "completed", "failed"]
    summary: str
    timestamp: str


class ToolCallLog(BaseModel):
    tool_name: str
    status: Literal["started", "completed", "failed"]
    duration_ms: int = 0
    summary: str
    timestamp: str


class ValidationCheck(BaseModel):
    name: str
    status: Literal["passed", "failed", "skipped"]
    details: str


class ValidationResults(BaseModel):
    passed: bool
    checks: list[ValidationCheck] = Field(default_factory=list)
    retry_count: int = 0
    summary: str = ""


class ReviewResults(BaseModel):
    approved: bool
    risk_level: Literal["low", "medium", "high"] = "low"
    addresses_issue: bool = True
    unnecessary_changes: bool = False
    summary: str = ""
    recommendations: list[str] = Field(default_factory=list)


class AgentSessionOut(BaseModel):
    id: str
    user_id: str
    repository_id: str
    repository_name: str = ""
    request: str
    status: Literal[
        "running",
        "paused",
        "awaiting_issue_selection",
        "awaiting_approval",
        "completed",
        "failed",
        "cancelled",
    ]
    current_agent: str = "planner"
    execution_plan: list[dict[str, Any]] = Field(default_factory=list)
    execution_steps: list[ExecutionStep] = Field(default_factory=list)
    tool_call_history: list[ToolCallLog] = Field(default_factory=list)
    selected_files: list[str] = Field(default_factory=list)
    validation_results: ValidationResults | None = None
    review_results: ReviewResults | None = None
    errors: list[str] = Field(default_factory=list)
    token_usage: dict[str, int] = Field(
        default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    )
    fix_id: str | None = None
    pull_request_url: str | None = None
    source_mode: str | None = None
    is_demo: bool = False
    started_at: datetime | str
    completed_at: datetime | str | None = None


class FixCreateRequest(BaseModel):
    instructions: str | None = Field(default=None, max_length=1500)


class FixReviseRequest(BaseModel):
    feedback: str = Field(min_length=3, max_length=2000)


class FixOut(BaseModel):
    id: str
    user_id: str
    repository_id: str
    issue_id: str
    session_id: str
    base_commit_sha: str
    file_path: str
    original_code: str
    modified_code: str
    unified_diff: str
    changed_files: list[dict[str, Any]] = Field(default_factory=list)
    fix_explanation: str
    validation_results: ValidationResults
    review_results: ReviewResults
    approval_status: ApprovalStatusType = "pending"
    approved_at: datetime | str | None = None
    pull_request_url: str | None = None
    pull_request_number: int | None = None
    branch_name: str | None = None
    source_mode: str | None = None
    is_demo: bool = False
    created_at: datetime | str


class PullRequestOut(BaseModel):
    id: str
    user_id: str
    repository_id: str
    fix_id: str
    branch_name: str
    pr_number: int
    pr_url: str = ""
    title: str
    body: str = ""
    commit_message: str = ""
    changed_files: list[dict[str, Any]] = Field(default_factory=list)
    validation_summary: str = ""
    is_demo: bool = False
    status: str = "open"
    created_at: datetime | str


class DashboardStatsOut(BaseModel):
    connected_repositories: int
    total_scans: int
    detected_issues: int
    validated_fixes: int
    created_pull_requests: int
    severity_distribution: list[dict[str, Any]]
    recent_sessions: list[AgentSessionOut]
    recent_activity: list[dict[str, Any]]

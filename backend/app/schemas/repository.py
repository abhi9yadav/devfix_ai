from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class GitHubConnectionStatus(BaseModel):
    connected: bool
    status: Literal["connected", "disconnected", "revoked", "suspended"] = "disconnected"
    auth_type: Literal["github_app", "oauth", "none"] = "none"
    github_username: str = ""
    account_type: str = ""
    installation_id: int | None = None
    repository_selection: str = ""
    permissions: dict[str, str] = Field(default_factory=dict)
    scopes: list[str] = Field(default_factory=list)
    app_configured: bool = False
    oauth_configured: bool = False
    manage_url: str = ""
    error_message: str = ""
    config_error: str = ""
    connected_at: datetime | str | None = None


class GitHubRepoSummary(BaseModel):
    github_repository_id: int
    name: str
    owner: str
    full_name: str
    repository_url: str
    default_branch: str
    language: str | None = None
    private: bool = False
    description: str | None = None
    permissions: dict[str, bool] = Field(default_factory=dict)
    installation_id: int | None = None


class RepositoryCreate(BaseModel):
    repository_url: str | None = None
    is_demo: bool = False


class RepositoryOut(BaseModel):
    id: str
    user_id: str
    github_repository_id: int | None = None
    name: str
    owner: str
    full_name: str
    repository_url: str
    default_branch: str
    language: str = "Unknown"
    is_demo: bool = False
    last_scan_at: datetime | str | None = None
    last_scan_status: str | None = None
    open_issues_count: int = 0
    created_at: datetime | str


class RepoTreeNode(BaseModel):
    path: str
    name: str
    type: Literal["blob", "tree"]
    size: int | None = None


class RepoFileContent(BaseModel):
    path: str
    content: str
    size: int
    sha: str = ""
    language: str = "plaintext"
    redacted_secrets: int = 0

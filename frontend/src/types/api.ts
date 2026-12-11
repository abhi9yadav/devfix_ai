export type Severity = "critical" | "high" | "medium" | "low";
export type IssueStatus = "open" | "fixing" | "resolved" | "dismissed";
export type ApprovalStatus = "pending" | "approved" | "rejected" | "revision_requested" | "stale";

export interface UserPreferences {
  llm_provider: "groq" | "openrouter";
  llm_model: string;
  theme: "dark" | "light";
  auto_validate: boolean;
}

export interface User {
  id: string;
  firebase_uid: string;
  name: string;
  email: string;
  avatar: string;
  user_type?: "regular" | "demo";
  is_admin?: boolean;
  demo_expires_at?: string | null;
  preferences: UserPreferences;
  created_at: string;
  updated_at: string;
}

export interface GitHubConnectionStatus {
  connected: boolean;
  status: "connected" | "disconnected" | "revoked" | "suspended";
  auth_type: "github_app" | "oauth" | "none";
  github_username?: string;
  account_type?: string;
  installation_id?: number | null;
  repository_selection?: string;
  permissions?: Record<string, string>;
  scopes?: string[];
  app_configured: boolean;
  oauth_configured: boolean;
  manage_url?: string;
  error_message?: string;
  config_error?: string;
  connected_at?: string;
}

export interface GitHubRepoSummary {
  github_repository_id: number;
  name: string;
  owner: string;
  full_name: string;
  repository_url: string;
  default_branch: string;
  language: string | null;
  private: boolean;
  description: string | null;
  permissions?: Record<string, boolean>;
  installation_id?: number | null;
}

export interface Repository {
  id: string;
  user_id: string;
  github_repository_id: number | null;
  name: string;
  owner: string;
  full_name: string;
  repository_url: string;
  default_branch: string;
  language: string;
  is_demo: boolean;
  last_scan_at: string | null;
  last_scan_status: string | null;
  open_issues_count: number;
  created_at: string;
}

export interface RepoTreeNode {
  path: string;
  name: string;
  type: "blob" | "tree";
  size?: number;
}

export interface RepoFileContent {
  path: string;
  content: string;
  size: number;
  sha: string;
  language: string;
  redacted_secrets: number;
}

export interface Scan {
  id: string;
  repository_id: string;
  user_id: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  files_analyzed: number;
  issues_found: number;
  session_id?: string;
  error_message?: string | null;
  started_at: string;
  completed_at?: string | null;
}

export interface Issue {
  id: string;
  repository_id: string;
  scan_id: string;
  user_id: string;
  title: string;
  description: string;
  severity: Severity;
  category: string;
  source_type: "static_analysis" | "ai_hypothesis";
  file_path: string;
  line_start: number;
  line_end: number;
  root_cause: string;
  evidence: string;
  confidence: number;
  recommended_solution: string;
  estimated_impact: string;
  status: IssueStatus;
  language?: string;
  repository_name?: string;
  created_at: string;
}

export interface ExecutionStep {
  agent: string;
  title: string;
  status: "pending" | "running" | "completed" | "failed";
  summary: string;
  timestamp: string;
}

export interface ToolCallLog {
  tool_name: string;
  status: "started" | "completed" | "failed";
  duration_ms: number;
  summary: string;
  timestamp: string;
}

export interface AgentSession {
  id: string;
  user_id: string;
  repository_id: string;
  repository_name?: string;
  request: string;
  status:
    | "running"
    | "paused"
    | "awaiting_issue_selection"
    | "awaiting_approval"
    | "completed"
    | "failed"
    | "cancelled";
  current_agent: string;
  execution_plan: Array<{ step: string; rationale: string; files?: string[] }>;
  execution_steps: ExecutionStep[];
  tool_call_history: ToolCallLog[];
  selected_files: string[];
  validation_results?: ValidationResults | null;
  review_results?: ReviewResults | null;
  errors: string[];
  token_usage: { prompt_tokens: number; completion_tokens: number; total_tokens: number };
  fix_id?: string | null;
  pull_request_url?: string | null;
  source_mode?: string | null;
  is_demo?: boolean;
  started_at: string;
  completed_at?: string | null;
}

export interface ValidationCheck {
  name: string;
  status: "passed" | "failed" | "skipped";
  details: string;
}

export interface ValidationResults {
  passed: boolean;
  checks: ValidationCheck[];
  retry_count: number;
  summary: string;
}

export interface ReviewResults {
  approved: boolean;
  risk_level: "low" | "medium" | "high";
  addresses_issue: boolean;
  unnecessary_changes: boolean;
  summary: string;
  recommendations: string[];
}

export interface Fix {
  id: string;
  user_id: string;
  repository_id: string;
  issue_id: string;
  session_id: string;
  base_commit_sha: string;
  file_path: string;
  original_code: string;
  modified_code: string;
  unified_diff: string;
  changed_files: Array<{ path: string; additions: number; deletions: number }>;
  fix_explanation: string;
  validation_results: ValidationResults;
  review_results: ReviewResults;
  approval_status: ApprovalStatus;
  approved_at?: string | null;
  pull_request_url?: string | null;
  pull_request_number?: number | null;
  branch_name?: string | null;
  source_mode?: string | null;
  is_demo?: boolean;
  created_at: string;
}

export interface PullRequestRecord {
  id: string;
  repository_id: string;
  fix_id: string;
  branch_name: string;
  pr_number: number;
  pr_url: string;
  title: string;
  body?: string;
  commit_message?: string;
  changed_files?: Array<{ path: string; additions: number; deletions: number }>;
  validation_summary?: string;
  is_demo?: boolean;
  status: string;
  created_at: string;
}

export interface DemoSessionStatus {
  demo_session_id: string;
  user_id: string;
  user_type: "regular" | "demo";
  created_at: string;
  expires_at: string;
  demo_repository: Repository;
  latest_session_id?: string | null;
  latest_fix_id?: string | null;
  pull_requests_count: number;
  usage: {
    agent_sessions_started: number;
    llm_calls: number;
    effective_network_llm_calls: number;
    fixes_generated: number;
    pull_requests_previewed: number;
  };
  limits: {
    max_agent_sessions: number;
    max_llm_calls: number;
    allow_live_ai: boolean;
    allow_real_github_writes: boolean;
    remaining_agent_sessions: number;
    remaining_llm_calls: number;
  };
  recorded_walkthrough_available: boolean;
}

export interface DashboardStats {
  connected_repositories: number;
  total_scans: number;
  detected_issues: number;
  validated_fixes: number;
  created_pull_requests: number;
  severity_distribution: Array<{ severity: string; count: number }>;
  recent_sessions: AgentSession[];
  recent_activity: Array<{
    id: string;
    action: string;
    resource_type: string;
    created_at: string;
    metadata: Record<string, unknown>;
  }>;
}

export interface ApiEnvelope<T> {
  success: boolean;
  data: T;
  message?: string | null;
}

export type BuiltinProviderName = "groq" | "openrouter";
export type ProviderName = string;
export type ProviderType =
  | "openai"
  | "groq"
  | "openrouter"
  | "gemini"
  | "deepseek"
  | "together"
  | "mistral"
  | "huggingface"
  | "anthropic"
  | "custom_openai";
export type APIProtocol = "openai_compatible" | "anthropic_native" | "gemini_native";
export type CredentialSource = "built_in" | "personal" | "hybrid";
export type RoutingPolicy = "built_in_auto" | "personal_only" | "hybrid_auto";
export type RoutingMode = "auto" | "manual_fallback" | "strict_manual";
export type FallbackStrategy = "same_provider_first" | "cross_provider_first";

export interface ProviderPreset {
  provider_type: ProviderType;
  display_name: string;
  default_protocol: APIProtocol;
  supported_protocols: APIProtocol[];
  official_base_url: string;
  approved_hosts: string[];
  supports_model_listing: boolean;
  default_models_hint: string[];
  is_free_default: boolean;
  pricing_note: string;
  privacy_notice: string;
}

export interface CustomProviderCapabilities {
  tool_calling: boolean;
  streaming: boolean;
  structured_output: boolean;
  context_window: number;
  max_output_tokens: number;
}

export interface CustomProviderUsageLimits {
  max_requests_per_day: number;
  max_tokens_per_day: number;
  request_timeout: number;
}

export interface LLMModelMetadata {
  model_id: string;
  display_name: string;
  provider: ProviderName;
  provider_config_id?: string;
  provider_display_name?: string;
  provider_type?: string;
  credential_source?: CredentialSource;
  api_protocol?: string;
  coding_suitable?: boolean;
  context_window: number;
  max_output_tokens: number;
  supports_tool_calling: boolean;
  supports_structured_output: boolean;
  supports_streaming: boolean;
  is_free: boolean;
  availability: string;
  cooldown_until?: string | null;
}

export interface CustomProviderConfig {
  id: string;
  user_id: string;
  display_name: string;
  provider_type: ProviderType;
  api_protocol: APIProtocol;
  base_url: string;
  masked_api_key: string;
  encryption_key_version: string;
  default_model_id: string;
  models: LLMModelMetadata[];
  capabilities: CustomProviderCapabilities;
  is_free: boolean;
  enabled: boolean;
  allow_fallback: boolean;
  allow_paid_fallback: boolean;
  fallback_priority: number;
  usage_limits: CustomProviderUsageLimits;
  connection_status: "untested" | "connected" | "failed" | "disabled";
  last_error: string;
  last_tested_at?: string | null;
  last_successful_request?: string | null;
  external_consent_accepted: boolean;
  created_at: string;
  updated_at: string;
}

export interface AgentModelOverride {
  provider: ProviderName;
  model_id: string;
  provider_config_id?: string;
  credential_source?: "built_in" | "personal";
}

export interface LLMPreferences {
  user_id: string;
  routing_mode: RoutingMode;
  routing_policy: RoutingPolicy;
  credential_source: CredentialSource;
  selected_provider_config_id: string;
  selected_model_id: string;
  fallback_provider_ids: string[];
  preferred_provider: ProviderName;
  preferred_model: string;
  auto_fallback: boolean;
  fallback_strategy: FallbackStrategy;
  free_only: boolean;
  allow_paid_models: boolean;
  provider_priority: ProviderName[];
  allowed_providers: ProviderName[];
  external_ai_disclosure_accepted: boolean;
  agent_model_overrides?: Record<string, AgentModelOverride>;
  updated_at: string;
}

export interface CustomProviderUsageSummary {
  requests: number;
  successful: number;
  failed: number;
  rate_limited: number;
  input_tokens: number;
  output_tokens: number;
  avg_latency_ms: number;
  estimated_cost_usd: number | null;
}

export interface ProviderHealthSnapshot {
  provider: ProviderName;
  configured: boolean;
  circuit_state: "CLOSED" | "OPEN" | "HALF_OPEN";
  requests_attempted: number;
  successful_requests: number;
  failed_requests: number;
  rate_limit_failures: number;
  input_tokens: number;
  output_tokens: number;
  avg_latency_ms: number;
  last_error?: string | null;
  last_successful_request?: string | null;
  remaining_quota?: Record<string, unknown> | null;
  cooldown_until?: string | null;
  daily_request_count: number;
}

export interface LLMHealthPayload {
  providers: ProviderHealthSnapshot[];
  models: Array<{
    provider: ProviderName;
    model_id: string;
    circuit_state: string;
    requests_attempted: number;
    failed_requests: number;
    avg_latency_ms: number;
    cooldown_until?: string | null;
    last_error?: string | null;
  }>;
  cache_status: Record<string, string | null>;
}

export interface LLMUsageLog {
  user_id: string;
  session_id: string;
  agent_name: string;
  provider: ProviderName;
  provider_config_id?: string;
  credential_source?: CredentialSource;
  model: string;
  request_status: string;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd?: number | null;
  latency_ms: number;
  error_code: string;
  fallback_reason: string;
  timestamp: string;
}

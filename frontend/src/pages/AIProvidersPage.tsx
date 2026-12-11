import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  Clock,
  Cpu,
  Edit3,
  KeyRound,
  Layers,
  Loader2,
  Plus,
  Power,
  RefreshCw,
  ShieldAlert,
  Trash2,
  Zap,
} from "lucide-react";
import { apiRequest } from "@/services/apiClient";
import { llmService } from "@/services/llmService";
import type {
  AgentModelOverride,
  CustomProviderConfig,
  LLMHealthPayload,
  LLMModelMetadata,
  LLMPreferences,
  LLMUsageLog,
  ProviderName,
  RoutingPolicy,
} from "@/types/api";
import { AddEditProviderModal } from "@/components/providers/AddEditProviderModal";
import { ManageModelsDrawer } from "@/components/providers/ManageModelsDrawer";
import { useAuth } from "@/context/AuthContext";
import { useUIStore } from "@/stores/uiStore";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/select";
import { formatRelativeDate } from "@/lib/utils";

const AGENT_ROLES = ["planner", "detector", "fixer", "reviewer"] as const;

function CooldownCountdown({ until }: { until?: string | null }) {
  const [remaining, setRemaining] = useState<number>(0);

  useEffect(() => {
    if (!until) {
      setRemaining(0);
      return;
    }
    const update = () => {
      const diff = Math.max(0, Math.ceil((new Date(until).getTime() - Date.now()) / 1000));
      setRemaining(diff);
    };
    update();
    const timer = setInterval(update, 1000);
    return () => clearInterval(timer);
  }, [until]);

  if (!until || remaining <= 0) return <span>None</span>;
  return <span className="font-mono text-amber-400">{remaining}s remaining</span>;
}

export function AIProvidersPage() {
  const queryClient = useQueryClient();
  const { isDemoUser } = useAuth();
  const openModal = useUIStore((s) => s.openModal);
  const [providerFilter, setProviderFilter] = useState<string>("");
  const [testMessages, setTestMessages] = useState<Record<string, string>>({});
  const [modalOpen, setModalOpen] = useState(false);
  const [editingProvider, setEditingProvider] = useState<CustomProviderConfig | null>(null);
  const [manageModelsFor, setManageModelsFor] = useState<CustomProviderConfig | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<CustomProviderConfig | null>(null);

  const prefsQuery = useQuery({
    queryKey: ["llm-preferences"],
    queryFn: llmService.getPreferences,
  });

  const presetsQuery = useQuery({
    queryKey: ["llm-presets"],
    queryFn: llmService.getPresets,
  });

  const customProvidersQuery = useQuery({
    queryKey: ["llm-custom-providers"],
    queryFn: llmService.listCustomProviders,
    enabled: !isDemoUser,
  });

  const healthQuery = useQuery({
    queryKey: ["llm-health"],
    queryFn: () => apiRequest<LLMHealthPayload>("/llm/health"),
    refetchInterval: 5000,
  });

  const modelsQuery = useQuery({
    queryKey: ["llm-models-all", providerFilter],
    queryFn: () => llmService.getModels(providerFilter || undefined, undefined, !isDemoUser),
  });

  const usageQuery = useQuery({
    queryKey: ["llm-usage"],
    queryFn: () => llmService.getUsage(25),
    refetchInterval: 10000,
  });

  const usageSummaryQuery = useQuery({
    queryKey: ["llm-usage-summary"],
    queryFn: llmService.getUsageSummary,
    refetchInterval: 10000,
  });

  const fallbackQuery = useQuery({
    queryKey: ["llm-fallbacks"],
    queryFn: () => apiRequest<LLMUsageLog[]>("/llm/fallback-history?limit=25"),
    refetchInterval: 10000,
  });

  const updatePrefs = useMutation({
    mutationFn: (patch: Partial<LLMPreferences>) => llmService.updatePreferences(patch),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["llm-preferences"] });
      queryClient.invalidateQueries({ queryKey: ["llm-models"] });
      toast.success("AI routing preference saved");
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Failed to update settings"),
  });

  const refreshMutation = useMutation({
    mutationFn: llmService.refreshModels,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["llm-models-all"] });
      queryClient.invalidateQueries({ queryKey: ["llm-models"] });
      queryClient.invalidateQueries({ queryKey: ["llm-custom-providers"] });
      queryClient.invalidateQueries({ queryKey: ["llm-health"] });
      toast.success("Model catalogs refreshed");
    },
  });

  const testBuiltInMutation = useMutation({
    mutationFn: (provider: ProviderName) => llmService.testProvider(provider),
    onSuccess: (res, provider) => {
      setTestMessages((prev) => ({
        ...prev,
        [provider]: res.ok
          ? `Connected: ${res.model_count} chat models (${res.free_model_count} free-eligible)`
          : `Failed: ${res.error}`,
      }));
      queryClient.invalidateQueries({ queryKey: ["llm-health"] });
    },
  });

  const testCustomMutation = useMutation({
    mutationFn: (cp: CustomProviderConfig) =>
      llmService.testCustomProvider(cp.id, {
        model_id: cp.default_model_id,
        run_inference_test: true,
      }),
    onSuccess: (res, cp) => {
      queryClient.invalidateQueries({ queryKey: ["llm-custom-providers"] });
      setTestMessages((prev) => ({
        ...prev,
        [cp.id]: res.ok
          ? `Verified: ${res.model_count ?? 0} model(s)${res.inference_ok ? " • minimal inference OK" : ""}`
          : `Failed: ${res.error}`,
      }));
      if (res.ok) toast.success(`${cp.display_name} connected`);
      else toast.error(res.error || "Test failed");
    },
  });

  const toggleEnableCustomMutation = useMutation({
    mutationFn: (cp: CustomProviderConfig) =>
      llmService.updateCustomProvider(cp.id, { enabled: !cp.enabled }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["llm-custom-providers"] });
      queryClient.invalidateQueries({ queryKey: ["llm-models"] });
      queryClient.invalidateQueries({ queryKey: ["llm-models-all"] });
    },
  });

  const deleteCustomMutation = useMutation({
    mutationFn: (id: string) => llmService.deleteCustomProvider(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["llm-custom-providers"] });
      queryClient.invalidateQueries({ queryKey: ["llm-preferences"] });
      queryClient.invalidateQueries({ queryKey: ["llm-models"] });
      queryClient.invalidateQueries({ queryKey: ["llm-models-all"] });
      setConfirmDelete(null);
      toast.success("Provider configuration deleted");
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Delete failed"),
  });

  const prefs = prefsQuery.data;
  const presets = presetsQuery.data || [];
  const builtInProviders = healthQuery.data?.providers || [];
  const customProviders = customProvidersQuery.data || [];
  const models: LLMModelMetadata[] = modelsQuery.data || [];
  const usageSummary = usageSummaryQuery.data || {};

  // Sync live ManageModelsDrawer data if updated
  const activeManageDrawerProvider = manageModelsFor
    ? customProviders.find((p) => p.id === manageModelsFor.id) || manageModelsFor
    : null;

  const toggleAllowedProvider = (prov: ProviderName) => {
    if (!prefs) return;
    const current = prefs.allowed_providers || ["groq", "openrouter"];
    const next = current.includes(prov)
      ? current.filter((p) => p !== prov)
      : [...current, prov];
    if (next.length === 0) return;
    updatePrefs.mutate({ allowed_providers: next });
  };

  const setAgentOverride = (role: string, combinedKey: string) => {
    if (!prefs) return;
    const current = { ...(prefs.agent_model_overrides || {}) };
    if (!combinedKey) {
      delete current[role];
    } else {
      const [scope, modelId] = combinedKey.split("::", 2);
      const customMatch = customProviders.find((c) => c.id === scope);
      const nextOv: AgentModelOverride = customMatch
        ? {
            provider: customMatch.provider_type,
            model_id: modelId,
            provider_config_id: customMatch.id,
            credential_source: "personal",
          }
        : {
            provider: scope,
            model_id: modelId,
            provider_config_id: "",
            credential_source: "built_in",
          };
      current[role] = nextOv;
    }
    updatePrefs.mutate({ agent_model_overrides: current });
  };

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">AI Providers & Bring Your Own Key (BYOK)</h1>
          <p className="text-xs text-ink-secondary">
            Manage application-provided Groq/OpenRouter free routes, personal API keys (AES-256-GCM encrypted), routing policies, and per-agent models.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => refreshMutation.mutate()}
            disabled={refreshMutation.isPending}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshMutation.isPending ? "animate-spin" : ""}`} />
            <span>Refresh Catalogs</span>
          </Button>
          <Button
            size="sm"
            disabled={isDemoUser}
            title={isDemoUser ? "Upgrade demo account to add personal BYOK providers" : "Add personal AI provider"}
            onClick={() => {
              setEditingProvider(null);
              setModalOpen(true);
            }}
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Provider</span>
          </Button>
        </div>
      </div>

      {isDemoUser && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs">
          <span className="text-status-warning">
            <strong>Demo Mode:</strong> You can inspect built-in Groq & OpenRouter models and switch automatic/free-tier routing. Custom BYOK API endpoints and paid fallback require a permanent account.
          </span>
          <Button size="sm" variant="outline" onClick={() => openModal({ type: "upgrade_demo" })}>
            Create Permanent Account
          </Button>
        </div>
      )}

      {/* External AI Processing Disclosure */}
      <div className="flex items-start gap-2.5 rounded-md border border-indigo-500/30 bg-indigo-500/10 p-3 text-xs text-ink-primary">
        <ShieldAlert className="h-4 w-4 shrink-0 text-primary mt-0.5" />
        <div>
          <strong>Security & External AI Disclosure:</strong> Selected source snippets (after secret redaction and sensitive file exclusion) are transmitted only to providers authorized under your routing policy. Personal keys are encrypted server-side with AES-256-GCM and never returned to the browser.
        </div>
      </div>

      {/* Routing Policy & Agent Overrides */}
      <Card className="border-subtle bg-panel">
        <CardHeader className="pb-3">
          <CardTitle className="text-sm flex items-center gap-2">
            <Bot className="h-4 w-4 text-primary" />
            <span>Routing Policy & Per-Agent Model Selection</span>
          </CardTitle>
          <CardDescription>
            Choose whether DevFix uses built-in free providers, your personal provider exclusively, or hybrid automatic fallback.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-xs">
          <div className="grid gap-2 md:grid-cols-3">
            {(
              [
                {
                  id: "built_in_auto",
                  title: "Built-in Automatic",
                  desc: "Use app-managed Groq & OpenRouter free-tier models with zero billing risk.",
                },
                {
                  id: "personal_only",
                  title: "Personal Provider Only",
                  desc: "Route exclusively through your selected BYOK credential and exact model.",
                },
                {
                  id: "hybrid_auto",
                  title: "Hybrid Automatic",
                  desc: "Combine built-in free models with explicitly consented BYOK fallbacks.",
                },
              ] as Array<{ id: RoutingPolicy; title: string; desc: string }>
            ).map((pol) => {
              const active = prefs?.routing_policy === pol.id;
              const disabledDemo = isDemoUser && pol.id !== "built_in_auto";
              return (
                <button
                  key={pol.id}
                  type="button"
                  disabled={disabledDemo}
                  onClick={() =>
                    updatePrefs.mutate({
                      routing_policy: pol.id,
                      selected_provider_config_id:
                        pol.id === "built_in_auto"
                          ? ""
                          : prefs?.selected_provider_config_id || customProviders[0]?.id || "",
                      selected_model_id:
                        pol.id === "built_in_auto"
                          ? ""
                          : prefs?.selected_model_id || customProviders[0]?.default_model_id || "",
                    })
                  }
                  className={`rounded-md border p-3 text-left transition-colors ${
                    disabledDemo ? "opacity-50 cursor-not-allowed " : ""
                  }${
                    active
                      ? "border-primary bg-primary/10 text-ink-primary"
                      : "border-subtle bg-app text-ink-secondary hover:bg-hover"
                  }`}
                >
                  <p className="font-semibold text-ink-primary">{pol.title}</p>
                  <p className="mt-1 text-[11px]">{pol.desc}</p>
                </button>
              );
            })}
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 border-t border-subtle pt-3">
            {AGENT_ROLES.map((role) => {
              const ov = prefs?.agent_model_overrides?.[role];
              const currentVal = ov
                ? `${ov.provider_config_id || ov.provider}::${ov.model_id}`
                : "";
              return (
                <div key={role} className="space-y-1">
                  <label className="text-[11px] font-medium capitalize text-ink-secondary">
                    {role} Agent Override
                  </label>
                  <Select
                    value={currentVal}
                    onChange={(e) => setAgentOverride(role, e.target.value)}
                    className="h-8 text-[11px]"
                    aria-label={`${role} agent model override`}
                  >
                    <option value="">Follow global routing</option>
                    {customProviders
                      .filter((c) => c.enabled)
                      .map((c) => (
                        <optgroup key={c.id} label={`MY: ${c.display_name}`}>
                          {(c.models.length ? c.models : [{ model_id: c.default_model_id }]).map((m) => (
                            <option key={`${c.id}::${m.model_id}`} value={`${c.id}::${m.model_id}`}>
                              {m.model_id}
                            </option>
                          ))}
                        </optgroup>
                      ))}
                    <optgroup label="Built-in Models">
                      {models
                        .filter((m) => !m.provider_config_id)
                        .slice(0, 25)
                        .map((m) => (
                          <option
                            key={`${m.provider}::${m.model_id}`}
                            value={`${m.provider}::${m.model_id}`}
                          >
                            {m.provider}: {m.model_id}
                          </option>
                        ))}
                    </optgroup>
                  </Select>
                </div>
              );
            })}
          </div>
        </CardContent>
      </Card>

      {/* MY PROVIDERS (BYOK) */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wider text-ink-secondary">
              MY PROVIDERS ({customProviders.length})
            </h2>
            <p className="text-xs text-ink-muted">
              Personal credentials take effect immediately with strict per-user isolation and daily limits.
            </p>
          </div>
          <Button
            size="sm"
            variant="outline"
            disabled={isDemoUser}
            onClick={() => {
              setEditingProvider(null);
              setModalOpen(true);
            }}
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Provider</span>
          </Button>
        </div>

        {customProviders.length === 0 ? (
          <Card className="border-dashed border-subtle bg-panel">
            <CardContent className="flex flex-col items-center justify-center py-8 text-center text-xs space-y-2">
              <KeyRound className="h-7 w-7 text-ink-muted" />
              <p className="font-medium text-ink-primary">No personal AI providers configured yet</p>
              <p className="max-w-md text-ink-muted">
                Add your own OpenAI, Anthropic, Google Gemini, DeepSeek, Mistral, Together, Hugging Face, Groq, OpenRouter, or approved HTTPS OpenAI-compatible API key.
              </p>
              <Button
                size="sm"
                onClick={() => {
                  setEditingProvider(null);
                  setModalOpen(true);
                }}
              >
                <Plus className="h-3.5 w-3.5" />
                <span>Add Personal Provider</span>
              </Button>
            </CardContent>
          </Card>
        ) : (
          <div className="grid gap-4 lg:grid-cols-2">
            {customProviders.map((cp) => {
              const stats = usageSummary[cp.id];
              const isSelected = prefs?.selected_provider_config_id === cp.id;
              return (
                <Card
                  key={cp.id}
                  className={`border-subtle bg-panel ${!cp.enabled ? "opacity-70" : ""}`}
                >
                  <CardHeader className="pb-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <KeyRound className="h-4 w-4 shrink-0 text-primary" />
                        <CardTitle className="truncate text-sm">{cp.display_name}</CardTitle>
                        <Badge variant="secondary" className="uppercase text-[10px]">
                          {cp.provider_type}
                        </Badge>
                        {isSelected && <Badge variant="default">Active</Badge>}
                      </div>
                      <Badge
                        variant={
                          cp.connection_status === "connected"
                            ? "success"
                            : cp.connection_status === "failed"
                            ? "destructive"
                            : cp.connection_status === "disabled"
                            ? "outline"
                            : "warning"
                        }
                      >
                        {cp.connection_status}
                      </Badge>
                    </div>
                    <CardDescription className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                      <span>Key: {cp.masked_api_key}</span>
                      <span>•</span>
                      <span className="truncate">{cp.default_model_id}</span>
                      <span>•</span>
                      <span>{cp.models.length} model(s)</span>
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs">
                    <div className="grid grid-cols-2 gap-2 rounded-md border border-subtle bg-app p-2.5 sm:grid-cols-4">
                      <div>
                        <span className="text-[10px] text-ink-muted">Tokens Used</span>
                        <p className="font-mono font-medium">
                          {stats ? (stats.input_tokens + stats.output_tokens).toLocaleString() : "0"}
                        </p>
                      </div>
                      <div>
                        <span className="text-[10px] text-ink-muted">Requests</span>
                        <p className="font-mono font-medium">{stats ? stats.requests : 0}</p>
                      </div>
                      <div>
                        <span className="text-[10px] text-ink-muted">Est. Cost</span>
                        <p className="font-mono font-medium">
                          {stats?.estimated_cost_usd != null
                            ? `$${stats.estimated_cost_usd.toFixed(4)} (est.)`
                            : "Unavailable"}
                        </p>
                      </div>
                      <div>
                        <span className="text-[10px] text-ink-muted">Last Success</span>
                        <p className="truncate">{formatRelativeDate(cp.last_successful_request)}</p>
                      </div>
                    </div>

                    {(cp.last_error || testMessages[cp.id]) && (
                      <div
                        className={`rounded border p-2 text-[11px] ${
                          cp.last_error
                            ? "border-red-500/30 bg-red-500/10 text-status-error"
                            : "border-subtle bg-app text-ink-secondary"
                        }`}
                      >
                        {testMessages[cp.id] || cp.last_error}
                      </div>
                    )}

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <div className="flex flex-wrap gap-1.5">
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 px-2 text-[11px]"
                          onClick={() => testCustomMutation.mutate(cp)}
                          disabled={testCustomMutation.isPending}
                          title="Tests connectivity & minimal inference (may consume quota)"
                        >
                          <Zap className="h-3 w-3 text-status-success" />
                          <span>Test Connection</span>
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 px-2 text-[11px]"
                          onClick={() => setManageModelsFor(cp)}
                        >
                          <Layers className="h-3 w-3" />
                          <span>Manage Models</span>
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 px-2 text-[11px]"
                          onClick={() => {
                            setEditingProvider(cp);
                            setModalOpen(true);
                          }}
                        >
                          <Edit3 className="h-3 w-3" />
                          <span>Edit</span>
                        </Button>
                      </div>

                      <div className="flex items-center gap-1.5">
                        <Button
                          size="sm"
                          variant={cp.enabled ? "secondary" : "outline"}
                          className="h-7 px-2 text-[11px]"
                          onClick={() => toggleEnableCustomMutation.mutate(cp)}
                        >
                          <Power className="h-3 w-3" />
                          <span>{cp.enabled ? "Enabled" : "Disabled"}</span>
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          className="h-7 px-2 text-[11px] text-status-error hover:bg-red-500/10"
                          onClick={() => setConfirmDelete(cp)}
                        >
                          <Trash2 className="h-3 w-3" />
                        </Button>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        )}
      </div>

      {/* BUILT-IN PROVIDERS */}
      <div className="space-y-3">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-ink-secondary">
            BUILT-IN PROVIDERS (Application-Managed)
          </h2>
          <p className="text-xs text-ink-muted">
            Shared Groq & OpenRouter gateways with automatic cooldown tracking and free-tier enforcement.
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          {builtInProviders.map((p) => {
            const isAllowed = prefs?.allowed_providers?.includes(p.provider) ?? true;
            return (
              <Card key={p.provider} className="border-subtle bg-panel">
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Cpu className="h-4 w-4 text-primary" />
                      <CardTitle className="uppercase">{p.provider}</CardTitle>
                      <Badge variant={p.configured ? "success" : "outline"}>
                        {p.configured ? "API Key Configured" : "Not Configured"}
                      </Badge>
                    </div>
                    <Badge
                      variant={
                        p.circuit_state === "CLOSED"
                          ? "success"
                          : p.circuit_state === "HALF_OPEN"
                          ? "warning"
                          : "destructive"
                      }
                    >
                      Circuit: {p.circuit_state}
                    </Badge>
                  </div>
                  <CardDescription>
                    Requests: {p.requests_attempted} attempted • {p.successful_requests} ok •{" "}
                    {p.rate_limit_failures} rate-limited
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  <div className="grid grid-cols-2 gap-2 rounded-md border border-subtle bg-app p-3">
                    <div>
                      <span className="text-ink-muted">Avg Latency</span>
                      <p className="font-mono font-semibold">{p.avg_latency_ms} ms</p>
                    </div>
                    <div>
                      <span className="text-ink-muted">Tokens (In / Out)</span>
                      <p className="font-mono font-semibold">
                        {p.input_tokens} / {p.output_tokens}
                      </p>
                    </div>
                    <div>
                      <span className="text-ink-muted">Cooldown</span>
                      <p>
                        <CooldownCountdown until={p.cooldown_until} />
                      </p>
                    </div>
                    <div>
                      <span className="text-ink-muted">Last Success</span>
                      <p>{formatRelativeDate(p.last_successful_request)}</p>
                    </div>
                  </div>

                  {p.last_error && (
                    <div className="flex items-start gap-2 rounded border border-red-500/30 bg-red-500/10 p-2 text-[11px] text-status-error">
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                      <span className="break-all">{p.last_error}</span>
                    </div>
                  )}

                  {testMessages[p.provider] && (
                    <div className="rounded border border-subtle bg-app p-2 text-[11px]">
                      {testMessages[p.provider]}
                    </div>
                  )}

                  <div className="flex items-center justify-between pt-1">
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={isAllowed}
                        onChange={() => toggleAllowedProvider(p.provider)}
                      />
                      <span>Authorized under privacy policy</span>
                    </label>

                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => testBuiltInMutation.mutate(p.provider)}
                      disabled={testBuiltInMutation.isPending}
                    >
                      <Zap className="h-3.5 w-3.5" />
                      <span>Test Connectivity</span>
                    </Button>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      </div>

      {/* Dynamic Model Catalog */}
      <Card className="border-subtle bg-panel">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle>Combined Model Catalog ({models.length})</CardTitle>
            <CardDescription>
              Built-in free-tier and user-configured BYOK models with live capability metadata
            </CardDescription>
          </div>
          <Select
            value={providerFilter}
            onChange={(e) => setProviderFilter(e.target.value)}
            className="h-8"
            wrapperClassName="w-48"
            aria-label="Filter models by provider"
          >
            <option value="">All Providers</option>
            <option value="groq">Groq (Built-in)</option>
            <option value="openrouter">OpenRouter (Built-in)</option>
            {customProviders.map((cp) => (
              <option key={cp.id} value={cp.id}>
                My: {cp.display_name}
              </option>
            ))}
          </Select>
        </CardHeader>
        <CardContent className="max-h-80 overflow-y-auto">
          {modelsQuery.isLoading ? (
            <div className="flex justify-center py-8">
              <Loader2 className="h-5 w-5 animate-spin text-primary" />
            </div>
          ) : (
            <div className="divide-y divide-subtle text-xs">
              {models.slice(0, 80).map((m) => {
                const selected =
                  (m.provider_config_id &&
                    prefs?.selected_provider_config_id === m.provider_config_id &&
                    prefs?.selected_model_id === m.model_id) ||
                  (!m.provider_config_id &&
                    !prefs?.selected_provider_config_id &&
                    prefs?.preferred_model === m.model_id &&
                    prefs?.preferred_provider === m.provider);
                return (
                  <div
                    key={`${m.provider_config_id || m.provider}:${m.model_id}`}
                    className="flex flex-wrap items-center justify-between gap-2 py-2"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono font-medium">{m.model_id}</span>
                        <Badge variant="secondary">
                          {m.provider_display_name || m.provider}
                        </Badge>
                        <Badge variant={m.is_free ? "success" : "warning"}>
                          {m.is_free ? "Free" : "Paid"}
                        </Badge>
                      </div>
                      <p className="text-[11px] text-ink-muted">
                        Context: {m.context_window.toLocaleString()} • Max out:{" "}
                        {m.max_output_tokens.toLocaleString()} • Tools:{" "}
                        {m.supports_tool_calling ? "Yes" : "No"} • Structured JSON:{" "}
                        {m.supports_structured_output ? "Yes" : "No"}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={!m.provider_config_id && !m.is_free && (prefs?.free_only ?? true)}
                      onClick={() =>
                        m.provider_config_id
                          ? updatePrefs.mutate({
                              routing_mode:
                                prefs?.routing_mode === "strict_manual"
                                  ? "strict_manual"
                                  : "manual_fallback",
                              routing_policy: "personal_only",
                              credential_source: "personal",
                              selected_provider_config_id: m.provider_config_id,
                              selected_model_id: m.model_id,
                              preferred_provider: m.provider,
                              preferred_model: m.model_id,
                            })
                          : updatePrefs.mutate({
                              routing_mode:
                                prefs?.routing_mode === "auto"
                                  ? "manual_fallback"
                                  : prefs?.routing_mode,
                              routing_policy: "built_in_auto",
                              credential_source: "built_in",
                              selected_provider_config_id: "",
                              selected_model_id: "",
                              preferred_provider: m.provider,
                              preferred_model: m.model_id,
                            })
                      }
                    >
                      {selected ? (
                        <>
                          <CheckCircle2 className="h-3.5 w-3.5 text-status-success" />
                          <span>Selected</span>
                        </>
                      ) : (
                        <span>Select</span>
                      )}
                    </Button>
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Fallback History & Recent Usage */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="border-subtle bg-panel">
          <CardHeader>
            <CardTitle>Fallback History</CardTitle>
            <CardDescription>Recorded automatic switches across models and providers</CardDescription>
          </CardHeader>
          <CardContent className="max-h-72 overflow-y-auto space-y-2 text-xs">
            {(fallbackQuery.data || []).length === 0 ? (
              <p className="py-6 text-center text-ink-muted">No fallback events recorded yet.</p>
            ) : (
              (fallbackQuery.data || []).map((ev, idx) => (
                <div key={idx} className="rounded border border-subtle bg-app p-2.5 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-medium">
                      {ev.agent_name} → {ev.provider}/{ev.model}
                    </span>
                    <Badge variant="warning">{ev.error_code || ev.request_status}</Badge>
                  </div>
                  <p className="text-[11px] text-ink-muted">{ev.fallback_reason}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="border-subtle bg-panel">
          <CardHeader>
            <CardTitle>Recent LLM Usage Telemetry</CardTitle>
            <CardDescription>Actual provider, model, token usage, and latency per call</CardDescription>
          </CardHeader>
          <CardContent className="max-h-72 overflow-y-auto divide-y divide-subtle text-xs">
            {(usageQuery.data || []).length === 0 ? (
              <p className="py-6 text-center text-ink-muted">No LLM calls recorded yet.</p>
            ) : (
              (usageQuery.data || []).map((u, idx) => (
                <div key={idx} className="flex items-center justify-between py-2">
                  <div className="min-w-0 pr-2">
                    <div className="flex items-center gap-1.5">
                      <Activity className="h-3 w-3 text-primary" />
                      <span className="font-mono font-medium">
                        {u.agent_name} • {u.provider}/{u.model}
                      </span>
                    </div>
                    <p className="text-[11px] text-ink-muted">
                      {u.input_tokens + u.output_tokens} tokens • {u.latency_ms}ms
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <Badge variant={u.request_status === "success" ? "success" : "destructive"}>
                      {u.request_status}
                    </Badge>
                    <span className="text-[11px] text-ink-muted flex items-center gap-1">
                      <Clock className="h-3 w-3" />
                      {formatRelativeDate(u.timestamp)}
                    </span>
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      {/* Add / Edit Modal & Manage Models Drawer */}
      <AddEditProviderModal
        open={modalOpen}
        onClose={() => {
          setModalOpen(false);
          setEditingProvider(null);
        }}
        presets={presets}
        editing={editingProvider}
      />

      <ManageModelsDrawer
        provider={activeManageDrawerProvider}
        onClose={() => setManageModelsFor(null)}
      />

      {/* Delete Confirmation Modal */}
      {confirmDelete && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-[2px] p-4">
          <div className="fixed inset-0" onClick={() => setConfirmDelete(null)} />
          <div
            role="dialog"
            aria-modal="true"
            className="relative z-10 w-full max-w-md rounded-lg border border-subtle bg-panel p-5 text-ink-primary shadow-2xl space-y-4 text-xs"
          >
            <h2 className="text-base font-semibold">Delete AI Provider Configuration?</h2>
            <p className="text-ink-secondary">
              This will permanently remove <strong>{confirmDelete.display_name}</strong> and its encrypted API key (<code>{confirmDelete.masked_api_key}</code>) from DevFix AI.
            </p>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(null)}>
                Cancel
              </Button>
              <Button
                variant="destructive"
                size="sm"
                disabled={deleteCustomMutation.isPending}
                onClick={() => deleteCustomMutation.mutate(confirmDelete.id)}
              >
                Delete Credential
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

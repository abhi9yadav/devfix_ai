import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  Cpu,
  KeyRound,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  Wrench,
  Zap,
} from "lucide-react";
import { Link } from "react-router-dom";
import { useLLMPreferences } from "@/hooks/useLLMPreferences";
import { llmService } from "@/services/llmService";
import type {
  LLMHealthPayload,
  LLMModelMetadata,
  ProviderName,
  RoutingMode,
  RoutingPolicy,
} from "@/types/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";

export function ModelSelector({
  compact = false,
  actualProvider,
  actualModel,
}: {
  compact?: boolean;
  actualProvider?: string;
  actualModel?: string;
}) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const {
    preferences,
    models,
    modelsLoading,
    customProviders,
    recentUsage,
    updatePrefs,
    refreshModels,
    testProvider,
  } = useLLMPreferences();

  const healthQuery = useQuery({
    queryKey: ["llm-health"],
    queryFn: llmService.getHealth,
    enabled: open,
  });

  const providerStatusMap = useMemo(() => {
    const map: Record<string, { configured: boolean; circuit: string }> = {};
    (healthQuery.data as LLMHealthPayload | undefined)?.providers.forEach((p) => {
      map[p.provider] = { configured: p.configured, circuit: p.circuit_state };
    });
    return map;
  }, [healthQuery.data]);

  const filteredModels = useMemo(() => {
    const q = search.trim().toLowerCase();
    return models.filter((m) => {
      if (!q) return true;
      return (
        m.model_id.toLowerCase().includes(q) ||
        m.display_name.toLowerCase().includes(q) ||
        m.provider.toLowerCase().includes(q) ||
        (m.provider_display_name || "").toLowerCase().includes(q)
      );
    });
  }, [models, search]);

  const builtInFreeModels = useMemo(
    () =>
      filteredModels.filter(
        (m) => !m.provider_config_id && (m.provider === "groq" || m.provider === "openrouter")
      ),
    [filteredModels]
  );

  const customModelsGrouped = useMemo(() => {
    const groups = new Map<string, { title: string; configId: string; status: string; list: LLMModelMetadata[] }>();
    filteredModels
      .filter((m) => Boolean(m.provider_config_id))
      .forEach((m) => {
        const cid = m.provider_config_id!;
        if (!groups.has(cid)) {
          const cp = customProviders.find((p) => p.id === cid);
          groups.set(cid, {
            title: m.provider_display_name || cp?.display_name || m.provider,
            configId: cid,
            status: cp?.connection_status || "untested",
            list: [],
          });
        }
        groups.get(cid)!.list.push(m);
      });
    return Array.from(groups.values());
  }, [filteredModels, customProviders]);

  const recentlyUsed = useMemo(() => {
    const seen = new Set<string>();
    const out: Array<{ key: string; provider: string; providerConfigId: string; model: string }> = [];
    for (const u of recentUsage) {
      if (u.request_status !== "success" || !u.model) continue;
      const cid = u.provider_config_id || "";
      const k = `${cid || u.provider}:${u.model}`;
      if (seen.has(k)) continue;
      seen.add(k);
      out.push({ key: k, provider: u.provider, providerConfigId: cid, model: u.model });
      if (out.length >= 4) break;
    }
    return out;
  }, [recentUsage]);

  const label = useMemo(() => {
    if (actualProvider && actualModel) {
      return `${actualProvider} · ${actualModel.split("/").pop()}`;
    }
    if (!preferences) return "AI Gateway";
    if (preferences.routing_policy === "personal_only" && preferences.selected_provider_config_id) {
      const cp = customProviders.find((p) => p.id === preferences.selected_provider_config_id);
      const short = (preferences.selected_model_id || cp?.default_model_id || "Select").split("/").pop();
      return `${cp?.display_name || "My Key"} · ${short}`;
    }
    if (preferences.routing_policy === "hybrid_auto") {
      return `Hybrid · ${preferences.provider_priority[0] || "auto"}`;
    }
    if (preferences.routing_mode === "auto") {
      return `Auto · ${preferences.provider_priority[0] || "groq"}`;
    }
    const short = preferences.preferred_model
      ? preferences.preferred_model.split("/").pop()
      : "Select model";
    return `${preferences.preferred_provider} · ${short}`;
  }, [preferences, actualProvider, actualModel, customProviders]);

  const activeSelectionKey = useMemo(() => {
    if (!preferences) return "";
    if (preferences.selected_provider_config_id && preferences.selected_model_id) {
      return `${preferences.selected_provider_config_id}:${preferences.selected_model_id}`;
    }
    return `${preferences.preferred_provider}:${preferences.preferred_model}`;
  }, [preferences]);

  const isFallbackActive =
    Boolean(actualModel) &&
    Boolean(preferences?.selected_model_id || preferences?.preferred_model) &&
    actualModel !== (preferences?.selected_model_id || preferences?.preferred_model);

  const setPriorityMutation = useMutation({
    mutationFn: (first: ProviderName) =>
      llmService.updatePreferences({
        provider_priority: first === "groq" ? ["groq", "openrouter"] : ["openrouter", "groq"],
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["llm-preferences"] }),
  });

  const selectBuiltInModel = (provider: ProviderName, modelId: string) => {
    updatePrefs.mutate({
      routing_mode: preferences?.routing_mode === "strict_manual" ? "strict_manual" : "manual_fallback",
      routing_policy: "built_in_auto",
      credential_source: "built_in",
      selected_provider_config_id: "",
      selected_model_id: "",
      preferred_provider: provider,
      preferred_model: modelId,
    });
    setOpen(false);
  };

  const selectPersonalModel = (configId: string, provider: string, modelId: string) => {
    updatePrefs.mutate({
      routing_mode: preferences?.routing_mode === "strict_manual" ? "strict_manual" : "manual_fallback",
      routing_policy: "personal_only",
      credential_source: "personal",
      selected_provider_config_id: configId,
      selected_model_id: modelId,
      preferred_provider: provider,
      preferred_model: modelId,
    });
    setOpen(false);
  };

  return (
    <div className="relative">
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => setOpen((v) => !v)}
        className="h-8 gap-1.5 border-subtle bg-elevated font-mono text-xs text-ink-primary hover:bg-hover"
        title="Configure AI Provider & Dynamic Model Routing"
      >
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            isFallbackActive ? "bg-status-warning" : "bg-status-success"
          }`}
        />
        <span className={compact ? "max-w-[140px] truncate" : "max-w-[220px] truncate"}>
          {label}
        </span>
        {preferences?.credential_source === "personal" ? (
          <Badge variant="default" className="hidden sm:inline-flex px-1.5 py-0 text-[10px]">
            BYOK
          </Badge>
        ) : (
          preferences?.free_only && (
            <Badge variant="success" className="hidden sm:inline-flex px-1.5 py-0 text-[10px]">
              FREE
            </Badge>
          )
        )}
        <ChevronDown className="h-3 w-3 opacity-70" />
      </Button>

      {open && (
        <>
          <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
          <div className="absolute right-0 z-50 mt-2 w-[360px] sm:w-[440px] rounded-lg border border-subtle bg-panel p-3 text-ink-primary shadow-2xl space-y-3">
            <div className="flex items-center justify-between border-b border-subtle pb-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-ink-primary">
                <Cpu className="h-3.5 w-3.5 text-primary" />
                <span>AI Routing & Models</span>
              </div>
              <div className="flex items-center gap-1">
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="h-7 px-2 text-xs"
                  onClick={() => refreshModels.mutate()}
                  disabled={refreshModels.isPending}
                >
                  <RefreshCw className={`h-3 w-3 ${refreshModels.isPending ? "animate-spin" : ""}`} />
                  <span>Refresh</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="h-7 px-2 text-xs"
                  onClick={() => testProvider.mutate(preferences?.preferred_provider || "groq")}
                  disabled={testProvider.isPending}
                >
                  <Zap className="h-3 w-3 text-status-success" />
                  <span>Test</span>
                </Button>
              </div>
            </div>

            {/* Automatic / Policy Switcher */}
            <div className="space-y-1.5">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                Automatic & Routing Policy
              </p>
              <div className="grid grid-cols-3 gap-1">
                {(
                  [
                    { id: "built_in_auto", label: "Built-in Auto" },
                    { id: "personal_only", label: "Personal Only" },
                    { id: "hybrid_auto", label: "Hybrid Auto" },
                  ] as Array<{ id: RoutingPolicy; label: string }>
                ).map((pol) => (
                  <button
                    key={pol.id}
                    type="button"
                    onClick={() =>
                      updatePrefs.mutate({
                        routing_policy: pol.id,
                        routing_mode: pol.id === "personal_only" ? "manual_fallback" : "auto",
                        selected_provider_config_id:
                          pol.id === "built_in_auto"
                            ? ""
                            : preferences?.selected_provider_config_id || customProviders[0]?.id || "",
                        selected_model_id:
                          pol.id === "built_in_auto"
                            ? ""
                            : preferences?.selected_model_id || customProviders[0]?.default_model_id || "",
                      })
                    }
                    className={`rounded px-2 py-1.5 text-[11px] font-medium transition-colors ${
                      preferences?.routing_policy === pol.id
                        ? "bg-primary text-primary-foreground"
                        : "bg-elevated text-ink-secondary hover:bg-hover hover:text-ink-primary"
                    }`}
                  >
                    {pol.label}
                  </button>
                ))}
              </div>
              <div className="grid grid-cols-3 gap-1">
                {(
                  [
                    { id: "auto", label: "Auto" },
                    { id: "manual_fallback", label: "Manual+Fallback" },
                    { id: "strict_manual", label: "Strict Manual" },
                  ] as Array<{ id: RoutingMode; label: string }>
                ).map((mode) => (
                  <button
                    key={mode.id}
                    type="button"
                    onClick={() =>
                      updatePrefs.mutate({
                        routing_mode: mode.id,
                        auto_fallback: mode.id !== "strict_manual",
                      })
                    }
                    className={`rounded px-2 py-1 text-[10px] font-medium transition-colors ${
                      preferences?.routing_mode === mode.id
                        ? "bg-hover text-ink-primary border border-primary/40"
                        : "bg-app text-ink-muted hover:bg-hover hover:text-ink-primary"
                    }`}
                  >
                    {mode.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Search */}
            <div className="relative">
              <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-ink-muted" />
              <Input
                placeholder="Search Built-in & My Provider models..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="h-7 pl-8 text-xs"
              />
            </div>

            {/* Grouped Catalog */}
            <div className="max-h-64 overflow-y-auto space-y-3 pr-1">
              {modelsLoading ? (
                <div className="flex items-center justify-center py-6">
                  <Loader2 className="h-4 w-4 animate-spin text-primary" />
                </div>
              ) : (
                <>
                  {/* Recently Used Models */}
                  {recentlyUsed.length > 0 && (
                    <div className="space-y-1">
                      <p className="px-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                        Recently Used Models
                      </p>
                      {recentlyUsed.map((r) => (
                        <button
                          key={r.key}
                          type="button"
                          onClick={() =>
                            r.providerConfigId
                              ? selectPersonalModel(r.providerConfigId, r.provider, r.model)
                              : selectBuiltInModel(r.provider, r.model)
                          }
                          className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-[11px] hover:bg-hover ${
                            activeSelectionKey === r.key ? "bg-primary/15 text-ink-primary" : "text-ink-secondary"
                          }`}
                        >
                          <span className="truncate font-mono">{r.model}</span>
                          <Badge variant="outline" className="text-[9px]">
                            {r.provider}
                          </Badge>
                        </button>
                      ))}
                    </div>
                  )}

                  {/* My Providers */}
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between px-1">
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                        My Providers ({customModelsGrouped.length})
                      </span>
                      <Link
                        to="/app/settings/ai-providers"
                        onClick={() => setOpen(false)}
                        className="text-[10px] text-primary hover:underline"
                      >
                        + Add Key
                      </Link>
                    </div>
                    {customModelsGrouped.length === 0 ? (
                      <p className="px-2 text-[11px] text-ink-muted">
                        No personal BYOK providers enabled yet.
                      </p>
                    ) : (
                      customModelsGrouped.map((grp) => (
                        <div key={grp.configId} className="space-y-1 rounded border border-subtle/60 p-1.5">
                          <div className="flex items-center justify-between px-1 text-[10px]">
                            <span className="flex items-center gap-1 font-medium text-ink-primary">
                              <KeyRound className="h-3 w-3 text-primary" />
                              {grp.title}
                            </span>
                            <span
                              className={
                                grp.status === "connected"
                                  ? "text-status-success"
                                  : grp.status === "failed"
                                  ? "text-status-error"
                                  : "text-ink-muted"
                              }
                            >
                              {grp.status}
                            </span>
                          </div>
                          {grp.list.slice(0, 12).map((m) => {
                            const key = `${grp.configId}:${m.model_id}`;
                            const selected = activeSelectionKey === key;
                            return (
                              <button
                                key={key}
                                type="button"
                                onClick={() => selectPersonalModel(grp.configId, m.provider, m.model_id)}
                                className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-[11px] transition-colors ${
                                  selected
                                    ? "bg-primary/15 text-ink-primary"
                                    : "text-ink-secondary hover:bg-hover hover:text-ink-primary"
                                }`}
                              >
                                <span className="flex min-w-0 items-center gap-1.5">
                                  {selected && <Check className="h-3 w-3 shrink-0 text-primary" />}
                                  <span className="truncate font-mono">{m.model_id}</span>
                                </span>
                                <span className="ml-2 flex shrink-0 items-center gap-1 text-[10px] text-ink-muted">
                                  {m.supports_tool_calling ? (
                                    <span title="Tool Calling Supported">
                                      <Wrench className="h-2.5 w-2.5 text-status-info" />
                                    </span>
                                  ) : (
                                    <span title="No Tool Calling">
                                      <AlertTriangle className="h-2.5 w-2.5 text-status-warning" />
                                    </span>
                                  )}
                                  <Badge
                                    variant={m.is_free ? "success" : "secondary"}
                                    className="px-1 py-0 text-[9px]"
                                  >
                                    {m.is_free ? "FREE" : "BYOK"}
                                  </Badge>
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      ))
                    )}
                  </div>

                  {/* Built-in Free Models */}
                  {[
                    {
                      title: "Built-in Free • GROQ",
                      provider: "groq",
                      list: builtInFreeModels.filter((m) => m.provider === "groq"),
                    },
                    {
                      title: "Built-in Free • OPENROUTER",
                      provider: "openrouter",
                      list: builtInFreeModels.filter((m) => m.provider === "openrouter"),
                    },
                  ].map((group) => {
                    const pStatus = providerStatusMap[group.provider];
                    return (
                      <div key={group.provider} className="space-y-1">
                        <div className="flex items-center justify-between px-1">
                          <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                            {group.title} ({group.list.length})
                          </span>
                          {pStatus && (
                            <span
                              className={`text-[10px] ${
                                !pStatus.configured
                                  ? "text-ink-muted"
                                  : pStatus.circuit === "CLOSED"
                                  ? "text-status-success"
                                  : "text-status-warning"
                              }`}
                            >
                              {!pStatus.configured ? "Unconfigured" : pStatus.circuit}
                            </span>
                          )}
                        </div>
                        {group.list.slice(0, 15).map((m) => {
                          const key = `${group.provider}:${m.model_id}`;
                          const isSelected = activeSelectionKey === key;
                          return (
                            <button
                              key={key}
                              type="button"
                              onClick={() => selectBuiltInModel(group.provider, m.model_id)}
                              className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-[11px] transition-colors ${
                                isSelected
                                  ? "bg-primary/15 text-ink-primary"
                                  : "text-ink-secondary hover:bg-hover hover:text-ink-primary"
                              }`}
                            >
                              <span className="flex min-w-0 items-center gap-1.5">
                                {isSelected && <Check className="h-3 w-3 shrink-0 text-primary" />}
                                <span className="truncate font-mono">{m.model_id}</span>
                              </span>
                              <span className="ml-2 flex shrink-0 items-center gap-1 text-[10px] text-ink-muted">
                                {m.supports_tool_calling && (
                                  <span title="Tool Calling">
                                    <Wrench className="h-2.5 w-2.5 text-status-info" />
                                  </span>
                                )}
                                <span>{Math.round(m.context_window / 1024)}k</span>
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    );
                  })}
                </>
              )}
            </div>

            {/* Settings Footer */}
            <div className="space-y-2 border-t border-subtle pt-2.5 text-[11px]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="flex items-center gap-1.5 text-ink-secondary cursor-pointer">
                  <input
                    type="checkbox"
                    checked={preferences?.free_only ?? true}
                    onChange={(e) =>
                      updatePrefs.mutate({
                        free_only: e.target.checked,
                        allow_paid_models: !e.target.checked,
                      })
                    }
                  />
                  <ShieldCheck className="h-3 w-3 text-status-success" />
                  <span>Free-only built-ins</span>
                </label>

                <Select
                  value={preferences?.provider_priority?.[0] || "groq"}
                  onChange={(e) => setPriorityMutation.mutate(e.target.value)}
                  className="h-7 text-[11px]"
                  wrapperClassName="w-40"
                  title="Primary built-in provider priority"
                >
                  <option value="groq">Priority: Groq first</option>
                  <option value="openrouter">Priority: OpenRouter first</option>
                </Select>
              </div>

              <div className="flex items-center justify-between pt-1">
                <Link
                  to="/app/settings/ai-providers"
                  onClick={() => setOpen(false)}
                  className="text-primary hover:underline"
                >
                  Open AI Provider Settings →
                </Link>
                {(preferences?.selected_model_id || preferences?.preferred_model) && (
                  <span className="truncate max-w-[180px] font-mono text-[10px] text-ink-muted">
                    Pref: {(preferences.selected_model_id || preferences.preferred_model).split("/").pop()}
                  </span>
                )}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

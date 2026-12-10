import React, { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertCircle,
  KeyRound,
  Loader2,
  RefreshCw,
  ShieldAlert,
  X,
  Zap,
} from "lucide-react";
import { llmService, type CreateCustomProviderPayload } from "@/services/llmService";
import type {
  APIProtocol,
  CustomProviderConfig,
  ProviderPreset,
  ProviderType,
} from "@/types/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";

interface Props {
  open: boolean;
  onClose: () => void;
  presets: ProviderPreset[];
  editing?: CustomProviderConfig | null;
}

export function AddEditProviderModal({ open, onClose, presets, editing }: Props) {
  const qc = useQueryClient();
  const isEdit = Boolean(editing);

  const [providerType, setProviderType] = useState<ProviderType>("openai");
  const [displayName, setDisplayName] = useState("");
  const [apiProtocol, setApiProtocol] = useState<APIProtocol>("openai_compatible");
  const [baseUrl, setBaseUrl] = useState("https://api.openai.com/v1");
  const [apiKey, setApiKey] = useState("");
  const [defaultModelId, setDefaultModelId] = useState("");
  const [isFree, setIsFree] = useState(false);
  const [toolCalling, setToolCalling] = useState(true);
  const [structuredOutput, setStructuredOutput] = useState(true);
  const [contextWindow, setContextWindow] = useState(128000);
  const [maxOutputTokens, setMaxOutputTokens] = useState(8192);
  const [allowFallback, setAllowFallback] = useState(false);
  const [allowPaidFallback, setAllowPaidFallback] = useState(false);
  const [fallbackPriority, setFallbackPriority] = useState(100);
  const [maxRequestsPerDay, setMaxRequestsPerDay] = useState(500);
  const [maxTokensPerDay, setMaxTokensPerDay] = useState(1000000);
  const [requestTimeout, setRequestTimeout] = useState(60);
  const [consentAccepted, setConsentAccepted] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<string | null>(null);
  const [savedId, setSavedId] = useState<string | null>(null);

  const activePreset =
    presets.find((p) => p.provider_type === providerType) || presets[0];

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setTestResult(null);
    if (editing) {
      setSavedId(editing.id);
      setProviderType(editing.provider_type);
      setDisplayName(editing.display_name);
      setApiProtocol(editing.api_protocol);
      setBaseUrl(editing.base_url);
      setApiKey("");
      setDefaultModelId(editing.default_model_id);
      setIsFree(editing.is_free);
      setToolCalling(editing.capabilities.tool_calling);
      setStructuredOutput(editing.capabilities.structured_output);
      setContextWindow(editing.capabilities.context_window);
      setMaxOutputTokens(editing.capabilities.max_output_tokens);
      setAllowFallback(editing.allow_fallback);
      setAllowPaidFallback(editing.allow_paid_fallback);
      setFallbackPriority(editing.fallback_priority);
      setMaxRequestsPerDay(editing.usage_limits.max_requests_per_day);
      setMaxTokensPerDay(editing.usage_limits.max_tokens_per_day);
      setRequestTimeout(editing.usage_limits.request_timeout);
      setConsentAccepted(editing.external_consent_accepted);
    } else {
      const def = presets.find((p) => p.provider_type === "openai") || presets[0];
      setSavedId(null);
      if (def) {
        setProviderType(def.provider_type);
        setDisplayName(`My ${def.display_name}`);
        setApiProtocol(def.default_protocol);
        setBaseUrl(def.official_base_url);
        setDefaultModelId(def.default_models_hint[0] || "");
        setIsFree(def.is_free_default);
      }
      setApiKey("");
      setToolCalling(true);
      setStructuredOutput(true);
      setContextWindow(128000);
      setMaxOutputTokens(8192);
      setAllowFallback(false);
      setAllowPaidFallback(false);
      setFallbackPriority(100);
      setMaxRequestsPerDay(500);
      setMaxTokensPerDay(1000000);
      setRequestTimeout(60);
      setConsentAccepted(false);
    }
  }, [open, editing, presets]);

  const handlePresetChange = (nextType: ProviderType) => {
    setProviderType(nextType);
    const p = presets.find((x) => x.provider_type === nextType);
    if (p && !isEdit) {
      setDisplayName(`My ${p.display_name}`);
      setApiProtocol(p.default_protocol);
      setBaseUrl(p.official_base_url);
      setDefaultModelId(p.default_models_hint[0] || "");
      setIsFree(p.is_free_default);
    }
  };

  const buildPayload = (): CreateCustomProviderPayload => ({
    display_name: displayName.trim(),
    provider_type: providerType,
    api_protocol: apiProtocol,
    base_url: baseUrl.trim(),
    api_key: apiKey.trim(),
    default_model_id: defaultModelId.trim(),
    capabilities: {
      tool_calling: toolCalling,
      streaming: true,
      structured_output: structuredOutput,
      context_window: Number(contextWindow) || 32768,
      max_output_tokens: Number(maxOutputTokens) || 4096,
    },
    is_free: isFree,
    allow_fallback: allowFallback,
    allow_paid_fallback: allowFallback && allowPaidFallback,
    fallback_priority: Number(fallbackPriority) || 100,
    usage_limits: {
      max_requests_per_day: Number(maxRequestsPerDay) || 500,
      max_tokens_per_day: Number(maxTokensPerDay) || 1000000,
      request_timeout: Number(requestTimeout) || 60,
    },
    external_consent_accepted: consentAccepted,
  });

  const saveMutation = useMutation({
    mutationFn: async (opts: { testAfter?: boolean; fetchAfter?: boolean }) => {
      setErrorMsg(null);
      setTestResult(null);
      const targetId = savedId || editing?.id || null;
      let saved: CustomProviderConfig;
      if (targetId) {
        const patch: Partial<CreateCustomProviderPayload> = buildPayload();
        if (!patch.api_key) delete patch.api_key;
        saved = await llmService.updateCustomProvider(targetId, patch);
      } else {
        if (!apiKey.trim()) throw new Error("API key is required");
        saved = await llmService.createCustomProvider(buildPayload());
        setSavedId(saved.id);
      }

      if (opts.fetchAfter) {
        const list = await llmService.refreshCustomProviderModels(saved.id);
        setTestResult(`Discovered ${list.length} model(s) from ${saved.display_name}.`);
        if (list.length > 0 && !defaultModelId.trim()) {
          setDefaultModelId(list[0].model_id);
        }
      }
      if (opts.testAfter) {
        const res = await llmService.testCustomProvider(saved.id, {
          model_id: defaultModelId.trim(),
          run_inference_test: true,
        });
        if (!res.ok) {
          throw new Error(res.error || "Connection test failed");
        }
        setTestResult(
          `Connected! Verified ${res.model_count ?? 0} model(s)${res.inference_ok ? " and minimal inference passed" : ""}.`
        );
      }
      return { saved, closeAfter: !opts.testAfter && !opts.fetchAfter };
    },
    onSuccess: ({ closeAfter }) => {
      qc.invalidateQueries({ queryKey: ["llm-custom-providers"] });
      qc.invalidateQueries({ queryKey: ["llm-models"] });
      qc.invalidateQueries({ queryKey: ["llm-models-all"] });
      if (closeAfter) {
        toast.success(isEdit ? "Provider configuration updated" : "Provider added cleanly");
        onClose();
      } else {
        toast.success("Provider verified");
      }
    },
    onError: (err) => {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save provider");
    },
  });

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-[2px] p-4">
      <div className="fixed inset-0" onClick={onClose} />
      <div
        role="dialog"
        aria-modal="true"
        className="relative z-10 max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-lg border border-subtle bg-panel p-5 text-ink-primary shadow-2xl space-y-4"
      >
        <div className="flex items-center justify-between border-b border-subtle pb-3">
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-primary" />
            <h2 className="text-base font-semibold">
              {isEdit ? `Edit Provider — ${editing?.display_name}` : "Add Personal AI Provider (BYOK)"}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-ink-secondary hover:bg-hover"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {errorMsg && (
          <div className="flex items-start gap-2 rounded-md border border-red-500/30 bg-red-500/10 p-2.5 text-xs text-status-error">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {testResult && (
          <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 p-2.5 text-xs text-status-success">
            {testResult}
          </div>
        )}

        <div className="grid gap-3 sm:grid-cols-2 text-xs">
          <div className="space-y-1">
            <label className="font-medium text-ink-secondary">Provider Preset</label>
            <Select
              value={providerType}
              disabled={isEdit}
              onChange={(e) => handlePresetChange(e.target.value as ProviderType)}
            >
              {presets.map((p) => (
                <option key={p.provider_type} value={p.provider_type}>
                  {p.display_name}
                </option>
              ))}
            </Select>
          </div>

          <div className="space-y-1">
            <label className="font-medium text-ink-secondary">Display Name</label>
            <Input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="e.g. Work OpenAI Key"
            />
          </div>

          <div className="space-y-1">
            <label className="font-medium text-ink-secondary">API Protocol</label>
            <Select
              value={apiProtocol}
              onChange={(e) => setApiProtocol(e.target.value as APIProtocol)}
            >
              {(activePreset?.supported_protocols || ["openai_compatible"]).map((proto) => (
                <option key={proto} value={proto}>
                  {proto}
                </option>
              ))}
            </Select>
          </div>

          <div className="space-y-1">
            <label className="font-medium text-ink-secondary">Base URL (HTTPS only)</label>
            <Input
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://api.openai.com/v1"
              className="font-mono text-xs"
            />
          </div>

          <div className="space-y-1 sm:col-span-2">
            <label className="font-medium text-ink-secondary">
              API Key {isEdit && `(leave blank to keep ${editing?.masked_api_key})`}
            </label>
            <Input
              type="password"
              autoComplete="off"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={isEdit ? "•••••••••••••••• (unchanged)" : "Paste your provider API key"}
              className="font-mono text-xs"
            />
            <p className="text-[11px] text-ink-muted">
              Encrypted server-side with AES-256-GCM before persistence. Never stored in browser storage or returned in API responses.
            </p>
          </div>

          <div className="space-y-1 sm:col-span-2">
            <label className="font-medium text-ink-secondary">Model ID</label>
            <Input
              value={defaultModelId}
              onChange={(e) => setDefaultModelId(e.target.value)}
              placeholder="e.g. gpt-4o, claude-sonnet-4-20250514, gemini-2.5-flash"
              className="font-mono text-xs"
            />
            {activePreset?.default_models_hint?.length ? (
              <div className="flex flex-wrap gap-1 pt-1">
                {activePreset.default_models_hint.map((hint) => (
                  <button
                    key={hint}
                    type="button"
                    onClick={() => setDefaultModelId(hint)}
                    className="rounded border border-subtle bg-elevated px-1.5 py-0.5 font-mono text-[10px] text-ink-secondary hover:border-primary hover:text-ink-primary"
                  >
                    {hint}
                  </button>
                ))}
              </div>
            ) : null}
          </div>

          <div className="space-y-1">
            <label className="font-medium text-ink-secondary">Daily Request Limit</label>
            <Input
              type="number"
              min={1}
              value={maxRequestsPerDay}
              onChange={(e) => setMaxRequestsPerDay(Number(e.target.value))}
            />
          </div>

          <div className="space-y-1">
            <label className="font-medium text-ink-secondary">Daily Token Limit</label>
            <Input
              type="number"
              min={1000}
              value={maxTokensPerDay}
              onChange={(e) => setMaxTokensPerDay(Number(e.target.value))}
            />
          </div>

          <div className="space-y-1">
            <label className="font-medium text-ink-secondary">Fallback Priority (lower runs earlier)</label>
            <Input
              type="number"
              min={1}
              max={1000}
              value={fallbackPriority}
              onChange={(e) => setFallbackPriority(Number(e.target.value))}
            />
          </div>

          <div className="space-y-1">
            <label className="font-medium text-ink-secondary">Context Window / Timeout (s)</label>
            <div className="grid grid-cols-2 gap-2">
              <Input
                type="number"
                min={2048}
                value={contextWindow}
                onChange={(e) => setContextWindow(Number(e.target.value))}
                title="Context window tokens"
              />
              <Input
                type="number"
                min={5}
                max={180}
                value={requestTimeout}
                onChange={(e) => setRequestTimeout(Number(e.target.value))}
                title="Timeout seconds"
              />
            </div>
          </div>
        </div>

        {/* Capabilities & Routing Toggles */}
        <div className="grid gap-2 rounded-md border border-subtle bg-app p-3 text-xs sm:grid-cols-2">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={toolCalling}
              onChange={(e) => setToolCalling(e.target.checked)}
            />
            <span>Supports Agentic Tool Calling</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={structuredOutput}
              onChange={(e) => setStructuredOutput(e.target.checked)}
            />
            <span>Supports Structured JSON Output</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={isFree}
              onChange={(e) => setIsFree(e.target.checked)}
            />
            <span>Eligible as Free Tier (no billing risk)</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={allowFallback}
              onChange={(e) => setAllowFallback(e.target.checked)}
            />
            <span>Include in Automatic Hybrid Fallback</span>
          </label>
          {allowFallback && !isFree && (
            <label className="flex items-center gap-2 cursor-pointer sm:col-span-2 text-status-warning">
              <input
                type="checkbox"
                checked={allowPaidFallback}
                onChange={(e) => setAllowPaidFallback(e.target.checked)}
              />
              <span>Explicitly authorize paid fallback when free models exhaust</span>
            </label>
          )}
        </div>

        {/* Privacy Consent Notice */}
        <div className="space-y-2 rounded-md border border-indigo-500/30 bg-indigo-500/10 p-3 text-xs">
          <div className="flex items-start gap-2">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
            <div className="space-y-1">
              <p className="font-medium text-ink-primary">
                External Repository Code Processing Notice
              </p>
              <p className="text-[11px] text-ink-secondary">
                {activePreset?.privacy_notice ||
                  "Redacted source code snippets will be sent to this external provider."}{" "}
                Connection and minimal inference testing may consume your API quota or incur a small charge.
              </p>
            </div>
          </div>
          <label className="flex items-center gap-2 cursor-pointer font-medium">
            <input
              type="checkbox"
              checked={consentAccepted}
              onChange={(e) => setConsentAccepted(e.target.checked)}
            />
            <span>I consent to sending redacted private repository code to this provider</span>
          </label>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-subtle pt-3">
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={saveMutation.isPending || !displayName.trim() || !defaultModelId.trim()}
              onClick={() => saveMutation.mutate({ fetchAfter: true })}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>Fetch Models</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={saveMutation.isPending || !displayName.trim() || !defaultModelId.trim()}
              onClick={() => saveMutation.mutate({ testAfter: true })}
            >
              <Zap className="h-3.5 w-3.5 text-status-success" />
              <span>Test Connection</span>
            </Button>
          </div>

          <div className="flex gap-2">
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={
                saveMutation.isPending ||
                !displayName.trim() ||
                !defaultModelId.trim() ||
                (!isEdit && !savedId && !apiKey.trim())
              }
              onClick={() => saveMutation.mutate({})}
            >
              {saveMutation.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>{isEdit || savedId ? "Save Changes" : "Save Provider"}</span>
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}

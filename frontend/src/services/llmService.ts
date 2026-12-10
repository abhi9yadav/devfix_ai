import { apiRequest } from "./apiClient";
import type {
  APIProtocol,
  CustomProviderCapabilities,
  CustomProviderConfig,
  CustomProviderUsageLimits,
  CustomProviderUsageSummary,
  LLMHealthPayload,
  LLMModelMetadata,
  LLMPreferences,
  LLMUsageLog,
  ProviderName,
  ProviderPreset,
  ProviderType,
} from "@/types/api";

export interface CreateCustomProviderPayload {
  display_name: string;
  provider_type: ProviderType;
  api_protocol?: APIProtocol;
  base_url?: string;
  api_key: string;
  default_model_id: string;
  models?: Array<Record<string, unknown> | string>;
  capabilities?: CustomProviderCapabilities;
  is_free?: boolean;
  enabled?: boolean;
  allow_fallback?: boolean;
  allow_paid_fallback?: boolean;
  fallback_priority?: number;
  usage_limits?: CustomProviderUsageLimits;
  external_consent_accepted?: boolean;
}

export const llmService = {
  getPresets: () => apiRequest<ProviderPreset[]>("/llm/presets"),
  getProviders: () => apiRequest<Array<Record<string, unknown>>>("/llm/providers"),
  getModels: (provider?: ProviderName, freeOnly?: boolean, includeCustom = true) => {
    const params = new URLSearchParams();
    if (provider) params.set("provider", provider);
    if (freeOnly !== undefined) params.set("free_only", String(freeOnly));
    params.set("include_custom", String(includeCustom));
    const qs = params.toString();
    return apiRequest<LLMModelMetadata[]>(`/llm/models${qs ? `?${qs}` : ""}`);
  },
  refreshModels: () => apiRequest("/llm/models/refresh", { method: "POST" }),
  getPreferences: () => apiRequest<LLMPreferences>("/llm/preferences"),
  updatePreferences: (patch: Partial<LLMPreferences>) =>
    apiRequest<LLMPreferences>("/llm/preferences", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  testProvider: (provider: ProviderName) =>
    apiRequest<{ ok: boolean; model_count?: number; free_model_count?: number; error?: string }>(
      "/llm/providers/test",
      {
        method: "POST",
        body: JSON.stringify({ provider }),
      }
    ),
  getHealth: () => apiRequest<LLMHealthPayload>("/llm/health"),
  getUsage: (limit = 50) => apiRequest<LLMUsageLog[]>(`/llm/usage?limit=${limit}`),
  getUsageSummary: () =>
    apiRequest<Record<string, CustomProviderUsageSummary>>("/llm/usage/summary"),
  getFallbackHistory: (limit = 50) =>
    apiRequest<LLMUsageLog[]>(`/llm/fallback-history?limit=${limit}`),

  // Custom BYOK Providers
  listCustomProviders: () => apiRequest<CustomProviderConfig[]>("/llm/custom-providers"),
  createCustomProvider: (payload: CreateCustomProviderPayload) =>
    apiRequest<CustomProviderConfig>("/llm/custom-providers", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateCustomProvider: (
    id: string,
    patch: Partial<CreateCustomProviderPayload>
  ) =>
    apiRequest<CustomProviderConfig>(`/llm/custom-providers/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deleteCustomProvider: (id: string) =>
    apiRequest<{ deleted: boolean }>(`/llm/custom-providers/${id}`, {
      method: "DELETE",
    }),
  testCustomProvider: (
    id: string,
    opts?: { model_id?: string; run_inference_test?: boolean }
  ) =>
    apiRequest<{
      ok: boolean;
      model_count?: number;
      inference_tested?: boolean;
      inference_ok?: boolean;
      error?: string;
    }>(`/llm/custom-providers/${id}/test`, {
      method: "POST",
      body: JSON.stringify(opts || {}),
    }),
  getCustomProviderModels: (id: string) =>
    apiRequest<LLMModelMetadata[]>(`/llm/custom-providers/${id}/models`),
  refreshCustomProviderModels: (id: string) =>
    apiRequest<LLMModelMetadata[]>(`/llm/custom-providers/${id}/models/refresh`, {
      method: "POST",
    }),
  rotateCustomProviderKey: (id: string, newApiKey?: string) =>
    apiRequest<CustomProviderConfig>(`/llm/custom-providers/${id}/rotate-key`, {
      method: "POST",
      body: JSON.stringify(newApiKey ? { new_api_key: newApiKey } : {}),
    }),
};

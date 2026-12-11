import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { llmService } from "@/services/llmService";
import type { LLMPreferences, ProviderName } from "@/types/api";

export function useLLMPreferences() {
  const qc = useQueryClient();
  const { isDemoUser } = useAuth();

  const prefsQuery = useQuery({
    queryKey: ["llm-preferences"],
    queryFn: llmService.getPreferences,
  });

  const modelsQuery = useQuery({
    queryKey: ["llm-models", prefsQuery.data?.free_only],
    queryFn: () =>
      llmService.getModels(undefined, prefsQuery.data?.free_only ?? true, !isDemoUser),
    enabled: Boolean(prefsQuery.data),
  });

  const customProvidersQuery = useQuery({
    queryKey: ["llm-custom-providers"],
    queryFn: llmService.listCustomProviders,
    enabled: !isDemoUser,
  });

  const usageQuery = useQuery({
    queryKey: ["llm-usage-recent"],
    queryFn: () => llmService.getUsage(20),
  });

  const updatePrefs = useMutation({
    mutationFn: (patch: Partial<LLMPreferences>) => llmService.updatePreferences(patch),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["llm-preferences"] });
      qc.invalidateQueries({ queryKey: ["llm-models"] });
      toast.success("AI routing preference updated");
    },
    onError: (err) => {
      toast.error(err instanceof Error ? err.message : "Failed to update AI preferences");
    },
  });

  const refreshModels = useMutation({
    mutationFn: llmService.refreshModels,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["llm-models"] });
      qc.invalidateQueries({ queryKey: ["llm-models-all"] });
      qc.invalidateQueries({ queryKey: ["llm-custom-providers"] });
      toast.success("Model catalogs refreshed");
    },
    onError: (err) => {
      toast.error(err instanceof Error ? err.message : "Failed to refresh models");
    },
  });

  const testProvider = useMutation({
    mutationFn: (provider: ProviderName) => llmService.testProvider(provider),
    onSuccess: (res, provider) => {
      if (res.ok) {
        toast.success(`${provider.toUpperCase()} connected (${res.model_count} models)`);
      } else {
        toast.error(`${provider.toUpperCase()}: ${res.error || "Connection failed"}`);
      }
      qc.invalidateQueries({ queryKey: ["llm-health"] });
    },
  });

  return {
    preferences: prefsQuery.data,
    isLoading: prefsQuery.isLoading,
    models: modelsQuery.data || [],
    modelsLoading: modelsQuery.isLoading,
    customProviders: customProvidersQuery.data || [],
    recentUsage: usageQuery.data || [],
    updatePrefs,
    refreshModels,
    testProvider,
  };
}

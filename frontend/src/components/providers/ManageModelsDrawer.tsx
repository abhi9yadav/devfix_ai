import React, { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  Check,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  Wrench,
  X,
  Zap,
} from "lucide-react";
import { llmService } from "@/services/llmService";
import type { CustomProviderConfig } from "@/types/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";

interface Props {
  provider: CustomProviderConfig | null;
  onClose: () => void;
}

export function ManageModelsDrawer({ provider, onClose }: Props) {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [manualModelId, setManualModelId] = useState("");

  const refreshMutation = useMutation({
    mutationFn: () => llmService.refreshCustomProviderModels(provider!.id),
    onSuccess: (list) => {
      qc.invalidateQueries({ queryKey: ["llm-custom-providers"] });
      qc.invalidateQueries({ queryKey: ["llm-models"] });
      toast.success(`Fetched ${list.length} model(s)`);
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Failed to fetch models"),
  });

  const setDefaultMutation = useMutation({
    mutationFn: (modelId: string) =>
      llmService.updateCustomProvider(provider!.id, {
        default_model_id: modelId,
        models: [
          ...(provider?.models || []).map((m) => ({ ...m }) as unknown as Record<string, unknown>),
          ...(provider?.models.some((m) => m.model_id === modelId) ? [] : [modelId]),
        ],
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["llm-custom-providers"] });
      qc.invalidateQueries({ queryKey: ["llm-models"] });
      setManualModelId("");
      toast.success("Default model updated");
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Failed to update model"),
  });

  const probeModelMutation = useMutation({
    mutationFn: (modelId: string) =>
      llmService.testCustomProvider(provider!.id, {
        model_id: modelId,
        run_inference_test: true,
      }),
    onSuccess: (res, modelId) => {
      qc.invalidateQueries({ queryKey: ["llm-custom-providers"] });
      if (res.ok) {
        toast.success(`Inference verified for ${modelId}`);
      } else {
        toast.error(res.error || "Probe failed");
      }
    },
  });

  const filtered = useMemo(() => {
    if (!provider) return [];
    const q = search.trim().toLowerCase();
    return (provider.models || []).filter(
      (m) =>
        !q ||
        m.model_id.toLowerCase().includes(q) ||
        m.display_name.toLowerCase().includes(q)
    );
  }, [provider, search]);

  if (!provider) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-[2px]">
      <div className="fixed inset-0" onClick={onClose} />
      <div
        role="dialog"
        aria-modal="true"
        className="relative z-10 flex h-full w-full flex-col border-l border-subtle bg-panel text-ink-primary shadow-2xl sm:w-[460px]"
      >
        <div className="flex items-center justify-between border-b border-subtle px-4 py-3">
          <div className="min-w-0">
            <h2 className="truncate text-sm font-semibold">Manage Models — {provider.display_name}</h2>
            <p className="text-[11px] text-ink-muted">
              Default: <span className="font-mono text-ink-primary">{provider.default_model_id}</span>
            </p>
          </div>
          <button type="button" onClick={onClose} className="rounded p-1 hover:bg-hover">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 border-b border-subtle p-4 text-xs">
          <div className="flex gap-2">
            <div className="relative flex-1">
              <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-muted" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search models..."
                className="pl-8 text-xs"
              />
            </div>
            <Button
              size="sm"
              variant="outline"
              onClick={() => refreshMutation.mutate()}
              disabled={refreshMutation.isPending}
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshMutation.isPending ? "animate-spin" : ""}`}
              />
              <span>Fetch</span>
            </Button>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!manualModelId.trim()) return;
              setDefaultMutation.mutate(manualModelId.trim());
            }}
            className="flex gap-2"
          >
            <Input
              value={manualModelId}
              onChange={(e) => setManualModelId(e.target.value)}
              placeholder="Enter exact model ID manually..."
              className="font-mono text-xs"
            />
            <Button
              type="submit"
              size="sm"
              disabled={!manualModelId.trim() || setDefaultMutation.isPending}
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Add</span>
            </Button>
          </form>
        </div>

        <div className="flex-1 overflow-y-auto divide-y divide-subtle p-3">
          {filtered.length === 0 ? (
            <p className="py-12 text-center text-xs text-ink-muted">
              No matching models. Click Fetch or enter a model ID manually above.
            </p>
          ) : (
            filtered.map((m) => {
              const isDefault = m.model_id === provider.default_model_id;
              return (
                <div key={m.model_id} className="flex items-center justify-between gap-2 py-2.5 text-xs">
                  <div className="min-w-0 space-y-1">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate font-mono font-medium">{m.model_id}</span>
                      {isDefault && <Badge variant="success">Default</Badge>}
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-ink-muted">
                      <span>{Math.round(m.context_window / 1024)}k ctx</span>
                      {m.supports_tool_calling ? (
                        <Badge variant="outline" className="px-1 py-0 text-[9px]">
                          <Wrench className="mr-0.5 h-2.5 w-2.5" />
                          Tools
                        </Badge>
                      ) : (
                        <Badge variant="warning" className="px-1 py-0 text-[9px]">
                          <AlertTriangle className="mr-0.5 h-2.5 w-2.5" />
                          No Tools
                        </Badge>
                      )}
                      {m.supports_structured_output && (
                        <Badge variant="outline" className="px-1 py-0 text-[9px]">
                          JSON
                        </Badge>
                      )}
                      <Badge variant={m.is_free ? "success" : "secondary"} className="px-1 py-0 text-[9px]">
                        {m.is_free ? "Free" : "Paid"}
                      </Badge>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 px-2 text-[11px]"
                      onClick={() => probeModelMutation.mutate(m.model_id)}
                      disabled={probeModelMutation.isPending}
                      title="Run minimal inference check (may consume quota)"
                    >
                      {probeModelMutation.isPending ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <Zap className="h-3 w-3 text-status-success" />
                      )}
                    </Button>
                    {!isDefault && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 px-2 text-[11px]"
                        onClick={() => setDefaultMutation.mutate(m.model_id)}
                        disabled={setDefaultMutation.isPending}
                      >
                        <Check className="h-3 w-3" />
                        <span>Use</span>
                      </Button>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}

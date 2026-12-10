import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { API_BASE_URL, getAuthToken, isMisconfiguredProductionApi } from "@/services/apiClient";
import { agentService } from "@/services/agentService";
import { useUIStore } from "@/stores/uiStore";
import type { AgentSession, ToolCallLog } from "@/types/api";

export interface ProviderTimelineEvent {
  event: string;
  agent?: string;
  provider?: string;
  model?: string;
  message: string;
  timestamp: string;
}

const GATEWAY_EVENTS = [
  "MODEL_SELECTED",
  "LLM_REQUEST_STARTED",
  "LLM_REQUEST_COMPLETED",
  "MODEL_RATE_LIMITED",
  "PROVIDER_UNAVAILABLE",
  "FALLBACK_STARTED",
  "FALLBACK_COMPLETED",
  "ALL_MODELS_EXHAUSTED",
  "PROVIDER_RECOVERED",
  "AGENT_PAUSED",
  "AGENT_RESUMED",
] as const;

export function useAgentStream(sessionId?: string | null) {
  const queryClient = useQueryClient();
  const pushNotification = useUIStore((s) => s.pushNotification);
  const [liveSession, setLiveSession] = useState<AgentSession | null>(null);
  const [liveTools, setLiveTools] = useState<ToolCallLog[]>([]);
  const [providerEvents, setProviderEvents] = useState<ProviderTimelineEvent[]>([]);
  const [actualProvider, setActualProvider] = useState<string>("");
  const [actualModel, setActualModel] = useState<string>("");
  const [streamConnected, setStreamConnected] = useState(false);

  const sessionQuery = useQuery({
    queryKey: ["agent-session", sessionId],
    queryFn: () => agentService.getSession(sessionId!),
    enabled: Boolean(sessionId),
    refetchInterval: (q) => (q.state.data?.status === "running" ? 4000 : false),
  });

  useEffect(() => {
    if (sessionQuery.data) {
      setLiveSession(sessionQuery.data);
      setLiveTools(sessionQuery.data.tool_call_history || []);
    }
  }, [sessionQuery.data]);

  useEffect(() => {
    if (!sessionId) {
      setLiveSession(null);
      setLiveTools([]);
      setProviderEvents([]);
      return;
    }

    let source: EventSource | null = null;
    let closed = false;
    let reconnectTimer: number | undefined;
    let attempts = 0;

    const connect = async (forceRefresh = false) => {
      if (isMisconfiguredProductionApi()) return;
      const token = await getAuthToken(forceRefresh);
      if (!token || closed) return;

      const url = `${API_BASE_URL}/agents/sessions/${sessionId}/stream?token=${encodeURIComponent(token)}`;
      source = new EventSource(url);

      source.onopen = () => {
        attempts = 0;
        setStreamConnected(true);
      };

      source.addEventListener("snapshot", (ev) => {
        try {
          const parsed = JSON.parse((ev as MessageEvent).data) as AgentSession;
          setLiveSession(parsed);
          setLiveTools(parsed.tool_call_history || []);
        } catch {
          // ignore parse errors
        }
      });

      source.addEventListener("agent_changed", (ev) => {
        try {
          const data = JSON.parse((ev as MessageEvent).data) as { agent: string };
          setLiveSession((prev) =>
            prev ? { ...prev, current_agent: data.agent } : prev
          );
        } catch {
          // ignore
        }
      });

      source.addEventListener("plan_created", (ev) => {
        try {
          const data = JSON.parse((ev as MessageEvent).data);
          setLiveSession((prev) =>
            prev
              ? {
                  ...prev,
                  execution_plan: data.execution_plan || prev.execution_plan,
                  selected_files: data.selected_files || prev.selected_files,
                }
              : prev
          );
        } catch {
          // ignore
        }
      });

      source.addEventListener("tool_called", (ev) => {
        try {
          const log = JSON.parse((ev as MessageEvent).data) as ToolCallLog;
          setLiveTools((prev) => [...prev, log]);
        } catch {
          // ignore
        }
      });

      source.addEventListener("validation_completed", (ev) => {
        try {
          const val = JSON.parse((ev as MessageEvent).data);
          setLiveSession((prev) => (prev ? { ...prev, validation_results: val } : prev));
        } catch {
          // ignore
        }
      });

      for (const evtName of GATEWAY_EVENTS) {
        source.addEventListener(evtName, (ev) => {
          try {
            const data = JSON.parse((ev as MessageEvent).data);
            if (data.provider) setActualProvider(data.provider);
            if (data.model) setActualModel(data.model);

            const msg =
              data.message ||
              `[${data.agent || "Gateway"}] ${evtName} ${data.provider || ""}${data.model ? `/${data.model}` : ""}`;

            setProviderEvents((prev) => [
              ...prev,
              {
                event: evtName,
                agent: data.agent,
                provider: data.provider,
                model: data.model,
                message: msg,
                timestamp: new Date().toLocaleTimeString(),
              },
            ]);

            if (evtName === "FALLBACK_STARTED") {
              toast.warning(`Fallback switched to ${data.provider}/${data.model}`);
              pushNotification({
                title: "AI Model Fallback",
                description: msg,
                level: "warning",
                link: `/app/agents/${sessionId}`,
              });
            } else if (evtName === "AGENT_PAUSED") {
              toast.error("Agent paused: free-tier models exhausted");
              pushNotification({
                title: "Agent Session Paused",
                description: msg,
                level: "error",
                link: `/app/agents/${sessionId}`,
              });
              queryClient.invalidateQueries({ queryKey: ["agent-session", sessionId] });
            }
          } catch {
            // ignore
          }
        });
      }

      source.addEventListener("session_completed", () => {
        setStreamConnected(false);
        queryClient.invalidateQueries({ queryKey: ["agent-session", sessionId] });
        queryClient.invalidateQueries({ queryKey: ["agent-sessions"] });
        queryClient.invalidateQueries({ queryKey: ["repository-issues"] });
        queryClient.invalidateQueries({ queryKey: ["issues"] });
        source?.close();
      });

      source.addEventListener("error", () => {
        setStreamConnected(false);
        source?.close();
        if (!closed) {
          queryClient.invalidateQueries({ queryKey: ["agent-session", sessionId] });
          if (attempts < 5) {
            attempts += 1;
            const delayMs = Math.min(2000 * attempts, 10000);
            reconnectTimer = window.setTimeout(() => {
              if (!closed) connect(true);
            }, delayMs);
          }
        }
      });
    };

    connect();
    return () => {
      closed = true;
      setStreamConnected(false);
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      source?.close();
    };
  }, [sessionId, queryClient, pushNotification]);

  return {
    session: liveSession,
    isLoading: sessionQuery.isLoading && !liveSession,
    error: sessionQuery.error,
    liveTools,
    providerEvents,
    actualProvider,
    actualModel,
    streamConnected,
    refetch: sessionQuery.refetch,
  };
}

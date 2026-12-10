import { apiRequest } from "./apiClient";
import type { AgentSession, DashboardStats, Fix, PullRequestRecord, Scan } from "@/types/api";

export const agentService = {
  listSessions: () => apiRequest<AgentSession[]>("/agents/sessions"),
  getSession: (id: string) => apiRequest<AgentSession>(`/agents/sessions/${id}`),
  createSession: (payload: { repository_id: string; request: string; issue_id?: string }) =>
    apiRequest<AgentSession>("/agents/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cancelSession: (id: string) =>
    apiRequest<{ cancelled: boolean }>(`/agents/sessions/${id}/cancel`, { method: "POST" }),
  resumeSession: (id: string) =>
    apiRequest<AgentSession>(`/agents/sessions/${id}/resume`, { method: "POST" }),
  getDashboardStats: () => apiRequest<DashboardStats>("/dashboard/stats"),
  getHistory: () =>
    apiRequest<{
      scans: Scan[];
      sessions: AgentSession[];
      fixes: Fix[];
      pull_requests: PullRequestRecord[];
    }>("/history"),
};

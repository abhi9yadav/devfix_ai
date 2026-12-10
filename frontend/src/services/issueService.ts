import { apiRequest } from "./apiClient";
import type { Issue } from "@/types/api";

export interface IssueFilters {
  severity?: string;
  category?: string;
  repository_id?: string;
  language?: string;
  status?: string;
  q?: string;
}

export const issueService = {
  list: (filters: IssueFilters = {}) => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => {
      if (v) params.set(k, v);
    });
    const qs = params.toString();
    return apiRequest<Issue[]>(`/issues${qs ? `?${qs}` : ""}`);
  },
  get: (id: string) => apiRequest<Issue>(`/issues/${id}`),
  updateStatus: (id: string, status: Issue["status"]) =>
    apiRequest<Issue>(`/issues/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  generateFix: (id: string, instructions?: string) =>
    apiRequest<{ session_id: string }>(`/issues/${id}/fix`, {
      method: "POST",
      body: JSON.stringify({ instructions }),
    }),
};

import { apiRequest } from "./apiClient";
import type { Fix, PullRequestRecord } from "@/types/api";

export const fixService = {
  get: (id: string) => apiRequest<Fix>(`/fixes/${id}`),
  validate: (id: string) => apiRequest<Fix>(`/fixes/${id}/validate`, { method: "POST" }),
  approve: (id: string) => apiRequest<Fix>(`/fixes/${id}/approve`, { method: "POST" }),
  reject: (id: string) => apiRequest<Fix>(`/fixes/${id}/reject`, { method: "POST" }),
  revise: (id: string, feedback: string) =>
    apiRequest<{ session_id: string }>(`/fixes/${id}/revise`, {
      method: "POST",
      body: JSON.stringify({ feedback }),
    }),
  createPullRequest: (id: string, payload?: { title?: string; body?: string }) =>
    apiRequest<PullRequestRecord>(`/fixes/${id}/pull-request`, {
      method: "POST",
      body: payload ? JSON.stringify(payload) : undefined,
    }),
  listPullRequests: (repositoryId?: string) =>
    apiRequest<PullRequestRecord[]>(
      `/pull-requests${repositoryId ? `?repository_id=${encodeURIComponent(repositoryId)}` : ""}`
    ),
};

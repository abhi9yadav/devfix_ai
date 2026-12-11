import { apiRequest } from "@/services/apiClient";
import type { DemoSessionStatus, PullRequestRecord, RepoTreeNode, Repository } from "@/types/api";

export const demoService = {
  initialize: () =>
    apiRequest<DemoSessionStatus>("/demo/initialize", {
      method: "POST",
    }),

  getSession: () => apiRequest<DemoSessionStatus>("/demo/session"),

  reset: () =>
    apiRequest<DemoSessionStatus>("/demo/reset", {
      method: "POST",
    }),

  getRepository: () =>
    apiRequest<{ repository: Repository; tree: RepoTreeNode[] }>("/demo/repository"),

  getExampleFix: () =>
    apiRequest<{
      fix_id: string;
      issue_id: string;
      session_id: string;
      repository_id: string;
      source_mode: string;
    }>("/demo/example-fix", {
      method: "POST",
    }),

  createDemoPullRequest: (
    fixId: string,
    payload?: { title?: string; body?: string }
  ) =>
    apiRequest<PullRequestRecord>("/demo/pull-requests", {
      method: "POST",
      body: JSON.stringify({
        fix_id: fixId,
        title: payload?.title,
        body: payload?.body,
      }),
    }),
};

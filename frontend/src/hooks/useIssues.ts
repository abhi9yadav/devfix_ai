import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { issueService, type IssueFilters } from "@/services/issueService";
import type { Issue } from "@/types/api";

export function useIssues(filters: IssueFilters = {}) {
  return useQuery({
    queryKey: ["issues", filters],
    queryFn: () => issueService.list(filters),
  });
}

export function useUpdateIssueStatus() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: Issue["status"] }) =>
      issueService.updateStatus(id, status),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["issues"] });
      qc.invalidateQueries({ queryKey: ["repository-issues"] });
      toast.success("Issue status updated");
    },
    onError: (err) => {
      toast.error(err instanceof Error ? err.message : "Failed to update issue");
    },
  });
}

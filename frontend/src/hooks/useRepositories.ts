import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { repositoryService } from "@/services/repositoryService";

export function useRepositories() {
  return useQuery({
    queryKey: ["repositories"],
    queryFn: repositoryService.list,
  });
}

export function useRepository(repoId?: string) {
  return useQuery({
    queryKey: ["repository", repoId],
    queryFn: () => repositoryService.get(repoId!),
    enabled: Boolean(repoId),
  });
}

export function useGitHubStatus() {
  return useQuery({
    queryKey: ["github-connection"],
    queryFn: repositoryService.getGitHubStatus,
  });
}

export function useDisconnectRepository() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: repositoryService.remove,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["repositories"] });
      qc.invalidateQueries({ queryKey: ["dashboard-stats"] });
      toast.success("Repository disconnected");
    },
    onError: (err) => {
      toast.error(err instanceof Error ? err.message : "Failed to disconnect repository");
    },
  });
}

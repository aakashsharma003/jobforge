import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useToast } from "../components/ui";
import { api, put } from "./api";
import type { Account, Connections, Failures, MeResponse, Onboarding, Answer, Application, Job, JobDetail, Overview, ProfileData, Question, Settings } from "./types";

export const useOverview = () => useQuery({ queryKey: ["overview"], queryFn: () => api<Overview>("/api/overview"),
  refetchInterval: 15000 });

export interface JobQuery { status?: string; q?: string; source?: string; min_score?: number; sort?: string;
  limit?: number; offset?: number }

export function useJobs(params: JobQuery) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => v !== undefined && v !== "" && qs.set(k, String(v)));
  return useQuery({ queryKey: ["jobs", params], queryFn: () =>
    api<{ items: Job[]; total: number; sources: string[] }>(`/api/jobs?${qs}`), placeholderData: (p) => p });
}

export const useJob = (id: string | null) => useQuery({ queryKey: ["job", id], enabled: !!id,
  queryFn: () => api<JobDetail>(`/api/jobs/${id}`) });
export const useQuestions = () => useQuery({ queryKey: ["questions"], queryFn: () => api<Question[]>("/api/questions") });
export const useAnswers = () => useQuery({ queryKey: ["answers"], queryFn: () => api<Answer[]>("/api/answers") });
export const useProfile = () => useQuery({ queryKey: ["profile"], queryFn: () => api<ProfileData>("/api/profile") });
export const useAccounts = () => useQuery({ queryKey: ["accounts"], queryFn: () => api<Account[]>("/api/accounts") });
export const useHistory = () => useQuery({ queryKey: ["history"], queryFn: () => api<Application[]>("/api/history?limit=300") });
export const useConnections = () => useQuery({ queryKey: ["connections"], refetchInterval: 20000,
  queryFn: () => api<Connections>("/api/connections") });
export const useMe = () => useQuery({ queryKey: ["me"], queryFn: () => api<MeResponse>("/api/me"), retry: false });
export const useOnboarding = () => useQuery({ queryKey: ["onboarding"], queryFn: () => api<Onboarding>("/api/onboarding") });
export const useSystem = () => useQuery({ queryKey: ["system"], queryFn: () =>
  api<{ os: string; browser: { chrome: boolean; chrome_path: string; chromium: boolean } }>("/api/system") });
export const useFailures = () => useQuery({ queryKey: ["failures"], queryFn: () => api<Failures>("/api/failures"),
  refetchInterval: 15000 });
export const useSettings = () => useQuery({ queryKey: ["settings"], queryFn: () => api<Settings>("/api/settings") });

/** A call that changes something: errors become a toast, success refreshes every screen. */
export function useAction<A, R>(fn: (a: A) => Promise<R>, done?: string | ((r: R) => string | undefined)) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => {
      qc.invalidateQueries();
      const msg = typeof done === "function" ? done(r) : done;
      if (msg) toast(msg, "ok");
    },
    onError: (e: Error) => toast(e.message, "bad"),
  });
}

/** Switch applying on one platform on or off (stored as the list of platforms that are off). */
export function usePlatformSwitch() {
  const { data } = useSettings();
  const toast = useToast();
  const off = data?.settings.skip_platforms ?? [];
  const action = useAction(
    ({ name, on }: { name: string; on: boolean }) =>
      put("/api/settings", { skip_platforms: on ? off.filter((p) => p !== name) : [...new Set([...off, name])] }),
    () => undefined);
  return {
    off,
    ready: !!data,
    set: (name: string, on: boolean) => action.mutate({ name, on }, {
      onSuccess: () => toast(on ? `${name}: JobForge applies here again` : `${name}: switched off, never applied on`, on ? "ok" : "neutral"),
    }),
    busy: action.isPending,
  };
}

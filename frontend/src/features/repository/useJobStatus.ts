import { useEffect, useState } from "react";
import { ApiClientError, JobStatusData, apiClient } from "../../api/client";

export function useJobStatus(jobId: string | null) {
  const [job, setJob] = useState<JobStatusData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      setError(null);
      return;
    }
    let cancelled = false;
    let timer: number | undefined;

    const poll = async () => {
      try {
        const status = await apiClient.job(jobId);
        if (cancelled) return;
        setJob(status);
        if (status.status === "queued" || status.status === "running") {
          timer = window.setTimeout(poll, 2000);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiClientError ? err.message : "Unable to check job status.");
        }
      }
    };

    void poll();
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [jobId]);

  return { job, error };
}

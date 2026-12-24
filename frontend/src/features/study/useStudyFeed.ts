import { useCallback, useEffect, useRef, useState } from 'react';
import { SessionExpiredError } from '../auth/api';

export function useStudyFeed<T>(
  active: boolean, load: (signal: AbortSignal) => Promise<T>, onSessionExpired: () => void, revision = 0,
  pollInterval: number | null = 12_000,
) {
  const [data, setData] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const currentPoll = useRef<AbortController | null>(null);
  const refresh = useCallback(() => {
    currentPoll.current?.abort();
    setAttempt((value) => value + 1);
  }, []);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    currentPoll.current = controller;
    let timer: number | undefined;

    async function poll() {
      try {
        const next = await load(controller.signal);
        if (!controller.signal.aborted) {
          setData(next);
          setFailed(false);
        }
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof SessionExpiredError) {
          onSessionExpired();
          return;
        }
        setFailed(true);
      }
      if (!controller.signal.aborted && pollInterval !== null) timer = window.setTimeout(() => void poll(), pollInterval);
    }

    void poll();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      currentPoll.current = null;
    };
  }, [active, attempt, load, onSessionExpired, pollInterval, revision]);

  return { data, failed, refresh, setData };
}

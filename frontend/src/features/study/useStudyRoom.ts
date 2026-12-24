import { useCallback, useEffect } from 'react';
import { loadStudyRoom, type RoomTimer } from './api';
import { useStudyFeed } from './useStudyFeed';

type Options = {
  roomId: string | null;
  offset: number;
  active: boolean;
  accessToken: string;
  onSessionExpired: () => void;
};

export function useStudyRoom({ roomId, offset, active, accessToken, onSessionExpired }: Options) {
  const load = useCallback(async (signal: AbortSignal) => {
    if (roomId === null) return null;
    const requestedAt = performance.now();
    const detail = await loadStudyRoom(roomId, offset, accessToken, signal);
    // Estimate when the server sampled its clock using the midpoint of the request.
    const sampledAt = (requestedAt + performance.now()) / 2;
    return { offset, detail, sampledAt };
  }, [roomId, offset, accessToken]);

  const { data, failed, refresh, setData } = useStudyFeed(active && roomId !== null, load, onSessionExpired);
  const reading = !failed && data?.detail.id === roomId ? data : null;
  const memberPage = reading?.offset === offset ? reading.detail : null;

  useEffect(() => {
    if (!active || roomId === null) return;
    function refreshWhenVisible() {
      if (!document.hidden) refresh();
    }
    document.addEventListener('visibilitychange', refreshWhenVisible);
    return () => document.removeEventListener('visibilitychange', refreshWhenVisible);
  }, [active, roomId, refresh]);

  function showStartedTimer(timer: RoomTimer) {
    refresh();
    setData((current) => current?.detail.id === roomId ? { ...current, detail: { ...current.detail, timer } } : current);
  }

  return { reading, memberPage, failed, refresh, showStartedTimer };
}

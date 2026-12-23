import { useEffect, useRef, useState } from 'react';
import { SessionExpiredError } from '../auth/api';
import { startStudyRoomTimer, type RoomDetail, type RoomTimer } from './api';

type Props = {
  active: boolean;
  reading: { detail: Pick<RoomDetail, 'timer' | 'server_time'>; sampledAt: number } | null;
  roomId: string;
  canStart: boolean;
  accessToken: string;
  onStarted: (timer: RoomTimer) => void;
  onOpenSession?: () => void;
  onSessionExpired: () => void;
};

function formatTime(seconds: number) {
  const minutes = Math.floor(seconds / 60).toString().padStart(2, '0');
  return `${minutes}:${(seconds % 60).toString().padStart(2, '0')}`;
}

export function StudyRoomTimer({
  active, reading, roomId, canStart, accessToken, onStarted, onOpenSession, onSessionExpired,
}: Props) {
  const [now, setNow] = useState(() => performance.now());
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState(false);
  const request = useRef<AbortController | null>(null);

  const timer = reading?.detail.timer;
  let remaining: number | null = null;
  if (reading && timer) {
    const deadline = Date.parse(timer.ends_at);
    const serverTime = Date.parse(reading.detail.server_time) + Math.max(0, now - reading.sampledAt);
    const duration = deadline - Date.parse(timer.started_at);
    remaining = Math.max(0, Math.ceil(Math.min(deadline - serverTime, duration) / 1000));
  }
  const running = remaining !== null && remaining > 0;

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (!active || !running) return;
    const tick = () => setNow(performance.now());
    tick();
    const interval = window.setInterval(tick, 250);
    return () => window.clearInterval(interval);
  }, [active, running]);
  useEffect(() => {
    if (running) setError(false);
  }, [running]);

  async function start() {
    if (!canStart || running || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setStarting(true);
    setError(false);

    try {
      const started = await startStudyRoomTimer(roomId, accessToken, controller.signal);
      if (!controller.signal.aborted) {
        setNow(performance.now());
        onStarted(started);
      }
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof SessionExpiredError) onSessionExpired();
      else setError(true);
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setStarting(false);
    }
  }

  if (!reading) return null;

  return (
    <section className="reader-session study-timer" aria-labelledby="study-timer-heading">
      <div>
        <h2 id="study-timer-heading">Shared timer</h2>
        {remaining !== null && (
          <time role="timer" aria-label="Time remaining" dateTime={`PT${remaining}S`}>{formatTime(remaining)}</time>
        )}
        <p className="study-timer-status" role="status">
          {remaining === 0 ? 'Round complete' : remaining === null && !canStart ? 'Waiting for the host' : ''}
        </p>
      </div>
      {(canStart || onOpenSession) && (
        <div className="study-actions">
          {canStart && (
            <button type="button" aria-disabled={starting || running} onClick={() => void start()}>
              {starting ? 'Starting…' : 'Start timer'}
            </button>
          )}
          {onOpenSession && <button type="button" onClick={onOpenSession}>View session</button>}
        </div>
      )}
      {error && <p className="study-timer-error" role="alert">Could not start the timer. Try again.</p>}
    </section>
  );
}

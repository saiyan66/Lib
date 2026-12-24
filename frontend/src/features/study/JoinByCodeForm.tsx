import { useEffect, useRef, useState, type FormEvent } from 'react';
import { SessionExpiredError } from '../auth/api';
import { joinRoomByCode, StudyRoomNotFound, type RoomSummary } from './api';

type Props = {
  accessToken: string;
  onRequest: () => void;
  onOpenRoom: (room: RoomSummary) => void;
  onSessionExpired: () => void;
};

export function JoinByCodeForm({ accessToken, onRequest, onOpenRoom, onSessionExpired }: Props) {
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (request.current) return;
    const value = code.trim();
    setError('');
    setMessage('');
    if (!/^[A-Za-z0-9_-]{22}$/.test(value)) {
      setError('Enter the room code shared by the host.');
      return;
    }

    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    try {
      const room = await joinRoomByCode(value, accessToken, controller.signal);
      if (controller.signal.aborted) return;
      if (room.access === 'host' || room.access === 'member') onOpenRoom(room);
      else if (room.access === 'declined') setMessage(`Your request to join ${room.name} was declined.`);
      else {
        setMessage(`Your request to join ${room.name} is pending.`);
        onRequest();
      }
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof SessionExpiredError) onSessionExpired();
      else if (failure instanceof StudyRoomNotFound) setError('No open public room matches that code.');
      else setError('Could not send your request. Try again.');
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <section className="study-card study-sharing" aria-labelledby="room-code-join-heading">
      <h2 id="room-code-join-heading">Join with a code</h2>
      <form className="study-form" onSubmit={submit} aria-busy={busy}>
        <label htmlFor="room-code-entry">Room code</label>
        <div className="study-inline-form">
          <input id="room-code-entry" value={code} onChange={(event) => setCode(event.target.value)} autoCapitalize="none" autoComplete="off" spellCheck={false} required readOnly={busy} />
          <button type="submit" aria-disabled={busy}>Request to join</button>
        </div>
        {error && <p className="study-error" role="alert">{error}</p>}
        <p className="study-feedback" role="status">{message}</p>
      </form>
    </section>
  );
}

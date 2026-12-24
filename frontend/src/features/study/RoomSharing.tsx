import { useEffect, useRef, useState, type FormEvent } from 'react';
import { SessionExpiredError } from '../auth/api';
import { sendRoomInvitation, StudyRoomNotFound, StudyRoomRequestConflict } from './api';

type InviteProps = {
  roomId: string;
  accessToken: string;
  onSessionExpired: () => void;
};

export function PrivateRoomInvite({ roomId, accessToken, onSessionExpired }: InviteProps) {
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await sendRoomInvitation(roomId, email.trim(), accessToken, controller.signal);
      if (!controller.signal.aborted) {
        setMessage('Invitation sent to their Libby notifications.');
        setEmail('');
      }
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof SessionExpiredError) onSessionExpired();
      else if (failure instanceof StudyRoomNotFound) setError('Could not find that private room or an active Libby account with that email.');
      else if (failure instanceof StudyRoomRequestConflict) setError('This reader is already a member or has already responded.');
      else setError('Could not send the invitation. Check the email and try again.');
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <section className="study-card study-sharing" aria-labelledby="invite-reader-heading">
      <h2 id="invite-reader-heading">Invite a reader</h2>
      <form className="study-form" onSubmit={send} aria-busy={busy}>
        <label htmlFor="invited-reader-email">Libby account email</label>
        <div className="study-inline-form">
          <input id="invited-reader-email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="off" maxLength={320} required readOnly={busy} />
          <button type="submit" aria-disabled={busy}>Send invitation</button>
        </div>
        {error && <p className="study-error" role="alert">{error}</p>}
        <p className="study-feedback" role="status">{message}</p>
      </form>
    </section>
  );
}

export function PublicRoomCode({ code }: { code: string }) {
  const [message, setMessage] = useState('');

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setMessage('Room code copied.');
    } catch {
      setMessage('Select the room code and copy it.');
    }
  }

  return (
    <section className="study-card study-sharing" aria-labelledby="share-room-code-heading">
      <h2 id="share-room-code-heading">Share room code</h2>
      <p>Readers can use this code to request access while the room is open.</p>
      <div className="study-form">
        <div className="study-inline-form">
          <input aria-label="Shareable room code" className="study-room-code" value={code} readOnly onFocus={(event) => event.currentTarget.select()} />
          <button type="button" onClick={() => void copy()}>Copy code</button>
        </div>
        <p className="study-feedback" role="status">{message}</p>
      </div>
    </section>
  );
}

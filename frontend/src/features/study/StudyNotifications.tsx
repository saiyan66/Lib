import { useCallback, useEffect, useRef, useState } from 'react';
import { SessionExpiredError } from '../auth/api';
import {
  INVITATION_PAGE_SIZE, loadRoomInvitations, respondToRoomInvitation,
  type InvitationDecision, type RoomInvitation, type RoomMetadata,
} from './api';
import { useStudyFeed } from './useStudyFeed';

type Props = {
  accessToken: string;
  onAccepted: (room: RoomMetadata) => void;
  onSessionExpired: () => void;
};

export function StudyNotifications({ accessToken, onAccepted, onSessionExpired }: Props) {
  const [open, setOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const area = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const request = useRef<AbortController | null>(null);
  const load = useCallback((signal: AbortSignal) => loadRoomInvitations(offset, accessToken, signal), [offset, accessToken]);
  const { data, failed, refresh, setData } = useStudyFeed(open, load, onSessionExpired, 0, null);
  const nextOffset = data?.next_offset ?? null;

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (!open) return;
    function dismiss(event: PointerEvent) {
      if (event.target instanceof Node && !area.current?.contains(event.target)) setOpen(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== 'Escape') return;
      setOpen(false);
      button.current?.focus();
    }
    document.addEventListener('pointerdown', dismiss);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', dismiss);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  function toggle() {
    if (!open) {
      setOffset(0);
      setData(null);
      setError('');
      setMessage('');
    }
    setOpen(!open);
  }

  async function respond(invitation: RoomInvitation, decision: InvitationDecision) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await respondToRoomInvitation(invitation.id, decision, accessToken, controller.signal);
      if (controller.signal.aborted) return;
      if (decision === 'accepted') {
        onAccepted(invitation.room);
        setOpen(false);
      } else {
        setMessage('Invitation declined.');
        setData((current) => current && ({ ...current, items: current.items.filter((item) => item.id !== invitation.id) }));
        setOffset(0);
        refresh();
      }
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof SessionExpiredError) onSessionExpired();
      else {
        setError('Could not update the invitation. Refresh and try again.');
        refresh();
      }
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function pageTo(next: number) {
    setData(null);
    setOffset(next);
  }

  return (
    <div className="study-notifications" ref={area}>
      <button
        type="button"
        className="study-notification-toggle"
        ref={button}
        aria-label="Notifications"
        aria-expanded={open}
        aria-controls="study-notification-inbox"
        title="Notifications"
        onClick={toggle}
      >
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false">
          <path d="M12 2C10 2 8.5 3.5 8.5 5.5V7C6.5 7.5 5 9 5 11V16L3 18V19H21V18L19 16V11C19 9 17.5 7.5 15.5 7V5.5C15.5 3.5 14 2 12 2Z" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M10 20C10 21.1 10.9 22 12 22C13.1 22 14 21.1 14 20" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
        </svg>
      </button>
      <section id="study-notification-inbox" className="study-card study-notification-inbox" aria-labelledby="study-inbox-heading" hidden={!open}>
        <div className="study-directory-header">
          <h2 id="study-inbox-heading">Room invitations</h2>
          <button type="button" className="study-secondary" onClick={refresh}>Refresh</button>
        </div>
        {failed && <p className="study-error" role="alert">Could not load invitations. Refresh to try again.</p>}
        {error && <p className="study-error" role="alert">{error}</p>}
        <p className="study-feedback" role="status">{message}</p>
        {!data && !failed && <p role="status">Loading invitations…</p>}
        {data?.items.length === 0 && <p>No pending invitations.</p>}
        {!!data?.items.length && (
          <ul className="study-list" aria-busy={busy}>
            {data.items.map((invitation) => (
              <li key={invitation.id} className="study-room-item">
                <div className="study-room-name">
                  <h3>{invitation.room.name}</h3>
                  <p>Invited by {invitation.host_name}</p>
                  {invitation.room.description && <p className="study-room-description">{invitation.room.description}</p>}
                </div>
                <div className="study-actions">
                  <button type="button" aria-disabled={busy} onClick={() => void respond(invitation, 'accepted')}>Accept and open</button>
                  <button type="button" className="study-secondary" aria-disabled={busy} onClick={() => void respond(invitation, 'declined')}>Decline</button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {(offset > 0 || nextOffset !== null) && (
          <div className="study-actions study-pagination">
            <button type="button" className="study-secondary" disabled={busy || offset === 0} onClick={() => pageTo(Math.max(0, offset - INVITATION_PAGE_SIZE))}>Previous</button>
            <button type="button" className="study-secondary" disabled={busy || nextOffset === null} onClick={() => { if (nextOffset !== null) pageTo(nextOffset); }}>More invitations</button>
          </div>
        )}
      </section>
    </div>
  );
}

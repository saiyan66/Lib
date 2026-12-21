import { useCallback, useEffect, useRef, useState } from 'react';
import { SessionExpiredError } from '../auth/api';
import { decideJoinRequest, loadJoinRequests, REQUEST_PAGE_SIZE, StudyRoomRequestConflict, type JoinDecision } from './api';
import { useStudyFeed } from './useStudyFeed';

type Props = {
  active: boolean;
  roomId: string;
  accessToken: string;
  onSessionExpired: () => void;
};

export function JoinRequests({ active, roomId, accessToken, onSessionExpired }: Props) {
  const [offset, setOffset] = useState(0);
  const load = useCallback((signal: AbortSignal) => loadJoinRequests(roomId, offset, accessToken, signal), [roomId, offset, accessToken]);
  const { data, failed, refresh, setData } = useStudyFeed(active, load, onSessionExpired);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  async function decide(userId: string, decision: JoinDecision) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      await decideJoinRequest(roomId, userId, decision, accessToken, controller.signal);
      if (controller.signal.aborted) return;
      setData((current) => current && ({ ...current, items: current.items.filter((item) => item.user_id !== userId) }));
      setMessage(decision === 'approved' ? 'Request approved.' : 'Request declined.');
      refresh();
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof SessionExpiredError) onSessionExpired();
      else {
        setError(failure instanceof StudyRoomRequestConflict ? 'This request changed. The list has been refreshed.' : 'Could not save the decision. Try again.');
        refresh();
      }
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  const pending = data?.items;
  const nextOffset = data?.next_offset ?? null;
  return (
    <section className="study-requests" aria-label="Pending join requests">
      <h4>Pending requests</h4>
      {failed && <p className="study-error" role="alert">Could not load requests. <button type="button" onClick={refresh}>Try again</button></p>}
      {error && <p className="study-error" role="alert">{error}</p>}
      <p role="status" className="study-feedback">{message}</p>
      {!data && !failed && <p role="status">Loading requests…</p>}
      {pending?.length === 0 && !failed && <p>No requests waiting.</p>}
      {!!pending?.length && (
        <ul className="study-list">
          {pending.map((item) => (
            <li className="study-request" key={item.user_id}>
              <div className="study-requester">
                <span>{item.requester_name}</span>
                <small title={item.user_id}>ID {item.user_id.slice(0, 8)}</small>
              </div>
              <div className="study-actions">
                <button type="button" aria-label={`Approve request from ${item.requester_name}, ID ${item.user_id}`} aria-disabled={busy} onClick={() => void decide(item.user_id, 'approved')}>Approve</button>
                <button type="button" className="study-secondary" aria-label={`Decline request from ${item.requester_name}, ID ${item.user_id}`} aria-disabled={busy} onClick={() => void decide(item.user_id, 'declined')}>Decline</button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {(offset > 0 || nextOffset !== null) && (
        <div className="study-actions study-pagination">
          <button type="button" className="study-secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - REQUEST_PAGE_SIZE))}>Previous requests</button>
          <button type="button" className="study-secondary" disabled={nextOffset === null} onClick={() => { if (nextOffset !== null) setOffset(nextOffset); }}>More requests</button>
        </div>
      )}
    </section>
  );
}

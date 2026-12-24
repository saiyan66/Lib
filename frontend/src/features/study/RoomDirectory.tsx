import { useCallback, useEffect, useRef, useState } from 'react';
import { SessionExpiredError } from '../auth/api';
import { loadStudyRooms, ROOM_PAGE_SIZE, sendJoinRequest, setRoomAvailability, type RoomSummary } from './api';
import { JoinRequests } from './JoinRequests';
import { useStudyFeed } from './useStudyFeed';

type Props = {
  active: boolean;
  accessToken: string;
  onOpenRoom: (room: RoomSummary) => void;
  onSessionExpired: () => void;
  revision: number;
};

const accessLabel = {
  available: 'Open to requests',
  host: 'You host this room',
  member: 'Member',
  pending: 'Request pending',
  declined: 'Request declined',
} as const;

export function RoomDirectory({ active, accessToken, onOpenRoom, onSessionExpired, revision }: Props) {
  const [offset, setOffset] = useState(0);
  const [expandedRoom, setExpandedRoom] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const request = useRef<AbortController | null>(null);
  const load = useCallback((signal: AbortSignal) => loadStudyRooms(offset, accessToken, signal), [offset, accessToken]);
  const { data, failed, refresh, setData } = useStudyFeed(active, load, onSessionExpired, revision);
  const nextOffset = data?.next_offset ?? null;

  useEffect(() => () => request.current?.abort(), []);

  async function changeRoom(room: RoomSummary, action: 'request' | 'availability') {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError(null);

    try {
      const changes = action === 'request'
        ? await sendJoinRequest(room.id, accessToken, controller.signal)
        : await setRoomAvailability(room.id, !room.is_open, accessToken, controller.signal);
      if (!controller.signal.aborted) {
        setData((current) => current && ({
          ...current,
          items: current.items.map((item) => item.id === room.id ? { ...item, ...changes } : item),
        }));
      }
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof SessionExpiredError) onSessionExpired();
      else setError(action === 'request' ? 'Could not request to join this room. Check the room and try again.' : 'Could not update the room. Try again.');
    } finally {
      request.current = null;
      if (!controller.signal.aborted) {
        refresh();
        setBusy(false);
      }
    }
  }

  return (
    <section className="study-card study-directory" aria-labelledby="study-directory-heading">
      <div className="study-directory-header">
        <h2 id="study-directory-heading">Study rooms</h2>
        <button type="button" className="study-secondary" onClick={refresh}>Refresh rooms</button>
      </div>
      {failed && <p className="study-error" role="alert">Could not load the rooms. Refresh to try again.</p>}
      {error && <p className="study-error" role="alert">{error}</p>}
      {!data && !failed && <p role="status">Loading rooms…</p>}
      {data?.items.length === 0 && !failed && <p>No study rooms are open yet.</p>}
      {!!data?.items.length && (
        <ul className="study-list">
          {data.items.map((room) => (
            <li key={room.id} className="study-room-item">
              <div className="study-room-summary">
                <div className="study-room-name">
                  <h3>{room.name}</h3>
                  <p aria-live="polite">
                    {room.visibility === 'private' ? 'Private room' : room.is_open ? accessLabel[room.access] : 'Closed to new requests'}
                  </p>
                  {room.description && <p className="study-room-description">{room.description}</p>}
                </div>
                <div className="study-actions">
                  {(room.access === 'host' || room.access === 'member') && (
                    <button type="button" onClick={() => onOpenRoom(room)}>Open room</button>
                  )}
                  {room.access === 'available' && (
                    <button type="button" aria-disabled={busy} onClick={() => void changeRoom(room, 'request')}>Request to join</button>
                  )}
                  {room.access === 'host' && room.visibility === 'public' && (
                    <>
                      <button
                        type="button"
                        className="study-secondary"
                        aria-expanded={expandedRoom === room.id}
                        onClick={() => setExpandedRoom((previous) => previous === room.id ? null : room.id)}
                      >
                        Review requests
                      </button>
                      <button type="button" className="study-secondary" aria-disabled={busy} onClick={() => void changeRoom(room, 'availability')}>
                        {room.is_open ? 'Close room' : 'Reopen room'}
                      </button>
                    </>
                  )}
                </div>
              </div>
              {expandedRoom === room.id && room.access === 'host' && room.visibility === 'public' && (
                <JoinRequests active={active} roomId={room.id} accessToken={accessToken} onSessionExpired={onSessionExpired} />
              )}
            </li>
          ))}
        </ul>
      )}
      {(offset > 0 || nextOffset !== null) && (
        <div className="study-actions study-pagination">
          <button type="button" className="study-secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - ROOM_PAGE_SIZE))}>Previous rooms</button>
          <button type="button" className="study-secondary" disabled={nextOffset === null} onClick={() => { if (nextOffset !== null) setOffset(nextOffset); }}>More rooms</button>
        </div>
      )}
    </section>
  );
}

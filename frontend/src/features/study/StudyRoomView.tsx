import { useCallback, useState, type Ref } from 'react';
import { loadStudyRoom, MEMBER_PAGE_SIZE, type StudyRoom } from './api';
import { useStudyFeed } from './useStudyFeed';

type Props = {
  active: boolean;
  room: Pick<StudyRoom, 'id' | 'name'>;
  accessToken: string;
  headingRef: Ref<HTMLHeadingElement>;
  onBack: () => void;
  onSessionExpired: () => void;
};

export function StudyRoomView({ active, room, accessToken, headingRef, onBack, onSessionExpired }: Props) {
  const [offset, setOffset] = useState(0);
  const load = useCallback(async (signal: AbortSignal) => ({
    offset,
    detail: await loadStudyRoom(room.id, offset, accessToken, signal),
  }), [room.id, offset, accessToken]);
  const { data, failed, refresh } = useStudyFeed(active, load, onSessionExpired);
  const detail = !failed && data?.offset === offset ? data.detail : null;
  const nextOffset = detail?.next_offset ?? null;

  return (
    <div hidden={!active}>
      <div className="reader-intro study-room-intro">
        <button type="button" className="study-back" onClick={onBack}>Back to rooms</button>
        <h1 ref={headingRef} tabIndex={-1}>{detail?.name ?? room.name}</h1>
        {detail?.is_open === false && <p>Closed to new requests</p>}
      </div>

      <section className="study-card" aria-labelledby="study-members-heading">
        <h2 id="study-members-heading">Members</h2>
        {failed && (
          <>
            <p className="study-error" role="alert">Could not load this room.</p>
            <button type="button" className="study-secondary" onClick={refresh}>Try again</button>
          </>
        )}
        {!detail && !failed && <p role="status">Loading members…</p>}
        {detail && (
          detail.members.length ? (
            <ul className="study-list">
              {detail.members.map((member) => (
                <li key={member.user_id} className="study-member">
                  <span>{member.display_name}</span>
                  {member.is_host && <small>Host</small>}
                </li>
              ))}
            </ul>
          ) : <p>No members on this page.</p>
        )}
        {(offset > 0 || nextOffset !== null) && (
          <div className="study-actions study-pagination">
            <button type="button" className="study-secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - MEMBER_PAGE_SIZE))}>Previous members</button>
            <button type="button" className="study-secondary" disabled={nextOffset === null} onClick={() => { if (nextOffset !== null) setOffset(nextOffset); }}>More members</button>
          </div>
        )}
      </section>
    </div>
  );
}

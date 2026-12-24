import { MEMBER_PAGE_SIZE, type RoomDetail } from './api';

type Props = {
  roomName: string | null;
  viewerId: string;
  memberPage: RoomDetail | null;
  offset: number;
  failed: boolean;
  onPage: (offset: number) => void;
  onRefresh: () => void;
};

export function AtTheTable({ roomName, viewerId, memberPage, offset, failed, onPage, onRefresh }: Props) {
  const nextPage = memberPage?.next_offset ?? null;
  const count = memberPage && offset === 0 && nextPage === null ? memberPage.members.length : null;

  return (
    <aside className="study-card study-table" aria-labelledby="study-table-heading">
      <h2 id="study-table-heading">At the table{count === null ? '' : ` · ${count}`}</h2>
      {!roomName ? (
        <p>Join a study room to see its members here.</p>
      ) : (
        <>
          <p className="study-table-room">{roomName}</p>
          {failed && (
            <>
              <p className="study-error" role="alert">Could not load the room members.</p>
              <button type="button" className="study-secondary" onClick={onRefresh}>Try again</button>
            </>
          )}
          {!memberPage && !failed && <p role="status">Loading members…</p>}
          {memberPage && (
            memberPage.members.length ? (
              <ul className="study-table-list">
                {memberPage.members.map((member) => (
                  <li key={member.user_id} className="study-table-member">
                    <span className="study-table-avatar" aria-hidden="true">{member.display_name.slice(0, 1).toUpperCase()}</span>
                    <div>
                      <span>{member.display_name}</span>
                      {member.is_host && <small>Host</small>}
                      {member.user_id === viewerId && <small>You</small>}
                    </div>
                  </li>
                ))}
              </ul>
            ) : <p>No members on this page.</p>
          )}
          {(offset > 0 || nextPage !== null) && (
            <div className="study-actions study-pagination study-table-pages">
              <button type="button" className="study-secondary" disabled={offset === 0} onClick={() => onPage(Math.max(0, offset - MEMBER_PAGE_SIZE))}>Previous</button>
              <button type="button" className="study-secondary" disabled={nextPage === null} onClick={() => { if (nextPage !== null) onPage(nextPage); }}>More members</button>
            </div>
          )}
        </>
      )}
    </aside>
  );
}

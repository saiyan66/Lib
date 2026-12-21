import { useEffect, useRef, useState, type FormEvent, type RefObject } from 'react';
import { SessionExpiredError } from '../auth/api';
import { createStudyRoom, StudyRoomRequestConflict, type StudyRoom } from './api';
import { RoomDirectory } from './RoomDirectory';
import { StudyRoomView } from './StudyRoomView';
import './study.css';

type Props = {
  active: boolean;
  accessToken: string;
  headingRef: RefObject<HTMLHeadingElement | null>;
  onSessionExpired: () => void;
};

export function StudyRooms({ active, accessToken, headingRef, onSessionExpired }: Props) {
  const [name, setName] = useState('');
  const [room, setRoom] = useState<StudyRoom | null>(null);
  const [openRoom, setOpenRoom] = useState<(Pick<StudyRoom, 'id' | 'name'> & { isHost: boolean }) | null>(null);
  const [roomRevision, setRoomRevision] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const attempt = useRef<{ name: string; key: string } | null>(null);
  const request = useRef<AbortController | null>(null);
  const roomHeading = useRef<HTMLHeadingElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);
  const focusName = useRef(false);

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (!active) return;
    if (openRoom) headingRef.current?.focus();
    else if (room) roomHeading.current?.focus();
    else if (focusName.current) {
      nameInput.current?.focus();
      focusName.current = false;
    } else headingRef.current?.focus();
  }, [active, headingRef, openRoom, room]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (request.current) return;
    const roomName = name.trim();
    if (!roomName) {
      setError('Enter a room name.');
      return;
    }

    if (attempt.current?.name !== roomName) attempt.current = { name: roomName, key: crypto.randomUUID() };
    const controller = new AbortController();
    request.current = controller;
    setError(null);
    setSaving(true);
    try {
      const created = await createStudyRoom(roomName, attempt.current.key, accessToken, controller.signal);
      if (!controller.signal.aborted) {
        setRoom(created);
        setRoomRevision((revision) => revision + 1);
      }
    } catch (submissionError) {
      if (controller.signal.aborted) return;
      if (submissionError instanceof SessionExpiredError) onSessionExpired();
      else if (submissionError instanceof StudyRoomRequestConflict) {
        attempt.current = null;
        setError('The original request used a different room name. Submit again to start a new room.');
      } else setError('Could not create the study room. Try again.');
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setSaving(false);
    }
  }

  function startOver() {
    attempt.current = null;
    focusName.current = true;
    setRoom(null);
    setName('');
    setError(null);
  }

  const showingDirectory = active && openRoom === null;

  return (
    <>
      <div hidden={!showingDirectory}>
        <div className="reader-intro">
          <h1 ref={openRoom ? undefined : headingRef} tabIndex={-1}>Study sessions</h1>
          <p>Find an open room or create your own.</p>
        </div>

        <RoomDirectory
          active={showingDirectory}
          accessToken={accessToken}
          onOpenRoom={({ id, name, access }) => setOpenRoom({ id, name, isHost: access === 'host' })}
          onSessionExpired={onSessionExpired}
          revision={roomRevision}
        />
        <section className="study-card" aria-labelledby="study-room-heading">
          {room ? (
            <>
              <h2 id="study-room-heading" ref={roomHeading} tabIndex={-1}>{room.name}</h2>
              <p>Room created. You’re the host.</p>
              <div className="study-actions">
                <button type="button" onClick={() => setOpenRoom({ id: room.id, name: room.name, isHost: true })}>Open room</button>
                <button type="button" className="study-secondary" onClick={startOver}>Create another room</button>
              </div>
            </>
          ) : (
            <>
              <h2 id="study-room-heading">New study room</h2>
              {error && <p className="study-error" role="alert">{error}</p>}
              <form className="study-form" onSubmit={submit} aria-busy={saving}>
                <label htmlFor="study-room-name">Room name</label>
                <input id="study-room-name" ref={nameInput} value={name} onChange={(event) => setName(event.target.value)} maxLength={80} required readOnly={saving} />
                <button type="submit" aria-disabled={saving}>{saving ? 'Creating room…' : 'Create room'}</button>
              </form>
            </>
          )}
        </section>
      </div>
      {openRoom && (
        <StudyRoomView
          key={openRoom.id}
          active={active}
          room={openRoom}
          canStartTimer={openRoom.isHost}
          accessToken={accessToken}
          headingRef={headingRef}
          onBack={() => setOpenRoom(null)}
          onSessionExpired={onSessionExpired}
        />
      )}
    </>
  );
}

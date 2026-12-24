import { useEffect, useRef, useState, type FormEvent, type RefObject } from 'react';
import { SessionExpiredError } from '../auth/api';
import {
  createStudyRoom, StudyRoomRequestConflict, type CreateRoomDetails, type RoomMetadata, type RoomSummary, type RoomVisibility, type StudyRoom,
} from './api';
import { JoinByCodeForm } from './JoinByCodeForm';
import { RoomDirectory } from './RoomDirectory';
import './study.css';

export type OpenedStudyRoom = RoomMetadata & { isHost: boolean };

type Props = {
  active: boolean;
  accessToken: string;
  headingRef: RefObject<HTMLHeadingElement | null>;
  onOpenRoom: (room: OpenedStudyRoom) => void;
  onSessionExpired: () => void;
};

export function StudyRooms({ active, accessToken, headingRef, onOpenRoom, onSessionExpired }: Props) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [visibility, setVisibility] = useState<RoomVisibility | ''>('');
  const [room, setRoom] = useState<StudyRoom | null>(null);
  const [roomRevision, setRoomRevision] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const attempt = useRef<{ details: CreateRoomDetails; key: string } | null>(null);
  const request = useRef<AbortController | null>(null);
  const roomHeading = useRef<HTMLHeadingElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);
  const focusName = useRef(false);

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (!active) return;
    if (room) roomHeading.current?.focus();
    else if (focusName.current) {
      nameInput.current?.focus();
      focusName.current = false;
    } else headingRef.current?.focus();
  }, [active, headingRef, room]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (request.current) return;
    const roomName = name.trim();
    const roomDescription = description.trim();
    if (!roomName || !roomDescription || !visibility) {
      setError('Enter a room name and description, and choose a visibility.');
      return;
    }

    const details = { name: roomName, description: roomDescription, visibility };
    const previous = attempt.current;
    const key = previous?.details.name === roomName
      && previous.details.description === roomDescription
      && previous.details.visibility === visibility
      ? previous.key : crypto.randomUUID();
    attempt.current = { details, key };
    const controller = new AbortController();
    request.current = controller;
    setError(null);
    setSaving(true);
    try {
      const created = await createStudyRoom(details, key, accessToken, controller.signal);
      if (!controller.signal.aborted) {
        setRoom(created);
        setRoomRevision((revision) => revision + 1);
      }
    } catch (submissionError) {
      if (controller.signal.aborted) return;
      if (submissionError instanceof SessionExpiredError) onSessionExpired();
      else if (submissionError instanceof StudyRoomRequestConflict) {
        attempt.current = null;
        setError('The original request used different room details. Submit again to start a new room.');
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
    setDescription('');
    setVisibility('');
    setError(null);
  }

  function openListedRoom(summary: RoomSummary) {
    onOpenRoom({ ...summary, isHost: summary.access === 'host' });
  }

  return (
    <div hidden={!active}>
      <div className="reader-intro">
        <h1 ref={headingRef} tabIndex={-1}>Study sessions</h1>
        <p>Find an open room or create your own.</p>
      </div>

      <JoinByCodeForm
        accessToken={accessToken}
        onRequest={() => setRoomRevision((revision) => revision + 1)}
        onOpenRoom={openListedRoom}
        onSessionExpired={onSessionExpired}
      />
      <RoomDirectory
        active={active}
        accessToken={accessToken}
        onOpenRoom={openListedRoom}
        onSessionExpired={onSessionExpired}
        revision={roomRevision}
      />
      <section className="study-card" aria-labelledby="study-room-heading">
        {room ? (
          <>
            <h2 id="study-room-heading" ref={roomHeading} tabIndex={-1}>{room.name}</h2>
            <p>Room created. You’re the host.</p>
            <div className="study-actions">
              <button type="button" onClick={() => onOpenRoom({ ...room, isHost: true })}>Open room</button>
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
              <label htmlFor="study-room-description">Room description</label>
              <textarea
                id="study-room-description"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                maxLength={500}
                rows={3}
                required
                readOnly={saving}
              />
              <label htmlFor="study-room-visibility">Room visibility</label>
              <select
                id="study-room-visibility"
                value={visibility}
                onChange={(event) => setVisibility(event.target.value as RoomVisibility | '')}
                aria-describedby="study-visibility-help"
                required
                disabled={saving}
              >
                <option value="" disabled>Choose visibility</option>
                <option value="public">Public</option>
                <option value="private">Private</option>
              </select>
              <p id="study-visibility-help">Readers can find public rooms and ask to join. Private rooms are visible only to members.</p>
              <button type="submit" aria-disabled={saving}>{saving ? 'Creating room…' : 'Create room'}</button>
            </form>
          </>
        )}
      </section>
    </div>
  );
}

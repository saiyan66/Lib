import { useEffect, useRef, useState } from 'react';
import { ManageDocuments } from '../admin/ManageDocuments';
import type { AuthSession } from '../auth/api';
import type { CatalogueDocument } from '../catalogue/api';
import { Catalogue } from '../catalogue/Catalogue';
import { CurrentlyReading } from '../catalogue/CurrentlyReading';
import { AtTheTable } from '../study/AtTheTable';
import { RoomBoard } from '../study/board/RoomBoard';
import { PrivateRoomInvite, PublicRoomCode } from '../study/RoomSharing';
import { StudyNotifications } from '../study/StudyNotifications';
import { StudyRooms, type OpenedStudyRoom } from '../study/StudyRooms';
import { StudyRoomTimer } from '../study/StudyRoomTimer';
import { useStudyRoom } from '../study/useStudyRoom';
import { PdfReader } from './PdfReader';
import './reader.css';

type Props = {
  session: AuthSession;
  onSessionExpired: () => void;
  onSignOut: () => void;
};

type WorkspaceView = 'home' | 'library' | 'study' | 'design' | 'manage' | 'profile';

function greetingForLocalTime() {
  const hour = new Date().getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 18) return 'Good afternoon';
  return 'Good evening';
}

export function ReaderWorkspace({ session, onSessionExpired, onSignOut }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  const adminHeading = useRef<HTMLHeadingElement>(null);
  const studyHeading = useRef<HTMLHeadingElement>(null);
  const [view, setView] = useState<WorkspaceView>('home');
  const [openDocument, setOpenDocument] = useState<CatalogueDocument | null>(null);
  const [openRoom, setOpenRoom] = useState<OpenedStudyRoom | null>(null);
  const [memberOffset, setMemberOffset] = useState(0);
  const [savingPage, setSavingPage] = useState(false);
  const [catalogueRevision, setCatalogueRevision] = useState(0);
  const [greeting, setGreeting] = useState(greetingForLocalTime);
  const isAdmin = session.account.role === 'admin';
  const managing = isAdmin && view === 'manage';
  const studying = view === 'study';
  const onShelf = view === 'home' || view === 'library';
  const showingHome = view === 'home' && openDocument === null;
  const showingProfile = view === 'profile' && openDocument === null;
  const showingRoom = studying && openRoom !== null;
  const showTable = showingHome || showingRoom;
  const roomSession = useStudyRoom({
    roomId: openRoom?.id ?? null, offset: memberOffset, active: showTable,
    accessToken: session.accessToken, onSessionExpired,
  });
  const roomDetail = roomSession.reading?.detail;
  const currentRoom = roomDetail ?? openRoom;
  const roomName = currentRoom?.name ?? null;

  useEffect(() => {
    if (managing) adminHeading.current?.focus();
    else if (!openDocument && (showingRoom || !studying)) heading.current?.focus();
  }, [managing, openDocument, openRoom?.id, showingRoom, studying, view]);
  useEffect(() => {
    const timer = window.setInterval(() => setGreeting(greetingForLocalTime()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const email = session.account.email;

  function navigate(next: WorkspaceView) {
    setView(next);
    setOpenDocument(null);
  }

  function selectRoom(next: OpenedStudyRoom | null) {
    setOpenRoom(next);
    setMemberOffset(0);
  }

  return (
    <div className="reader-workspace">
      <aside className="reader-rail" aria-label="Reader workspace">
        <div className="reader-brand">Libby<span aria-hidden="true">.</span></div>
        <nav className="reader-spaces" aria-label="Workspaces">
          <p>Workspaces</p>
          <button type="button" disabled={savingPage} aria-current={onShelf || studying ? 'page' : undefined} onClick={() => navigate('home')}>Reading room</button>
          <button type="button" className="reader-design-tab" disabled={savingPage} aria-current={view === 'design' ? 'page' : undefined} onClick={() => navigate('design')}>Design</button>
        </nav>
        <button
          type="button"
          className="reader-account"
          aria-label="Profile"
          title="Profile"
          aria-current={view === 'profile' ? 'page' : undefined}
          disabled={savingPage}
          onClick={() => navigate('profile')}
        >
          <span className="reader-avatar" aria-hidden="true">{email.slice(0, 1).toUpperCase()}</span>
          <span className="reader-account-email">{email}</span>
        </button>
      </aside>

      <div className="reader-body">
        <header className="reader-header">
          <nav className="reader-tabs" aria-label="Library navigation">
            <button type="button" disabled={savingPage} aria-current={view === 'home' ? 'page' : undefined} onClick={() => navigate('home')}>Study room</button>
            <button type="button" disabled={savingPage} aria-current={view === 'library' ? 'page' : undefined} onClick={() => navigate('library')}>Library</button>
            <button type="button" disabled={savingPage} aria-current={studying ? 'page' : undefined} onClick={() => navigate('study')}>Study sessions</button>
            {isAdmin && (
              <button type="button" disabled={savingPage} aria-current={managing ? 'page' : undefined} onClick={() => navigate('manage')}>Manage documents</button>
            )}
          </nav>
          <div className="reader-header-actions">
            <StudyNotifications
              accessToken={session.accessToken}
              onSessionExpired={onSessionExpired}
              onAccepted={(room) => {
                selectRoom({ ...room, isHost: false });
                navigate('study');
              }}
            />
            <button type="button" className="reader-sign-out" onClick={onSignOut}>Sign out</button>
          </div>
        </header>

        <main className={`reader-main${showTable ? ' reader-dashboard' : ''}`}>
          <div className="reader-content">
            {showingHome && (
              <div className="reader-intro reader-landing-intro">
                <h1 ref={heading} tabIndex={-1}>{greeting}, {openRoom ? 'welcome to the room' : 'the room feels quiet'}</h1>
                <p>{openRoom ? 'Keep reading or return to your study session.' : 'Pick up a book or find a room to study together.'}</p>
              </div>
            )}
            {showingRoom && (
              <div className="reader-intro study-room-intro">
                <button type="button" className="study-back" onClick={() => selectRoom(null)}>Back to rooms</button>
                <h1 ref={heading} tabIndex={-1}>{roomName}</h1>
                {currentRoom?.description && <p className="study-room-description">{currentRoom.description}</p>}
                {currentRoom?.visibility === 'private' && <p>Private room</p>}
                {roomDetail?.visibility === 'public' && !roomDetail.is_open && <p>Closed to new requests</p>}
              </div>
            )}
            {showTable && (openRoom ? (
              <StudyRoomTimer
                key={openRoom.id}
                active={showTable}
                reading={roomSession.reading}
                roomId={openRoom.id}
                canStart={openRoom.isHost}
                accessToken={session.accessToken}
                onStarted={roomSession.showStartedTimer}
                onOpenSession={showingHome ? () => navigate('study') : undefined}
                onSessionExpired={onSessionExpired}
              />
            ) : (
              <section className="reader-session" aria-labelledby="session-preview-heading">
                <div>
                  <h2 id="session-preview-heading">Study session preview</h2>
                  <time dateTime="PT25M">25:00</time>
                </div>
                <button type="button" onClick={() => navigate('study')}>Browse rooms</button>
              </section>
            ))}
            {showingRoom && (
              <RoomBoard
                key={`board-${openRoom.id}`}
                roomId={openRoom.id}
                accessToken={session.accessToken}
                viewerId={session.account.id}
                onSessionExpired={onSessionExpired}
              />
            )}
            {view === 'library' && !openDocument && (
              <div className="reader-intro">
                <h1 ref={heading} tabIndex={-1}>Library</h1>
              </div>
            )}
            {showingProfile && (
              <div className="reader-intro reader-profile">
                <h1 ref={heading} tabIndex={-1}>Profile</h1>
                <p>{email}</p>
              </div>
            )}
            {(showingHome || showingProfile) && (
              <CurrentlyReading
                key={view}
                accessToken={session.accessToken}
                onSessionExpired={onSessionExpired}
                onOpen={setOpenDocument}
                onViewAll={showingHome ? () => navigate('profile') : undefined}
              />
            )}
            {onShelf && (
              <div hidden={openDocument !== null}>
                <Catalogue key={catalogueRevision} accessToken={session.accessToken} onSessionExpired={onSessionExpired} onOpen={setOpenDocument} />
              </div>
            )}
            {(onShelf || view === 'profile') && openDocument && (
              <PdfReader
                key={openDocument.id}
                item={openDocument}
                accessToken={session.accessToken}
                backLabel={view === 'profile' ? 'Back to profile' : view === 'home' ? 'Back to study room' : 'Back to library'}
                onBack={() => navigate(view)}
                onSessionExpired={onSessionExpired}
                onSavingChange={setSavingPage}
              />
            )}
            {view === 'design' && (
              <>
                <div className="reader-intro">
                  <h1 ref={heading} tabIndex={-1}>Design</h1>
                </div>
                <section className="reader-design-preview" aria-labelledby="sketchpad-heading">
                  <h2 id="sketchpad-heading">Sketchpad</h2>
                  <p>Sketching is planned for this workspace.</p>
                  <button type="button" disabled>New sketch</button>
                </section>
              </>
            )}
            <StudyRooms
              active={studying && !showingRoom}
              accessToken={session.accessToken}
              headingRef={studyHeading}
              onOpenRoom={selectRoom}
              onSessionExpired={onSessionExpired}
            />
            {isAdmin && (
              <ManageDocuments
                accessToken={session.accessToken}
                active={managing}
                headingRef={adminHeading}
                onSessionExpired={onSessionExpired}
                onOpenLibrary={() => navigate('library')}
                onPublished={() => setCatalogueRevision((revision) => revision + 1)}
              />
            )}
          </div>
          {showTable && (
            <div className="reader-room-sidebar">
              <AtTheTable
                roomName={roomName}
                viewerId={session.account.id}
                memberPage={roomSession.memberPage}
                offset={memberOffset}
                failed={roomSession.failed}
                onPage={setMemberOffset}
                onRefresh={roomSession.refresh}
              />
              {showingRoom && openRoom.isHost && roomDetail?.visibility === 'private' && (
                <PrivateRoomInvite key={openRoom.id} roomId={openRoom.id} accessToken={session.accessToken} onSessionExpired={onSessionExpired} />
              )}
              {showingRoom && roomDetail?.join_code && <PublicRoomCode key={openRoom.id} code={roomDetail.join_code} />}
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

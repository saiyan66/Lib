import { withDeadline } from '../../shared/withDeadline';
import { SessionExpiredError } from '../auth/api';

export type RoomVisibility = 'public' | 'private';
export type RoomMetadata = { id: string; name: string; description: string | null; visibility: RoomVisibility };
export type CreateRoomDetails = { name: string; description: string; visibility: RoomVisibility };
export type StudyRoom = RoomMetadata & { created_at: string };
export type RoomAccess = 'available' | 'host' | 'member' | 'pending' | 'declined';
export type RoomSummary = RoomMetadata & { is_open: boolean; access: RoomAccess };
export type RoomPage = { items: RoomSummary[]; next_offset: number | null };
export type RoomMember = { user_id: string; display_name: string; is_host: boolean };
export type RoomTimer = { started_at: string; ends_at: string };
export type RoomDetail = RoomMetadata & {
  is_open: boolean;
  join_code: string | null;
  members: RoomMember[];
  next_offset: number | null;
  timer: RoomTimer | null;
  server_time: string;
};
export type JoinRequest = { user_id: string; requester_name: string; requested_at: string };
export type JoinRequestPage = { items: JoinRequest[]; next_offset: number | null };
export type JoinDecision = 'approved' | 'declined';
export type InvitationDecision = 'accepted' | 'declined';
export type RoomInvitation = { id: string; room: RoomMetadata; host_name: string; sent_at: string };
export type InvitationPage = { items: RoomInvitation[]; next_offset: number | null };
export class StudyRoomRequestConflict extends Error {}
export class StudyRoomNotFound extends Error {}

export const ROOM_PAGE_SIZE = 20;
export const REQUEST_PAGE_SIZE = 20;
export const MEMBER_PAGE_SIZE = 20;
export const INVITATION_PAGE_SIZE = 20;
const roomsPath = '/api/v1/study-rooms';
const invitationsPath = '/api/v1/study-room-invitations';

export function studyRequest<Result>(path: string, accessToken: string, abort: AbortSignal, options: RequestInit = {}): Promise<Result> {
  return withDeadline(abort, 10_000, async (signal) => {
    const headers = new Headers(options.headers);
    headers.set('Authorization', `Bearer ${accessToken}`);
    if (options.body) headers.set('Content-Type', 'application/json');
    const response = await fetch(path, {
      ...options,
      headers,
      cache: 'no-store',
      signal,
    });

    if (response.status === 401) throw new SessionExpiredError();
    if (response.status === 404) throw new StudyRoomNotFound();
    if (response.status === 409) throw new StudyRoomRequestConflict();
    if (!response.ok) throw new Error('Study room request failed');
    return response.json();
  });
}

export function createStudyRoom(details: CreateRoomDetails, key: string, accessToken: string, abort: AbortSignal) {
  return studyRequest<StudyRoom>(roomsPath, accessToken, abort, {
    method: 'POST', headers: { 'Idempotency-Key': key }, body: JSON.stringify(details),
  });
}

export function loadStudyRooms(offset: number, accessToken: string, abort: AbortSignal) {
  return studyRequest<RoomPage>(`${roomsPath}?limit=${ROOM_PAGE_SIZE}&offset=${offset}`, accessToken, abort);
}

export function loadStudyRoom(roomId: string, offset: number, accessToken: string, abort: AbortSignal) {
  return studyRequest<RoomDetail>(`${roomsPath}/${roomId}?limit=${MEMBER_PAGE_SIZE}&offset=${offset}`, accessToken, abort);
}

export function startStudyRoomTimer(roomId: string, accessToken: string, abort: AbortSignal) {
  return studyRequest<RoomTimer>(`${roomsPath}/${roomId}/timer/start`, accessToken, abort, { method: 'POST' });
}

export function sendJoinRequest(roomId: string, accessToken: string, abort: AbortSignal) {
  return studyRequest<{ access: RoomAccess }>(`${roomsPath}/${roomId}/join-request`, accessToken, abort, { method: 'PUT' });
}

export function joinRoomByCode(code: string, accessToken: string, abort: AbortSignal) {
  return studyRequest<RoomSummary>(`${roomsPath}/join-by-code`, accessToken, abort, {
    method: 'PUT', body: JSON.stringify({ code }),
  });
}

export function setRoomAvailability(roomId: string, isOpen: boolean, accessToken: string, abort: AbortSignal) {
  return studyRequest<{ is_open: boolean }>(`${roomsPath}/${roomId}/open`, accessToken, abort, {
    method: 'PUT', body: JSON.stringify({ is_open: isOpen }),
  });
}

export function loadJoinRequests(roomId: string, offset: number, accessToken: string, abort: AbortSignal) {
  return studyRequest<JoinRequestPage>(`${roomsPath}/${roomId}/join-requests?limit=${REQUEST_PAGE_SIZE}&offset=${offset}`, accessToken, abort);
}

export function decideJoinRequest(roomId: string, userId: string, decision: JoinDecision, accessToken: string, abort: AbortSignal) {
  return studyRequest<{ status: JoinDecision }>(`${roomsPath}/${roomId}/join-requests/${userId}`, accessToken, abort, {
    method: 'PUT', body: JSON.stringify({ decision }),
  });
}

export function sendRoomInvitation(roomId: string, email: string, accessToken: string, abort: AbortSignal) {
  return studyRequest<{ status: 'pending' }>(`${roomsPath}/${roomId}/invitations`, accessToken, abort, {
    method: 'POST', body: JSON.stringify({ email }),
  });
}

export function loadRoomInvitations(offset: number, accessToken: string, abort: AbortSignal) {
  return studyRequest<InvitationPage>(`${invitationsPath}?limit=${INVITATION_PAGE_SIZE}&offset=${offset}`, accessToken, abort);
}

export function respondToRoomInvitation(id: string, decision: InvitationDecision, accessToken: string, abort: AbortSignal) {
  return studyRequest<{ status: InvitationDecision }>(`${invitationsPath}/${id}`, accessToken, abort, {
    method: 'PUT', body: JSON.stringify({ decision }),
  });
}

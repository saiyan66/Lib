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
  members: RoomMember[];
  next_offset: number | null;
  timer: RoomTimer | null;
  server_time: string;
};
export type JoinRequest = { user_id: string; requester_name: string; requested_at: string };
export type JoinRequestPage = { items: JoinRequest[]; next_offset: number | null };
export type JoinDecision = 'approved' | 'declined';
export class StudyRoomRequestConflict extends Error {}

export const ROOM_PAGE_SIZE = 20;
export const REQUEST_PAGE_SIZE = 20;
export const MEMBER_PAGE_SIZE = 20;
const roomsPath = '/api/v1/study-rooms';

function studyRequest<Result>(path: string, accessToken: string, abort: AbortSignal, options: RequestInit = {}): Promise<Result> {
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

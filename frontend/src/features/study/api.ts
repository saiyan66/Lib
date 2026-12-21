import { withDeadline } from '../../shared/withDeadline';
import { SessionExpiredError } from '../auth/api';

export type StudyRoom = { id: string; name: string; created_at: string };
export class StudyRoomRequestConflict extends Error {}

export function createStudyRoom(name: string, key: string, accessToken: string, abort: AbortSignal): Promise<StudyRoom> {
  return withDeadline(abort, 10_000, async (signal) => {
    const response = await fetch('/api/v1/study-rooms', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
        'Idempotency-Key': key,
      },
      cache: 'no-store',
      body: JSON.stringify({ name }),
      signal,
    });

    if (response.status === 401) throw new SessionExpiredError();
    if (response.status === 409) throw new StudyRoomRequestConflict();
    if (!response.ok) throw new Error('Study room request failed');
    return response.json();
  });
}

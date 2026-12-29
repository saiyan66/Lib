import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { SessionExpiredError } from '../../auth/api';
import { studyRequest, StudyRoomNotFound, StudyRoomRequestConflict } from '../api';
import { useStudyFeed } from '../useStudyFeed';

export type Point = [number, number];
export type Color = 'ink' | 'olive' | 'clay' | 'blue';
export type Stroke = { kind: 'stroke'; color: Color; points: Point[] };
export type Label = { kind: 'text'; color: Color; position: Point; text: string };
type Edit = { id: string; content: Stroke | Label | null };
type Change = Edit & { revision: number; author_id: string; author_name: string };
type BoardPage = { changes: Change[]; revision: number; has_more: boolean };

export type BoardProps = {
  roomId: string;
  accessToken: string;
  viewerId: string;
  onSessionExpired: () => void;
};

export function useBoard({ roomId, accessToken, viewerId, onSessionExpired }: BoardProps) {
  const path = `/api/v1/study-rooms/${roomId}/board`;
  const cursor = useRef(0);
  const [items, setItems] = useState(new Map<string, Change>());
  const [pending, setPending] = useState<Edit[]>([]);
  const [failedEdits, setFailedEdits] = useState<Edit[]>([]);
  const [unavailable, setUnavailable] = useState(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  // A delayed poll can arrive after a more recent write or undo.
  const merge = useCallback((changes: Change[]) => {
    if (!changes.length) return;
    setItems((previous) => {
      const next = new Map(previous);
      for (const item of changes) {
        if ((next.get(item.id)?.revision ?? 0) < item.revision) next.set(item.id, item);
      }
      return next;
    });
  }, []);

  const load = useCallback(async (signal: AbortSignal) => {
    try {
      let page: BoardPage;
      do {
        page = await studyRequest<BoardPage>(`${path}?after=${cursor.current}`, accessToken, signal);
        if (signal.aborted) return false;
        merge(page.changes);
        cursor.current = page.revision;
      } while (page.has_more);
      return true;
    } catch (error) {
      if (!signal.aborted && error instanceof StudyRoomNotFound) setUnavailable(true);
      throw error;
    }
  }, [path, accessToken, merge]);
  const { data: ready, failed, refresh } = useStudyFeed(!unavailable, load, onSessionExpired, 0, 1500);

  async function save(edit: Edit) {
    setPending((previous) => [...previous, edit]);
    // Let an already submitted edit finish if the reader switches tabs.
    try {
      const options = edit.content ? { method: 'PUT', body: JSON.stringify(edit.content) } : { method: 'DELETE' };
      const change = await studyRequest<Change>(`${path}/${edit.id}`, accessToken, new AbortController().signal, options);
      if (mounted.current) merge([change]);
    } catch (error) {
      if (!mounted.current) return;
      if (error instanceof SessionExpiredError) onSessionExpired();
      else if (error instanceof StudyRoomNotFound) setUnavailable(true);
      else if (error instanceof StudyRoomRequestConflict) refresh();
      else setFailedEdits((previous) => [...previous, edit]);
    } finally {
      if (mounted.current) setPending((previous) => previous.filter((item) => item.id !== edit.id));
    }
  }

  function retry() {
    setFailedEdits([]);
    for (const edit of failedEdits) void save(edit);
  }

  const { marks, latest } = useMemo(() => {
    const local = [...pending, ...failedEdits];
    const editing = new Set(local.map((edit) => edit.id));
    const saved = [...items.values()]
      .filter((item) => item.content && !editing.has(item.id))
      .sort((a, b) => a.revision - b.revision);
    return {
      marks: [...saved, ...local.map((edit) => ({ ...edit, author_name: 'You' }))],
      latest: saved.filter((item) => item.author_id === viewerId).pop(),
    };
  }, [items, pending, failedEdits, viewerId]);
  const canUndo = !!latest && !pending.length && !failedEdits.length;

  return {
    marks, ready, unavailable, failed, refresh, retry, canUndo,
    saving: pending.length > 0,
    unsaved: failedEdits.length > 0,
    add: (content: Stroke | Label) => void save({ id: crypto.randomUUID(), content }),
    undo: () => { if (latest && canUndo) void save({ id: latest.id, content: null }); },
  };
}

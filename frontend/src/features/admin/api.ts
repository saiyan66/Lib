import { withDeadline } from '../../shared/withDeadline';
import { SessionExpiredError } from '../auth/api';
import type { CatalogueDocument } from '../catalogue/api';

export type UploadAttempt = Pick<CatalogueDocument, 'title' | 'kind'> & { file: File; key: string };
type UploadedDocument = CatalogueDocument & { is_published: boolean };

export class DocumentRequestError extends Error {
  constructor(readonly status: number) {
    super('Document request failed');
  }
}

function writeDocument<Result>(path: string, token: string, abort: AbortSignal, body?: FormData, key?: string): Promise<Result> {
  return withDeadline(abort, 45_000, async (signal) => {
    const headers = new Headers({ Authorization: `Bearer ${token}` });
    if (key) headers.set('Idempotency-Key', key);
    const response = await fetch(path, { method: 'POST', cache: 'no-store', headers, body, signal });
    if (response.status === 401) throw new SessionExpiredError();
    if (!response.ok) throw new DocumentRequestError(response.status);
    return response.json();
  });
}

export function uploadDraft(attempt: UploadAttempt, token: string, abort: AbortSignal) {
  const form = new FormData();
  form.set('title', attempt.title);
  form.set('kind', attempt.kind);
  form.set('file', attempt.file);
  return writeDocument<UploadedDocument>('/api/v1/documents', token, abort, form, attempt.key);
}

export function publishDraft(id: string, token: string, abort: AbortSignal) {
  return writeDocument<CatalogueDocument>(`/api/v1/documents/${encodeURIComponent(id)}/publish`, token, abort);
}

import { withDeadline } from '../../shared/withDeadline';
import { SessionExpiredError } from '../auth/api';
import { ReadingVersionChangedError } from '../catalogue/api';

export type DocumentAnswer = {
  version_id: string;
  index_status: 'pending' | 'processing' | 'ready' | 'no_text' | 'failed' | 'not_queued';
  status: 'answered' | 'insufficient_evidence' | 'index_unavailable';
  answer: string | null;
  citations: { page_number: number; excerpt: string }[];
};

export class AnswerUnavailableError extends Error {}

export function askPdfQuestion(documentId: string, version: string, question: string, accessToken: string, abort: AbortSignal) {
  return withDeadline(abort, 45_000, async (signal) => {
    const response = await fetch(`/api/v1/documents/${encodeURIComponent(documentId)}/questions`, {
      method: 'POST',
      cache: 'no-store',
      signal,
      headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ version_id: version, question }),
    });

    if (response.status === 401) throw new SessionExpiredError();
    if (response.status === 409) throw new ReadingVersionChangedError();
    if (response.status === 503) {
      const body = await response.json().catch(() => null);
      throw new AnswerUnavailableError(body?.detail === 'Document answers require an OpenAI API key.'
        ? 'PDF answers require an OpenAI API key on the server.'
        : 'PDF answers are unavailable. Try again later.');
    }
    if (!response.ok) throw new Error('PDF question failed');

    const result: DocumentAnswer = await response.json();
    if (result.version_id !== version) throw new ReadingVersionChangedError();
    return result;
  });
}

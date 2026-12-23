import { useEffect, useRef, useState, type FormEvent } from 'react';
import { SessionExpiredError } from '../auth/api';
import { ReadingVersionChangedError } from '../catalogue/api';
import { AnswerUnavailableError, askPdfQuestion, type DocumentAnswer } from './api';
import './document-qa.css';

type Props = {
  documentId: string;
  version: string;
  accessToken: string;
  savingPage: boolean;
  versionChanged: boolean;
  onCitePage: (page: number) => void;
  onVersionChanged: () => void;
  onSessionExpired: () => void;
};

function answerFeedback(result: DocumentAnswer) {
  if (result.status === 'answered') return result.answer;
  if (result.index_status === 'no_text') return 'This PDF has no searchable text.';
  if (result.status === 'insufficient_evidence') return 'There isn’t enough evidence in this PDF to answer that question.';
  if (result.index_status === 'pending' || result.index_status === 'processing') {
    return 'This PDF is still being indexed. Try again shortly.';
  }
  return 'The text index for this PDF is unavailable.';
}

export function DocumentQuestions({
  documentId, version, accessToken, savingPage, versionChanged, onCitePage, onVersionChanged, onSessionExpired,
}: Props) {
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState<DocumentAnswer | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const request = useRef<AbortController | null>(null);
  const canAsk = !asking && !versionChanged && question.trim().length > 0;

  useEffect(() => () => request.current?.abort(), []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canAsk || request.current) return;

    const controller = new AbortController();
    request.current = controller;
    setAsking(true);
    setAnswer(null);
    setError(null);

    try {
      const result = await askPdfQuestion(documentId, version, question.trim(), accessToken, controller.signal);
      if (!controller.signal.aborted) setAnswer(result);
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof SessionExpiredError) onSessionExpired();
      else if (failure instanceof ReadingVersionChangedError) onVersionChanged();
      else if (failure instanceof AnswerUnavailableError) setError(failure.message);
      else setError('Could not get an answer. Try again.');
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setAsking(false);
    }
  }

  const feedback = versionChanged ? 'Open the current PDF version to ask a question.'
    : asking ? 'Finding an answer…'
      : answer ? answerFeedback(answer) : null;

  return (
    <details className="document-questions">
      <summary>Ask this PDF</summary>
      <form onSubmit={submit} aria-busy={asking}>
        <label htmlFor="pdf-question">Question</label>
        <textarea
          id="pdf-question"
          value={question}
          onChange={(event) => {
            setQuestion(event.target.value);
            setAnswer(null);
            setError(null);
          }}
          rows={2}
          maxLength={500}
          required
          readOnly={asking || versionChanged}
          aria-describedby="pdf-question-provider"
        />
        <div className="document-question-actions">
          <button type="submit" disabled={!canAsk}>Ask</button>
        </div>
      </form>
      <p className="document-question-feedback" role="status">{feedback}</p>
      {error && !versionChanged && <p className="document-question-error" role="alert">{error}</p>}
      {answer?.status === 'answered' && !versionChanged && answer.citations.length > 0 && (
        <ul className="document-citations" aria-label="Cited pages">
          {answer.citations.map(({ page_number: page }) => (
            <li key={page}>
              <button type="button" disabled={savingPage} onClick={() => onCitePage(page)}>Page {page}</button>
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}

export async function withDeadline<T>(abort: AbortSignal, milliseconds: number, run: (signal: AbortSignal) => Promise<T>) {
  const controller = new AbortController();
  const cancel = () => controller.abort();
  if (abort.aborted) cancel();
  else abort.addEventListener('abort', cancel, { once: true });
  const timeout = window.setTimeout(cancel, milliseconds);
  try {
    return await run(controller.signal);
  } finally {
    window.clearTimeout(timeout);
    abort.removeEventListener('abort', cancel);
  }
}

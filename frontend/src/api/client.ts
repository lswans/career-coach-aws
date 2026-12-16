import { authHeaders } from './auth';
import { getApiBase } from './config';
import { SseParser } from './sse';
import type {
  ChatEvent,
  Health,
  IdeaEvent,
  Knowledge,
  NormalizedError,
  RecipientInput,
} from './types';

type RawErrorBody = {
  error?: { code?: string; message?: string; fields?: Record<string, string> };
};

async function normalizeError(res: Response): Promise<NormalizedError> {
  let body: RawErrorBody | null = null;
  try {
    body = (await res.json()) as RawErrorBody;
  } catch {
    body = null;
  }
  const err = body?.error;
  return {
    status: res.status,
    code: err?.code ?? 'HTTP_ERROR',
    message: err?.message ?? `Request failed with status ${res.status}.`,
    ...(err?.fields ? { fields: err.fields } : {}),
  };
}

function networkError(e: unknown): NormalizedError {
  return {
    status: 0,
    code: 'NETWORK_ERROR',
    message:
      e instanceof Error && e.name === 'AbortError'
        ? 'The request was cancelled.'
        : 'Could not reach the API. Is the backend running?',
  };
}

export function isNormalizedError(e: unknown): e is NormalizedError {
  return typeof e === 'object' && e !== null && 'status' in e && 'code' in e && 'message' in e;
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${getApiBase()}${path}`, { signal, headers: await authHeaders() });
  } catch (e) {
    throw networkError(e);
  }
  if (!res.ok) throw await normalizeError(res);
  return (await res.json()) as T;
}

async function sendJson<T>(path: string, method: string, body: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${getApiBase()}${path}`, {
      method,
      headers: { 'Content-Type': 'application/json', ...(await authHeaders()) },
      body: JSON.stringify(body),
    });
  } catch (e) {
    throw networkError(e);
  }
  if (!res.ok) throw await normalizeError(res);
  return (await res.json()) as T;
}

export function getHealth(signal?: AbortSignal): Promise<Health> {
  return getJson<Health>('/api/health', signal);
}

export function getMe(signal?: AbortSignal): Promise<{ user_id: string }> {
  return getJson<{ user_id: string }>('/api/me', signal);
}

export function getKnowledge(userId: string, signal?: AbortSignal): Promise<Knowledge> {
  return getJson<Knowledge>(`/api/users/${encodeURIComponent(userId)}/knowledge`, signal);
}

export function saveRecipients(userId: string, recipients: RecipientInput[]): Promise<Knowledge> {
  return sendJson<Knowledge>(`/api/users/${encodeURIComponent(userId)}/recipients`, 'PUT', { recipients });
}

/** Read an SSE body to the end, handing each parsed event to `onEvent`. */
async function readEvents<T extends { type: string }>(
  res: Response,
  onEvent: (evt: T) => void,
): Promise<void> {
  if (!res.body) {
    throw { status: 0, code: 'NETWORK_ERROR', message: 'No response body.' } satisfies NormalizedError;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser<T>();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const evt of parser.push(decoder.decode(value, { stream: true }))) onEvent(evt);
    }
    for (const evt of parser.flush()) onEvent(evt);
  } finally {
    reader.releaseLock();
  }
}

export async function findIdeas(
  userId: string,
  recipientId: string | null,
  onEvent: (evt: IdeaEvent) => void,
  signal?: AbortSignal,
): Promise<Knowledge> {
  let res: Response;
  try {
    res = await fetch(`${getApiBase()}/api/users/${encodeURIComponent(userId)}/ideas`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(await authHeaders()) },
      body: JSON.stringify(recipientId ? { recipient_id: recipientId } : {}),
      signal,
    });
  } catch (e) {
    throw networkError(e);
  }
  if (!res.ok) throw await normalizeError(res);
  const out: { result?: Knowledge; failure?: NormalizedError } = {};
  try {
    await readEvents<IdeaEvent>(res, (evt) => {
      if (evt.type === 'done') out.result = evt.knowledge;
      else if (evt.type === 'error') out.failure = { status: 0, code: 'IDEA_ERROR', message: evt.message };
      else onEvent(evt);
    });
  } catch (e) {
    throw isNormalizedError(e) ? e : networkError(e);
  }
  if (out.failure) throw out.failure;
  if (!out.result) {
    throw {
      status: 0,
      code: 'NETWORK_ERROR',
      message: 'The gift search stopped before it finished.',
    } satisfies NormalizedError;
  }
  return out.result;
}

export async function streamChat(
  userId: string,
  body: { message: string; session_id: string; request_id?: string },
  onEvent: (evt: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`${getApiBase()}/api/users/${encodeURIComponent(userId)}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(await authHeaders()) },
      body: JSON.stringify(body),
      signal,
    });
  } catch (e) {
    throw networkError(e);
  }
  if (!res.ok) throw await normalizeError(res);
  await readEvents<ChatEvent>(res, onEvent);
}
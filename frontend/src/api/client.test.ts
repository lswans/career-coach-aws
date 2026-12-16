import { describe, expect, it, vi } from 'vitest';
import { jsonResponse, KNOWLEDGE, sse, streamResponse } from '../test/fixtures';
import type { ChatEvent, IdeaEvent } from './types';
import { findIdeas, getHealth, getKnowledge, saveRecipients, streamChat } from './client';

describe('API client', () => {
  it('maps a validation error body to status, code, message and fields', async () => {
    const body = {
      error: {
        code: 'VALIDATION_ERROR',
        message: 'Invalid request.',
        fields: { 'recipients.0.name': 'Name is required.' },
      },
    };
    vi.stubGlobal('fetch', vi.fn(async () => jsonResponse(422, body)));
    await expect(saveRecipients('jordan-ab12', [])).rejects.toEqual({
      status: 422,
      code: 'VALIDATION_ERROR',
      message: 'Invalid request.',
      fields: body.error.fields,
    });
  });

  it('sends recipient setup as JSON and returns the saved knowledge', async () => {
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => jsonResponse(200, KNOWLEDGE));
    vi.stubGlobal('fetch', fetchMock);
    const people = [
      { name: 'Maya', likes: ['pottery'], brands: ['Fellow'], stores: ['Etsy'], hints: 'New apartment' },
    ];
    await expect(saveRecipients('jordan-ab12', people)).resolves.toEqual(KNOWLEDGE);
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe('http://127.0.0.1:8000/api/users/jordan-ab12/recipients');
    expect(init?.method).toBe('PUT');
    expect(JSON.parse(init?.body as string)).toEqual({ recipients: people });
  });

  it('passes gift-search events through and resolves with the final knowledge', async () => {
    const started = { type: 'started', recipient_ids: ['r-maya'] } as const;
    const ideas = {
      type: 'ideas',
      recipient_id: 'r-maya',
      recipient_name: 'Maya',
      items: KNOWLEDGE.ideas,
    } as const;
    const raw = sse(started) + sse(ideas) + sse({ type: 'done', knowledge: KNOWLEDGE });
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => streamResponse([raw.slice(0, 40), raw.slice(40)])),
    );
    const events: IdeaEvent[] = [];
    await expect(findIdeas('jordan-ab12', null, (e) => events.push(e))).resolves.toEqual(KNOWLEDGE);
    expect(events).toEqual([started, ideas]);
  });

  it('rejects with an in-band gift-search error', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => streamResponse([sse({ type: 'error', message: 'Search is unavailable.' })])),
    );
    await expect(findIdeas('jordan-ab12', null, () => undefined)).rejects.toEqual({
      status: 0,
      code: 'IDEA_ERROR',
      message: 'Search is unavailable.',
    });
  });

  it('reports a network failure as NETWORK_ERROR', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))));
    await expect(getHealth()).rejects.toMatchObject({ status: 0, code: 'NETWORK_ERROR' });
  });

  it('copes with an error body that is not JSON', async () => {
    const res = {
      ok: false,
      status: 500,
      json: async () => Promise.reject(new SyntaxError('bad json')),
    };
    vi.stubGlobal('fetch', vi.fn(async () => res as unknown as Response));
    await expect(getKnowledge('jordan-ab12')).rejects.toEqual({
      status: 500,
      code: 'HTTP_ERROR',
      message: 'Request failed with status 500.',
    });
  });

  it('uses the saved API address', async () => {
    localStorage.setItem('holiday-helper:apiBase', 'http://localhost:9000/');
    const fetchMock = vi.fn(async (_url: string) => jsonResponse(200, {}));
    vi.stubGlobal('fetch', fetchMock);
    await getHealth();
    expect(fetchMock.mock.calls[0]![0]).toBe('http://localhost:9000/api/health');
  });

  it('streams chat events from a body that arrives in uneven chunks', async () => {
    const agents = { type: 'agents', items: [{ recipient_id: 'r-maya', name: 'Maya', tool: 'shop_for_r_maya' }] };
    const raw =
      sse(agents) +
      sse({ type: 'tool', name: 'shop_for_r_maya', label: "Maya's shopper" }) +
      sse({ type: 'delta', text: 'Try a ' }) +
      sse({ type: 'delta', text: 'handmade mug.' }) +
      sse({ type: 'done', text: 'Try a handmade mug.', tools: ['shop_for_r_maya'] });
    const chunks = [raw.slice(0, 7), raw.slice(7, 80), raw.slice(80, 81), raw.slice(81)];
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => streamResponse(chunks));
    vi.stubGlobal('fetch', fetchMock);

    const events: ChatEvent[] = [];
    await streamChat('jordan-ab12', { message: 'Find a gift for Maya', session_id: 's-1' }, (e) =>
      events.push(e),
    );

    expect(events.map((e) => e.type)).toEqual(['agents', 'tool', 'delta', 'delta', 'done']);
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe('http://127.0.0.1:8000/api/users/jordan-ab12/chat');
    expect(JSON.parse(init?.body as string)).toEqual({
      message: 'Find a gift for Maya',
      session_id: 's-1',
    });
  });
});
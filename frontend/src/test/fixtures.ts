import type { GiftIdea, Health, Knowledge, Recipient } from '../api/types';

export const HEALTH: Health = {
  status: 'ok',
  version: '1.0.0',
  provider: 'bedrock',
  model: 'Ergo 1.0',
  model_id: 'us.amazon.ergo-1.0',
  model_status: { reachable: true, model_ready: true, detail: 'ok' },
  knowledge_backend: 'local',
  web_search: 'ddgs',
  auth: { mode: 'none' },
  rules: { max_recipients: 5, max_hints_chars: 1200 },
};

export const MAYA: Recipient = {
  id: 'r-maya',
  name: 'Maya',
  likes: ['pottery', 'tea'],
  brands: ['Fellow'],
  stores: ['Etsy'],
  hints: 'She just moved into her first apartment.',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

export const GIFT: GiftIdea = {
  id: 'g-1',
  recipient_id: 'r-maya',
  title: 'Handmade speckled mug',
  description: 'A small-batch stoneware mug for slow tea mornings.',
  url: 'https://www.etsy.com/listing/123456/handmade-speckled-mug',
  retailer: 'Etsy',
  source_title: 'Handmade speckled mug',
  created_at: '2026-01-01T00:00:00Z',
};

export const KNOWLEDGE: Knowledge = {
  recipients: [MAYA],
  ideas: [GIFT],
  integrations: [
    {
      id: 'etsy',
      name: 'Etsy',
      domains: ['etsy.com'],
      query_prefix: 'site:etsy.com/listing',
      product_path_hints: ['/listing/'],
      skill: 'Handmade gifts',
      built_in: true,
    },
  ],
  max_recipients: 5,
};

export function jsonResponse(status: number, body: object): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

export function sse(payload: object): string {
  return `data: ${JSON.stringify(payload)}\n\n`;
}

export function streamResponse(chunks: string[]): Response {
  const encoder = new TextEncoder();
  return new Response(
    new ReadableStream({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
        controller.close();
      },
    }),
    { status: 200, headers: { 'Content-Type': 'text/event-stream' } },
  );
}

export const EMPTY_KNOWLEDGE: Knowledge = {
  recipients: [],
  ideas: [],
  integrations: [],
  max_recipients: 5,
};
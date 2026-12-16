// Types mirroring docs/API.md. The server validates every request and response.

export type Recipient = {
  id: string;
  name: string;
  likes: string[];
  brands: string[];
  stores: string[];
  hints: string;
  created_at: string;
  updated_at: string;
};

export type RecipientInput = {
  id?: string;
  name: string;
  likes: string[];
  brands: string[];
  stores: string[];
  hints: string;
};

export type Integration = {
  id: string;
  name: string;
  domains: string[];
  query_prefix: string;
  product_path_hints: string[];
  skill: string;
  built_in: boolean;
};

export type GiftIdea = {
  id: string;
  recipient_id: string;
  title: string;
  description: string;
  url: string;
  retailer: string;
  source_title: string;
  created_at: string;
};

export type Knowledge = {
  recipients: Recipient[];
  ideas: GiftIdea[];
  integrations: Integration[];
  max_recipients: number;
};

export type Health = {
  status: string;
  version: string;
  provider: 'bedrock' | 'ollama';
  model: string;
  model_id: string;
  model_status: { reachable: boolean; model_ready: boolean; detail: string };
  knowledge_backend: 'local' | 'dynamodb';
  web_search: string;
  auth?: { mode: 'none' | 'cognito'; region?: string; client_id?: string };
  rules: { max_recipients: number; max_hints_chars: number };
};

export type NormalizedError = {
  status: number;
  code: string;
  message: string;
  fields?: Record<string, string>;
};

export type WebSource = { title: string; url: string };

export type IdeaEvent =
  | { type: 'started'; recipient_ids: string[] }
  | {
      type: 'ideas';
      recipient_id: string;
      recipient_name: string;
      items: GiftIdea[];
      message?: string;
    }
  | { type: 'done'; knowledge: Knowledge }
  | { type: 'error'; message: string };

export type ChatEvent =
  | { type: 'agents'; items: { recipient_id: string; name: string; tool: string }[] }
  | { type: 'sources'; items: WebSource[] }
  | { type: 'delta'; text: string }
  | { type: 'tool'; name: string; label: string }
  | { type: 'done'; text: string; tools: string[] }
  | { type: 'error'; message: string };
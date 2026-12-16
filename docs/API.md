# AWS Holiday Helper API contract

Base URL: `http://127.0.0.1:8000` locally, or the stack's `HelperUrl` output when hosted.
All JSON is UTF-8. The hosted API requires a Cognito access token in `X-Coach-Auth` (or
`Authorization`) on every user route. Local mode has no authentication and listens on loopback.

## Errors

```json
{"error": {"code": "VALIDATION_ERROR", "message": "Invalid request.", "fields": {}}}
```

Common codes: `BAD_USER_ID` (400), `UNAUTHORIZED` (401), `FORBIDDEN` (403),
`RECIPIENT_NOT_FOUND` (404), `RECIPIENTS_REQUIRED` (409), `DAILY_LIMIT` (429),
`KNOWLEDGE_UNAVAILABLE` (503). `user_id` must be 2-63 lowercase letters, digits or hyphens.

## `GET /api/health`

Open, including in hosted mode. Returns the model, provider, knowledge backend, search provider,
sign-in settings and UI limits:

```json
{
  "status": "ok",
  "version": "1.0.0",
  "provider": "bedrock",
  "model": "Ergo 1.0",
  "model_id": "us.amazon.ergo-1.0",
  "model_status": {"reachable": true, "model_ready": true, "detail": "ok"},
  "knowledge_backend": "local",
  "web_search": "ddgs",
  "auth": {"mode": "none"},
  "rules": {"max_recipients": 5, "max_hints_chars": 1200}
}
```

Hosted `auth` also contains `region` and `client_id` for the browser's Cognito calls.

## `GET /api/me`

Hosted only. Returns `{"user_id": "u-..."}` for the verified token. Local mode returns 404.

## Knowledge shape

```json
{
  "recipients": [{
    "id": "r-maya",
    "name": "Maya",
    "likes": ["pottery", "tea"],
    "brands": ["Fellow"],
    "stores": ["Etsy"],
    "hints": "She just moved into her first apartment.",
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-01T00:00:00Z"
  }],
  "ideas": [{
    "id": "g-abc123",
    "recipient_id": "r-maya",
    "title": "Handmade speckled mug",
    "description": "A small-batch stoneware mug for slow mornings.",
    "url": "https://www.etsy.com/listing/123456/handmade-speckled-mug",
    "retailer": "Etsy",
    "source_title": "Handmade speckled mug",
    "created_at": "2026-01-01T00:00:00Z"
  }],
  "integrations": [{
    "id": "etsy",
    "name": "Etsy",
    "domains": ["etsy.com"],
    "query_prefix": "site:etsy.com/listing",
    "product_path_hints": ["/listing/"],
    "skill": "Good for handmade and personalized gifts.",
    "built_in": true
  }],
  "max_recipients": 5
}
```

## `GET /api/users/{user_id}/knowledge`

Returns the knowledge shape above. A new user gets the four built-in retailer adapters and empty
recipient and gift lists.

## `PUT /api/users/{user_id}/recipients`

Replaces the recipient list. Send one to five people. Omit `id` for a new person; send the existing
id when editing so gift ideas stay attached.

```json
{
  "recipients": [{
    "name": "Maya",
    "likes": ["pottery", "tea"],
    "brands": ["Fellow"],
    "stores": ["Etsy"],
    "hints": "She just moved into her first apartment."
  }]
}
```

Returns the full knowledge shape. Removing a person also removes that person's saved gift ideas.
Two people may share a display name, but their ids remain distinct.

## `POST /api/users/{user_id}/ideas`

Starts gift searches and returns `text/event-stream`. Body: `{}` for everyone, or
`{"recipient_id": "r-maya"}` for one person. At least one recipient is required.

Events:

```text
{"type":"started","recipient_ids":["r-maya"]}
{"type":"ideas","recipient_id":"r-maya","recipient_name":"Maya","items":[...GiftIdea]}
{"type":"done","knowledge":{...}}
```

An `ideas` event with an empty `items` list means search returned no verified product pages. A
per-person failure adds a `message` field without stopping other searches. A model or search error
before the stream starts is a normal HTTP error.

## `POST /api/users/{user_id}/chat`

```json
{"message": "Find something for Maya", "session_id": "s-abc123", "request_id": "r-optional"}
```

Returns `text/event-stream`. The orchestrator may call recipient agents as tools. Events:

```text
{"type":"agents","items":[{"recipient_id":"r-maya","name":"Maya","tool":"shop_for_r_maya"}]}
{"type":"tool","name":"shop_for_r_maya","label":"Maya's shopper"}
{"type":"delta","text":"Maya"}
{"type":"sources","items":[{"title":"Handmade mug","url":"https://www.etsy.com/listing/..."}]}
{"type":"done","text":"...","tools":["shop_for_r_maya"]}
```

`delta` events are incremental text. `sources` contains only product URLs the search tools
actually observed. `error` ends a failed stream with a human-readable fix. Chat history is kept
per `(user_id, session_id)` for the life of the server process, up to 20 messages.
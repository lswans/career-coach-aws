import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { isNormalizedError, streamChat } from '../api/client';
import type { Recipient, WebSource } from '../api/types';
import { richText, SourceLink } from '../lib/richText';
import {
  loadChat,
  newRequestId,
  newSessionId,
  randomMsgId,
  saveChat,
  type ChatMessage,
} from '../lib/storage';

function Sources({ items }: { items: WebSource[] }) {
  if (items.length === 0) return null;
  return (
    <div className="sources">
      <span className="muted">Product links found by the agents:</span>
      <ol>
        {items.map((s) => (
          <li key={s.url}>
            <SourceLink url={s.url}>{s.title}</SourceLink>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function Chat({ userId, recipients }: { userId: string; recipients: Recipient[] }) {
  const [sessionId, setSessionId] = useState('');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [liveText, setLiveText] = useState('');
  const [liveSources, setLiveSources] = useState<WebSource[]>([]);
  const [liveTools, setLiveTools] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const stored = loadChat(userId);
    if (stored) {
      setSessionId(stored.sessionId);
      setMessages(stored.messages);
    } else {
      const sid = newSessionId();
      setSessionId(sid);
      setMessages([]);
      saveChat(userId, { sessionId: sid, messages: [] });
    }
  }, [userId]);

  function persist(sid: string, next: ChatMessage[]) {
    saveChat(userId, { sessionId: sid, messages: next });
  }

  function newSession() {
    const sid = newSessionId();
    setSessionId(sid);
    setMessages([]);
    setLiveText('');
    setLiveSources([]);
    setLiveTools([]);
    setError(null);
    persist(sid, []);
  }

  async function send(text: string, history: ChatMessage[] = messages, requestId = newRequestId()) {
    const message = text.trim();
    if (!message || streaming || !sessionId) return;
    setError(null);
    const userMsg: ChatMessage = { id: randomMsgId(), role: 'user', text: message, requestId };
    const base = [...history, userMsg];
    setMessages(base);
    persist(sessionId, base);
    setInput('');
    setStreaming(true);
    setLiveText('');
    setLiveSources([]);
    setLiveTools([]);

    const controller = new AbortController();
    abortRef.current = controller;
    let acc = '';
    let finalText = '';
    let sources: WebSource[] = [];
    const tools: string[] = [];

    try {
      await streamChat(
        userId,
        { message, session_id: sessionId, request_id: requestId },
        (event) => {
          if (event.type === 'delta') {
            acc += event.text;
            setLiveText(acc);
          } else if (event.type === 'tool') {
            const label = event.label || event.name;
            if (!tools.includes(label)) {
              tools.push(label);
              setLiveTools([...tools]);
            }
          } else if (event.type === 'sources') {
            sources = event.items;
            setLiveSources(event.items);
          } else if (event.type === 'done') {
            finalText = event.text;
          } else if (event.type === 'error') {
            setError(event.message);
          }
        },
        controller.signal,
      );
    } catch (e) {
      if (!controller.signal.aborted) {
        setError(isNormalizedError(e) ? e.message : 'The chat request failed.');
      }
    } finally {
      abortRef.current = null;
      setStreaming(false);
    }

    const reply = finalText || acc;
    if (reply) {
      const helperMsg: ChatMessage = {
        id: randomMsgId(),
        role: 'helper',
        text: reply,
        ...(tools.length ? { tools } : {}),
        ...(sources.length ? { sources } : {}),
      };
      const withReply = [...base, helperMsg];
      setMessages(withReply);
      persist(sessionId, withReply);
    }
    setLiveText('');
    setLiveSources([]);
    setLiveTools([]);
  }

  function retry() {
    const last = messages[messages.length - 1];
    if (last?.role === 'user') void send(last.text, messages.slice(0, -1), last.requestId);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void send(input);
    }
  }

  const suggestions = recipients.length
    ? [
        `Find a gift for ${recipients[0]!.name}`,
        recipients.length > 1 ? `Compare ideas for ${recipients.map((r) => r.name).join(' and ')}` : '',
        `What do you know about ${recipients[0]!.name}?`,
      ].filter(Boolean)
    : [];

  return (
    <section className="card chat-card" aria-labelledby="chat-title">
      <div className="spread">
        <div>
          <p className="eyebrow">Orchestrator chat</p>
          <h3 id="chat-title">Ask the Holiday Helper</h3>
        </div>
        <button className="btn btn-sm" onClick={newSession} disabled={streaming}>
          New session
        </button>
      </div>
      <p className="muted">
        The orchestrator calls each person's shopping agent as a tool. Tool names appear below
        the reply. This chat is not long-term memory.
      </p>

      {recipients.length === 0 && (
        <p className="callout">Add a person first, then ask for gift ideas here.</p>
      )}
      {messages.length === 0 && suggestions.length > 0 && (
        <div className="suggestions" aria-label="Suggested messages">
          {suggestions.map((s) => (
            <button key={s} onClick={() => void send(s)}>
              {s}
            </button>
          ))}
        </div>
      )}

      <div className="transcript" aria-live="polite">
        {messages.map((m) => (
          <div key={m.id} className={`bubble ${m.role}`}>
            <span className="visually-hidden">{m.role === 'user' ? 'You said: ' : 'Helper said: '}</span>
            {m.role === 'helper' ? richText(m.text) : m.text}
            {m.tools && m.tools.length > 0 && (
              <div className="tool-list">
                {m.tools.map((t) => (
                  <span className="chip" key={t}>
                    {t}
                  </span>
                ))}
              </div>
            )}
            {m.sources && <Sources items={m.sources} />}
          </div>
        ))}
        {streaming && (
          <div className="bubble helper">
            {liveText ? richText(liveText) : 'The orchestrator is thinking...'}
            {liveTools.length > 0 && (
              <div className="tool-list">
                {liveTools.map((t) => (
                  <span className="chip" key={t}>
                    {t}
                  </span>
                ))}
              </div>
            )}
            <Sources items={liveSources} />
          </div>
        )}
      </div>

      {error && (
        <div role="alert" className="row">
          <p className="missing">{error}</p>
          {messages[messages.length - 1]?.role === 'user' && !streaming && (
            <button className="btn btn-sm" onClick={retry}>
              Retry
            </button>
          )}
        </div>
      )}

      <div className="chat-input">
        <label htmlFor="chat-box" className="visually-hidden">
          Message the Holiday Helper
        </label>
        <textarea
          id="chat-box"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Ask about a person, compare gifts, or name a new store..."
          disabled={streaming}
        />
        <button
          className="btn btn-primary"
          onClick={() => void send(input)}
          disabled={streaming || !input.trim()}
        >
          Send
        </button>
      </div>
    </section>
  );
}
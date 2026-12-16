import { useState, type FormEvent } from 'react';
import { makeUserId } from '../lib/userId';
import type { StoredUser } from '../lib/storage';

export function Welcome({ onReady }: { onReady: (user: StoredUser) => void }) {
  const [name, setName] = useState('');
  const trimmed = name.trim();

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!trimmed) return;
    onReady({ userId: makeUserId(trimmed), name: trimmed });
  }

  return (
    <main className="app">
      <section className="hero">
        <span className="hero-flake" aria-hidden="true">❄</span>
        <p className="eyebrow">AWS Holiday Helper</p>
        <h2>Who are we shopping for today?</h2>
        <p className="muted">
          Add the people you know, what they like, and a few hints. A specialist agent shops for
          each person while the orchestrator helps you compare ideas.
        </p>
      </section>
      <section className="card" aria-labelledby="welcome-title">
        <h3 id="welcome-title">Start on this laptop</h3>
        <p className="muted">
          This local copy has no sign-in. Use the same name next time to find your people again.
        </p>
        <form onSubmit={submit}>
          <div className="field">
            <label htmlFor="first-name">Your first name</label>
            <input
              id="first-name"
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoComplete="given-name"
              placeholder="e.g. Jordan"
              aria-describedby="name-hint"
            />
            <p id="name-hint" className="counter">
              Your recipient list is stored on this backend.
            </p>
          </div>
          <button className="btn btn-primary" type="submit" disabled={!trimmed}>
            Start shopping
          </button>
        </form>
      </section>
    </main>
  );
}
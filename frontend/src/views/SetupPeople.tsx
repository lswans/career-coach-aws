import { useState } from 'react';
import { findIdeas, isNormalizedError, saveRecipients } from '../api/client';
import type { Knowledge, Recipient, RecipientInput } from '../api/types';

type Draft = {
  key: string;
  id?: string;
  name: string;
  likes: string;
  brands: string;
  stores: string;
  hints: string;
};

let nextKey = 1;
const blank = (): Draft => ({
  key: `person-${nextKey++}`,
  name: '',
  likes: '',
  brands: '',
  stores: '',
  hints: '',
});

const toDraft = (r: Recipient): Draft => ({
  key: `person-${nextKey++}`,
  id: r.id,
  name: r.name,
  likes: r.likes.join(', '),
  brands: r.brands.join(', '),
  stores: r.stores.join(', '),
  hints: r.hints,
});

const list = (value: string): string[] =>
  value
    .split(',')
    .map((v) => v.trim())
    .filter(Boolean);

export function SetupPeople({
  userId,
  initial,
  onSaved,
  onCancel,
}: {
  userId: string;
  initial: Recipient[];
  onSaved: (knowledge: Knowledge) => void;
  onCancel?: () => void;
}) {
  const [people, setPeople] = useState<Draft[]>(() => (initial.length ? initial.map(toDraft) : [blank()]));
  const [busy, setBusy] = useState<string | null>(null);
  const [progress, setProgress] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function update(key: string, patch: Partial<Draft>) {
    setPeople((rows) => rows.map((row) => (row.key === key ? { ...row, ...patch } : row)));
  }

  function remove(key: string) {
    setPeople((rows) => (rows.length === 1 ? [blank()] : rows.filter((row) => row.key !== key)));
  }

  async function save() {
    setError(null);
    setProgress(null);
    if (people.some((p) => !p.name.trim())) {
      setError('Give each person a name, or remove their card.');
      return;
    }
    const payload: RecipientInput[] = people.map((p) => ({
      ...(p.id ? { id: p.id } : {}),
      name: p.name.trim(),
      likes: list(p.likes),
      brands: list(p.brands),
      stores: list(p.stores),
      hints: p.hints.trim(),
    }));
    setBusy('Saving your people...');
    try {
      const saved = await saveRecipients(userId, payload);
      if (saved.recipients.length === 0) {
        onSaved(saved);
        return;
      }
      setBusy('Finding real gifts...');
      const knowledge = await findIdeas(userId, null, (event) => {
        if (event.type === 'started') setProgress('Each specialist is searching the stores...');
        if (event.type === 'ideas') {
          setProgress(
            event.items.length
              ? `${event.recipient_name}: ${event.items.length} gift ideas found.`
              : `${event.recipient_name}: no verified products found yet. You can retry from their card.`,
          );
        }
      });
      onSaved(knowledge);
    } catch (e) {
      setError(isNormalizedError(e) ? e.message : 'Could not save your people. Please try again.');
    } finally {
      setBusy(null);
    }
  }

  return (
    <main className="app">
      <section className="hero compact">
        <span className="hero-flake" aria-hidden="true">❄</span>
        <p className="eyebrow">Your gift list</p>
        <h2>Who are we shopping for today?</h2>
        <p className="muted">
          Add up to five people. Each person gets their own shopping agent. Only that agent sees
          their likes, brands, stores and hints.
        </p>
      </section>

      {people.map((person, index) => (
        <section className="card person-editor" key={person.key} aria-labelledby={`${person.key}-title`}>
          <div className="spread">
            <h3 id={`${person.key}-title`}>Person {index + 1}</h3>
            <button type="button" className="btn btn-sm" onClick={() => remove(person.key)} disabled={!!busy}>
              Remove
            </button>
          </div>
          <div className="field">
            <label htmlFor={`${person.key}-name`}>Name</label>
            <input
              id={`${person.key}-name`}
              type="text"
              maxLength={80}
              value={person.name}
              placeholder="e.g. Maya"
              onChange={(e) => update(person.key, { name: e.target.value })}
            />
          </div>
          <div className="form-grid">
            <div className="field">
              <label htmlFor={`${person.key}-likes`}>What do they like?</label>
              <input
                id={`${person.key}-likes`}
                type="text"
                value={person.likes}
                placeholder="pottery, tea, hiking"
                onChange={(e) => update(person.key, { likes: e.target.value })}
                aria-describedby={`${person.key}-list-hint`}
              />
            </div>
            <div className="field">
              <label htmlFor={`${person.key}-brands`}>Brands they like</label>
              <input
                id={`${person.key}-brands`}
                type="text"
                value={person.brands}
                placeholder="Fellow, Patagonia"
                onChange={(e) => update(person.key, { brands: e.target.value })}
              />
            </div>
            <div className="field">
              <label htmlFor={`${person.key}-stores`}>Stores they like</label>
              <input
                id={`${person.key}-stores`}
                type="text"
                value={person.stores}
                placeholder="Etsy, Target"
                onChange={(e) => update(person.key, { stores: e.target.value })}
              />
            </div>
          </div>
          <p className="counter" id={`${person.key}-list-hint`}>
            Separate list items with commas.
          </p>
          <div className="field">
            <label htmlFor={`${person.key}-hints`}>Hints</label>
            <textarea
              id={`${person.key}-hints`}
              maxLength={1200}
              value={person.hints}
              placeholder="Anything that helps: sizes, a new home, a hobby they want to try..."
              onChange={(e) => update(person.key, { hints: e.target.value })}
            />
            <p className="counter">{person.hints.length} / 1200 characters</p>
          </div>
        </section>
      ))}

      <div className="row setup-actions">
        <button
          type="button"
          className="btn"
          onClick={() => setPeople((rows) => [...rows, blank()])}
          disabled={people.length >= 5 || !!busy}
        >
          Add another person ({people.length}/5)
        </button>
        {onCancel && (
          <button type="button" className="btn" onClick={onCancel} disabled={!!busy}>
            Cancel
          </button>
        )}
        <button type="button" className="btn btn-primary" onClick={() => void save()} disabled={!!busy}>
          {busy ? 'Working...' : 'Save and find gifts'}
        </button>
      </div>
      {busy && (
        <p className="status-line" role="status">
          {busy}
        </p>
      )}
      {progress && (
        <p className="status-line" role="status">
          {progress}
        </p>
      )}
      {error && (
        <p className="missing" role="alert">
          {error}
        </p>
      )}
    </main>
  );
}
import { useState } from 'react';
import { findIdeas, isNormalizedError } from '../api/client';
import type { GiftIdea, Knowledge, Recipient } from '../api/types';
import { Chat } from '../components/Chat';
import { SourceLink } from '../lib/richText';

function Tags({ label, values }: { label: string; values: string[] }) {
  if (values.length === 0) return null;
  return (
    <div className="tag-row">
      <span className="tag-label">{label}:</span>
      {values.map((value) => (
        <span className="chip" key={value}>
          {value}
        </span>
      ))}
    </div>
  );
}

function GiftCard({ idea }: { idea: GiftIdea }) {
  return (
    <article className="gift-card">
      <h4>{idea.title}</h4>
      <p>{idea.description}</p>
      <SourceLink url={idea.url}>View at {idea.retailer}</SourceLink>
    </article>
  );
}

function PersonCard({
  recipient,
  ideas,
  busy,
  onFindGifts,
}: {
  recipient: Recipient;
  ideas: GiftIdea[];
  busy: boolean;
  onFindGifts: () => void;
}) {
  return (
    <section className="person-card" aria-labelledby={`person-${recipient.id}`}>
      <div className="spread">
        <div>
          <p className="eyebrow">Gift list</p>
          <h3 id={`person-${recipient.id}`}>{recipient.name}</h3>
        </div>
        <button className="btn btn-sm" onClick={onFindGifts} disabled={busy}>
          {busy ? 'Searching...' : ideas.length ? 'Refresh gifts' : 'Find gifts'}
        </button>
      </div>
      <Tags label="Likes" values={recipient.likes} />
      <Tags label="Brands" values={recipient.brands} />
      <Tags label="Stores" values={recipient.stores} />
      {recipient.hints && <p className="hints">{recipient.hints}</p>}
      {ideas.length === 0 ? (
        <p className="muted empty-gifts">No verified products yet. Choose “Find gifts” to search.</p>
      ) : (
        <div className="gift-list">
          {ideas.map((idea) => (
            <GiftCard key={idea.id} idea={idea} />
          ))}
        </div>
      )}
    </section>
  );
}

export function HolidayHelper({
  userId,
  knowledge,
  onKnowledge,
  onOpenPeople,
}: {
  userId: string;
  knowledge: Knowledge;
  onKnowledge: (knowledge: Knowledge) => void;
  onOpenPeople: () => void;
}) {
  const [busyRecipient, setBusyRecipient] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function refreshGifts(recipient: Recipient) {
    setBusyRecipient(recipient.id);
    setNotice(null);
    try {
      const updated = await findIdeas(userId, recipient.id, (event) => {
        if (event.type === 'ideas' && event.items.length === 0) {
          setNotice(
            event.message ||
              `No verified products found for ${recipient.name}. Try different hints or stores.`,
          );
        }
      });
      onKnowledge(updated);
    } catch (e) {
      setNotice(isNormalizedError(e) ? e.message : 'The gift search failed. Please try again.');
    } finally {
      setBusyRecipient(null);
    }
  }

  return (
    <main className="app">
      <section className="hero">
        <span className="hero-flake" aria-hidden="true">❄</span>
        <p className="eyebrow">AWS Holiday Helper</p>
        <h2>Who are we shopping for today?</h2>
        <p className="muted">
          Tell the orchestrator who you have in mind. It calls each person's own shopping agent
          and brings the ideas back here.
        </p>
      </section>

      <Chat userId={userId} recipients={knowledge.recipients} />

      <div className="spread section-heading">
        <div>
          <p className="eyebrow">Your people</p>
          <h3>Gift lists</h3>
        </div>
        <button className="btn" onClick={onOpenPeople}>
          {knowledge.recipients.length ? 'Add or edit people' : 'Add your first person'}
        </button>
      </div>

      {notice && (
        <p className="callout" role="status">
          {notice}
        </p>
      )}

      {knowledge.recipients.length === 0 ? (
        <section className="card empty-state">
          <h3>No one on your list yet</h3>
          <p className="muted">
            Add a person and a few things they like. The app creates a specialist agent and finds
            real product links for their card.
          </p>
          <button className="btn btn-primary" onClick={onOpenPeople}>
            Add a person
          </button>
        </section>
      ) : (
        <div className="recipient-grid">
          {knowledge.recipients.map((recipient) => (
            <PersonCard
              key={recipient.id}
              recipient={recipient}
              ideas={knowledge.ideas.filter((idea) => idea.recipient_id === recipient.id)}
              busy={busyRecipient === recipient.id}
              onFindGifts={() => void refreshGifts(recipient)}
            />
          ))}
        </div>
      )}
    </main>
  );
}
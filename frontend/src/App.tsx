import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { configureAuth, signOut } from './api/auth';
import { getKnowledge, getMe, isNormalizedError } from './api/client';
import type { Health, Knowledge } from './api/types';
import { Header } from './components/Header';
import { clearUser, loadUser, saveUser, type StoredUser } from './lib/storage';
import { HolidayHelper } from './views/HolidayHelper';
import { SetupPeople } from './views/SetupPeople';
import { SignIn } from './views/SignIn';
import { Welcome } from './views/Welcome';

type View =
  | { name: 'welcome' }
  | { name: 'loading' }
  | { name: 'error'; message: string }
  | { name: 'setup' }
  | { name: 'home' };

export function App() {
  const [user, setUser] = useState<StoredUser | null>(loadUser);
  const [view, setView] = useState<View>(() => (loadUser() ? { name: 'loading' } : { name: 'welcome' }));
  const [knowledge, setKnowledge] = useState<Knowledge | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [healthSeen, setHealthSeen] = useState(false);
  const hosted = health?.auth?.mode === 'cognito';

  const onHealth = useCallback((h: Health | null) => {
    if (h?.auth?.mode === 'cognito' && h.auth.region && h.auth.client_id) {
      configureAuth({ region: h.auth.region, clientId: h.auth.client_id });
    }
    setHealth(h);
    setHealthSeen(true);
  }, []);

  useEffect(() => {
    if (!user || view.name !== 'loading' || !healthSeen) return;
    const controller = new AbortController();
    getKnowledge(user.userId, controller.signal)
      .then((data) => {
        setKnowledge(data);
        setView({ name: 'home' });
      })
      .catch((e: unknown) => {
        if (controller.signal.aborted) return;
        if (isNormalizedError(e) && e.status === 401) {
          signOut();
          clearUser();
          setUser(null);
          setView({ name: 'welcome' });
        } else {
          setView({
            name: 'error',
            message: isNormalizedError(e) ? e.message : 'Could not load your gift lists.',
          });
        }
      });
    return () => controller.abort();
  }, [user, view.name, healthSeen]);

  async function signedIn(email: string) {
    try {
      const me = await getMe();
      const next = { userId: me.user_id, name: email };
      saveUser(next);
      setUser(next);
      setView({ name: 'loading' });
    } catch (e) {
      setView({
        name: 'error',
        message: isNormalizedError(e) ? e.message : 'Could not open Holiday Helper.',
      });
    }
  }

  function startOver() {
    signOut();
    clearUser();
    setUser(null);
    setKnowledge(null);
    setView({ name: 'welcome' });
  }

  let content: ReactNode = null;
  if (!user && !healthSeen) {
    content = (
      <main className="app">
        <p className="muted" role="status">Connecting to Holiday Helper...</p>
      </main>
    );
  } else if (!user && hosted) {
    content = <SignIn onSignedIn={(email) => void signedIn(email)} />;
  } else if (!user) {
    content = (
      <Welcome
        onReady={(next) => {
          saveUser(next);
          setUser(next);
          setView({ name: 'loading' });
        }}
      />
    );
  } else if (view.name === 'loading') {
    content = (
      <main className="app">
        <p className="muted" role="status">Loading your gift lists...</p>
      </main>
    );
  } else if (view.name === 'error') {
    content = (
      <main className="app">
        <section className="card" role="alert">
          <h2>Can't load Holiday Helper</h2>
          <p className="missing">{view.message}</p>
          <div className="row">
            <button className="btn btn-primary" onClick={() => setView({ name: 'loading' })}>
              Try again
            </button>
            <button className="btn" onClick={startOver}>
              Start over
            </button>
          </div>
        </section>
      </main>
    );
  } else if (view.name === 'setup' && knowledge) {
    content = (
      <SetupPeople
        userId={user.userId}
        initial={knowledge.recipients}
        onSaved={(next) => {
          setKnowledge(next);
          setView({ name: 'home' });
        }}
        onCancel={knowledge.recipients.length ? () => setView({ name: 'home' }) : undefined}
      />
    );
  } else if (knowledge) {
    content = (
      <HolidayHelper
        userId={user.userId}
        knowledge={knowledge}
        onKnowledge={setKnowledge}
        onOpenPeople={() => setView({ name: 'setup' })}
      />
    );
  }

  return (
    <>
      <Header
        onHealth={onHealth}
        onOpenPeople={user && knowledge ? () => setView({ name: 'setup' }) : undefined}
        onStartOver={user ? startOver : undefined}
      />
      {content}
    </>
  );
}
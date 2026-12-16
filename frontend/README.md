# AWS Holiday Helper frontend

React + Vite + TypeScript, with no UI libraries so the code stays readable. It talks to the
Holiday Helper FastAPI backend over JSON and server-sent events.

```bash
npm install
npm run dev        # http://127.0.0.1:5173
npm test           # Vitest
npm run typecheck  # TypeScript
npm run build      # production site in dist/
```

The backend serves `dist/` in the hosted container. Set `VITE_API_BASE_URL=same-origin` for that
build; local development defaults to `http://127.0.0.1:8000`.

Main files:

- `src/App.tsx`: sign-in, local user, and page state
- `src/views/SetupPeople.tsx`: up to five recipients and their likes, brands, stores and hints
- `src/views/HolidayHelper.tsx`: landing hero, recipient cards and real product links
- `src/components/Chat.tsx`: orchestrator chat with specialist tool events
- `src/api/client.ts`: JSON and SSE client
- `src/styles.css`: holiday-agnostic winter theme
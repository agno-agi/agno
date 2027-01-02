# Agno useChat client

A Next.js client for AgentOS with AI Elements messages, reasoning, tools and
member activity. See the [cookbook README](../README.md) for what it demonstrates,
Python setup, usage, the demo walkthrough, CORS and limits.

```bash
npm install
npm run dev
```

The default API is `http://localhost:7777/chat`. Override it with
`NEXT_PUBLIC_CHAT_API` in `.env.local`. Provider keys stay on the Python server.
Run `npm run typecheck`, `npm run lint`, `npm run build`, and `npm test` for checks.
For browser tests, install Chromium with `npx playwright install chromium`, then
run `npm run test:browser`.

The adapted AI Elements components are included so this example works with AI SDK
v5 without a registry generation step. Their source, changes and upstream notice
are recorded in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

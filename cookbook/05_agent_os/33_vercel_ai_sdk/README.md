# Vercel AI SDK

Connect stock `useChat` to an Agno Agent or Team through `VercelAISDK`.
AgentOS owns models, tools, history and approvals. The Next.js client renders
UI message stream parts with AI Elements, without an API route or adapter.

## Setup and usage

From the repository root:

```bash
./scripts/demo_setup.sh
uv pip install --python .venvs/demo/bin/python yfinance ddgs
export OPENAI_API_KEY=...
.venvs/demo/bin/python cookbook/05_agent_os/33_vercel_ai_sdk/research_team.py
```

The development `.venv/bin/python` also works. Examples use
`OpenAIResponses(id="gpt-5.6-luna")`; select a model available to your account
if necessary. Research needs internet access to Yahoo Finance and web search.
SQLite under `tmp/` persists local sessions. Use PostgreSQL in production.

In another terminal, with Node.js 22.13 LTS or 24+:

```bash
cd cookbook/05_agent_os/33_vercel_ai_sdk/frontend
npm install
npm run dev
```

Open [localhost:3000](http://localhost:3000). The frontend uses
`DefaultChatTransport({ api: "http://localhost:7777/chat" })`. Override the API
with `NEXT_PUBLIC_CHAT_API` in `frontend/.env.local` and restart Next.js.
Provider keys belong only in the Python process.

Start **one** Python example at a time. All serve `POST /chat` and `GET /status`:

| File | Prompt | What to observe |
| --- | --- | --- |
| `basic.py` | “My name is Sam”, then “What is my name?” | Streamed text and server history |
| `reasoning_agent.py` | A multi-step logic problem | Reasoning opens while streaming and collapses afterward |
| `agent_with_tools.py` | “What is the weather in London?” | Tool arguments and results, explicitly fixed demo weather |
| `research_team.py` | “Compare NVDA and AMD this quarter” | Leader reasoning, member activity, expandable member tool cards and a sourced answer |
| `human_in_the_loop.py` | “Email ops@example.com with subject Hello and body Test” | Approve/Reject buttons followed by a resumed result; no email is delivered |

## Demo

Start `research_team.py` and `npm run dev`. Send the comparison prompt, expand a
member's tool card and inspect its arguments and result. Ask “How does that
compare with the previous quarter?” in the same chat to exercise stored history.
New chat starts a different session; reload does not restore the visible transcript.
Stop the research server, start `human_in_the_loop.py`, click New chat, then send
the email prompt. Approve executes the simulated tool; Reject resumes without
executing it. See [TEST_LOG.md](TEST_LOG.md) for actual checks and demo limitations.

If filesystem watching is restricted, use
`WATCHPACK_POLLING=true npm run dev -- --webpack` in `frontend/`.

## Request and session behavior

A stock AI SDK v5 request:

```json
{
  "id": "my-chat-session",
  "trigger": "submit-message",
  "messages": [
    {"id": "user-1", "role": "user", "parts": [{"type": "text", "text": "Hello"}]}
  ]
}
```

The chat `id` becomes Agno's session ID. Only the last user message supplies
input; earlier messages are not replayed. Each example configures storage and
`add_history_to_context=True`. Text parts are joined with newlines. File parts
accept `mediaType`, `url` (HTTP(S) or data URL) and optional `filename`; images
become Agno Images and other files become Files. This client has a text composer.

The response uses `text/event-stream`, header
`x-vercel-ai-ui-message-stream: v1`, JSON framed as `data: {json}\n\n`, and a
final `data: [DONE]\n\n` marker.

## Event mapping

| Agno event | UI message stream parts |
| --- | --- |
| `RunStarted` | `start`, `start-step` |
| `RunContent` | `text-start`, `text-delta`, eventually `text-end` |
| Reasoning start, delta, step, complete | `reasoning-start`, `reasoning-delta`, `reasoning-end` |
| `ToolCallStarted` | Close text/reasoning, `finish-step`, `start-step`, `tool-input-start`, `tool-input-available` |
| `ToolCallCompleted` | `tool-output-available` |
| `ToolCallError` | `tool-output-error` |
| Member events | Transient `data-agno-member` with identity, status and tool/content payload |
| `CustomEvent` | `data-agno-custom` |
| `RunPaused` | Unresolved `tool-input-available`, then finish |
| Completion, cancellation, natural exhaustion | Close open parts, `finish-step`, `finish` |
| `RunError` | Close open parts, `error`, `finish-step`, `finish` |

Team events share the mapping. Member text and reasoning remain activity rather
than leader message parts. `onData` collects transient member activity outside
message history and retains member tools for the current turn. Tool arguments
arrive whole; there are no `tool-input-delta` parts. Member content is text,
including JSON text for structured outputs. Non-JSON custom or tool values are
encoded as strings.

## Tool confirmation

The client knows that `send_email` requires confirmation. Its buttons call:

```ts
addToolOutput({ tool: "send_email", toolCallId, output: { accepted: true } });
```

`sendAutomaticallyWhen` submits after a user decision once all tool results are
present. Ordinary backend tool results do not cause an extra request. The same
chat ID and trailing assistant message ID continue the persisted paused run.
The server checks session ownership and admin approval gates before streaming.
Approve cannot bypass a pending required admin approval.

Configure controls explicitly for your own tools. An unresolved tool part does
not tell the browser whether it needs confirmation, external execution, feedback
or input. See the [interface reference](../../../libs/agno/agno/os/interfaces/vercel/README.md)
for continuation payloads and authorization details.

## CORS and limits

Each server permits `http://localhost:3000` through AgentOS
`cors_allowed_origins`. Add the exact browser origin if you change the port or
hostname. These local examples do not enable authentication; configure AgentOS
authentication and session ownership controls before public deployment.

- AI SDK v5 and its React bindings are pinned. Newer majors are not verified.
- Regeneration does not roll back database history. This client has no regenerate
  control, transcript hydration, reconnect or resumable SSE transport.
- Paused continuation needs a local Agent or Team with storage. Stop aborts the
  browser request; it does not guarantee server cancellation.
- The client provides confirmation only for `send_email`. Other confirmation,
  external execution, feedback and input tools need application-specific controls.
- Reasoning requires emitted provider or Agno reasoning events. Network failures
  and unavailable models produce errors rather than invented results.
- Member activity is transient and cannot be recovered from message history.

## Checks

```bash
cd cookbook/05_agent_os/33_vercel_ai_sdk/frontend
npm run typecheck
npm run lint
npm run build
npm test
npx playwright install chromium
npm run test:browser
```

DOM integration tests (`npm test`) exercise the actual React page and useChat parser
with deterministic SSE fixtures. Playwright (`npm run test:browser`) also covers a
mobile viewport. Coverage includes:
reasoning, leader/member tools, follow-up session IDs, approval/rejection, HTTP
errors and a mobile viewport. Backend tests are in
`libs/agno/tests/unit/os/interfaces/test_vercel_*.py`.

Original cookbook code is MIT licensed. Adapted AI Elements retain Apache-2.0;
see [THIRD_PARTY_NOTICES.md](frontend/THIRD_PARTY_NOTICES.md).

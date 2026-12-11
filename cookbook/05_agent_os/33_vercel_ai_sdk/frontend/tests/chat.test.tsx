import "./setup.mjs";
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Chat from "../app/page";

const originalFetch = globalThis.fetch;
afterEach(() => { cleanup(); globalThis.fetch = originalFetch; });
const start = [{ type: "start", messageId: "reply" }, { type: "start-step" }];
const finish = [{ type: "finish-step" }, { type: "finish" }];
const text = (value: string) => [{ type: "text-start", id: "text" }, { type: "text-delta", id: "text", delta: value }, { type: "text-end", id: "text" }];
function response(parts: object[]) {
  return new Response(parts.map(part => `data: ${JSON.stringify(part)}\n\n`).join("") + "data: [DONE]\n\n", {
    headers: { "content-type": "text/event-stream", "x-vercel-ai-ui-message-stream": "v1" },
  });
}
async function ask(user: ReturnType<typeof userEvent.setup>, prompt: string) {
  await user.type(screen.getByRole("textbox", { name: "Message" }), prompt);
  await user.click(screen.getByRole("button", { name: "Send" }));
}

test("useChat renders reasoning and member tool results, and keeps the chat ID for a follow-up", async () => {
  const requests: { id: string; messages: unknown[] }[] = [];
  globalThis.fetch = async (_url, init) => {
    requests.push(JSON.parse(String(init?.body)));
    return response([{ type: "start", messageId: `reply-${requests.length}` }, { type: "start-step" },
      { type: "reasoning-start", id: "reason" }, { type: "reasoning-delta", id: "reason", delta: "Compare matching periods." }, { type: "reasoning-end", id: "reason" },
      { type: "data-agno-member", transient: true, data: { agent_id: "finance", agent_name: "Finance Analyst", run_id: "member", status: "tool-started", tool: { tool_call_id: "quote", tool_name: "get_price", tool_args: { symbol: "NVDA" } } } },
      { type: "data-agno-member", transient: true, data: { agent_id: "finance", agent_name: "Finance Analyst", run_id: "member", status: "tool-completed", tool: { tool_call_id: "quote", tool_name: "get_price", tool_args: { symbol: "NVDA" }, result: "125.50" } } },
      { type: "data-agno-member", transient: true, data: { agent_id: "finance", agent_name: "Finance Analyst", run_id: "member", status: "completed" } },
      { type: "tool-input-available", toolCallId: "delegate", toolName: "delegate", input: {} },
      { type: "tool-output-available", toolCallId: "delegate", output: "Research complete" },
      ...text("Comparison complete."), ...finish]);
  };
  const user = userEvent.setup();
  render(<Chat />);
  await ask(user, "Compare NVDA and AMD");
  await screen.findByText("Comparison complete.");
  const reasoning = screen.getByRole("button", { name: /Thought|Thinking/ });
  if (reasoning.getAttribute("aria-expanded") !== "true") await user.click(reasoning);
  assert.ok(await screen.findByText("Compare matching periods."));
  await user.click(screen.getByRole("button", { name: /get_price/ }));
  assert.ok(screen.getByText("125.50"));
  assert.ok(screen.getByText("Research complete"));
  assert.equal(requests.length, 1);
  await ask(user, "And last quarter?");
  await waitFor(() => assert.equal(requests.length, 2));
  assert.equal(requests[1].id, requests[0].id);
  assert.equal(requests[1].messages.length, 3);
});

for (const accepted of [true, false]) {
  test(`confirmation ${accepted ? "approval" : "rejection"} continues the same assistant message exactly once`, async () => {
    let count = 0;
    let chatId: string;
    globalThis.fetch = async (_url, init) => {
      const request = JSON.parse(String(init?.body));
      if (++count === 1) {
        chatId = request.id;
        return response([...start, { type: "tool-input-available", toolCallId: "email", toolName: "send_email", input: { to: "ops@example.com" } }, ...finish]);
      }
      assert.equal(request.id, chatId);
      assert.equal(request.messages.at(-1).id, "reply");
      assert.deepEqual(request.messages.at(-1).parts.find((part: { toolCallId: string }) => part.toolCallId === "email").output, { accepted });
      return response([...start,
        { type: "tool-input-available", toolCallId: "email", toolName: "send_email", input: {} },
        { type: "tool-output-available", toolCallId: "email", output: accepted ? "Simulated email sent" : "Rejected" },
        ...text("Decision processed."), ...finish]);
    };
    const user = userEvent.setup();
    render(<Chat />);
    await ask(user, "Email ops@example.com");
    await user.click(await screen.findByRole("button", { name: accepted ? "Approve" : "Reject" }));
    await screen.findByText("Decision processed.");
    assert.equal(count, 2);
    assert.equal(screen.getAllByText("Agno", { exact: true }).length, 1);
  });
}

test("HTTP approval failures render an error and leave New chat available", async () => {
  globalThis.fetch = async () => new Response("Run requires administrator approval", { status: 403 });
  const user = userEvent.setup();
  render(<Chat />);
  await ask(user, "Hello");
  assert.match((await screen.findByRole("alert")).textContent ?? "", /Run requires administrator approval/);
  assert.equal((screen.getByRole("button", { name: "New chat" }) as HTMLButtonElement).disabled, false);
});

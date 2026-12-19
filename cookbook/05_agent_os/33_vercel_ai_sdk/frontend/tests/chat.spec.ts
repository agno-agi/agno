import { expect, test, type Page } from "@playwright/test";

const sse = (parts: object[]) => parts.map(part => `data: ${JSON.stringify(part)}\n\n`).join("") + "data: [DONE]\n\n";
const start = [{ type: "start", messageId: "reply" }, { type: "start-step" }];
const finish = [{ type: "finish-step" }, { type: "finish" }];
const text = (value: string) => [{ type: "text-start", id: "text" }, { type: "text-delta", id: "text", delta: value }, { type: "text-end", id: "text" }];
async function ask(page: Page, prompt: string) {
  await page.getByRole("textbox", { name: "Message", exact: true }).fill(prompt);
  await page.getByRole("button", { name: "Send", exact: true }).click();
}

test("renders reasoning, member tools and text; preserves the session on follow-up", async ({ page }) => {
  const requests: { id: string; messages: unknown[] }[] = [];
  await page.route("http://localhost:7777/chat", async route => {
    requests.push(route.request().postDataJSON());
    await route.fulfill({ contentType: "text/event-stream", headers: { "x-vercel-ai-ui-message-stream": "v1" }, body: sse([
      { type: "start", messageId: `reply-${requests.length}` }, { type: "start-step" },
      { type: "reasoning-start", id: "reason" }, { type: "reasoning-delta", id: "reason", delta: "Compare matching periods." }, { type: "reasoning-end", id: "reason" },
      { type: "data-agno-member", transient: true, data: { agent_id: "finance", agent_name: "Finance Analyst", run_id: "member-run", status: "tool-completed", tool: { tool_call_id: "quote", tool_name: "get_price", tool_args: { symbol: "NVDA" }, result: "125.50" } } },
      { type: "tool-input-start", toolCallId: "call", toolName: "delegate" },
      { type: "tool-input-available", toolCallId: "call", toolName: "delegate", input: { task: "compare" } },
      { type: "tool-output-available", toolCallId: "call", output: "Research complete" },
      ...text("Comparison complete."), ...finish,
    ]) });
  });
  await page.goto("/");
  await ask(page, "Compare NVDA and AMD");
  await expect(page.getByText("Comparison complete.", { exact: true })).toBeVisible();
  const reasoning = page.getByRole("button", { name: /Thought|Thinking/ });
  if (await reasoning.getAttribute("aria-expanded") !== "true") await reasoning.click();
  await expect(page.getByText("Compare matching periods.")).toBeVisible();
  await expect(page.getByText("Research complete")).toBeVisible();
  await page.getByRole("button", { name: /get_price/ }).click();
  await expect(page.getByText("125.50")).toBeVisible();
  await expect(page.getByText(/Finance Analyst/)).toBeVisible();
  await expect.poll(() => requests.length).toBe(1);
  await ask(page, "And the previous quarter?");
  await expect.poll(() => requests.length).toBe(2);
  expect(requests[1].id).toBe(requests[0].id);
  expect(requests[1].messages).toHaveLength(3);
});

for (const accepted of [true, false]) {
  test(`confirmation ${accepted ? "approval" : "rejection"} sends a tool result and resumes the same message`, async ({ page }) => {
    let count = 0;
    let chatId: string;
    await page.route("http://localhost:7777/chat", async route => {
      const request = route.request().postDataJSON();
      count++;
      if (count === 1) {
        chatId = request.id;
        await route.fulfill({ contentType: "text/event-stream", body: sse([...start,
          { type: "tool-input-start", toolCallId: "email", toolName: "send_email" },
          { type: "tool-input-available", toolCallId: "email", toolName: "send_email", input: { to: "ops@example.com", subject: "Hello", body: "Test" } }, ...finish]) });
      } else {
        expect(request.id).toBe(chatId);
        expect(request.messages.at(-1).id).toBe("reply");
        expect(request.messages.at(-1).parts).toContainEqual(expect.objectContaining({ toolCallId: "email", state: "output-available", output: { accepted } }));
        await route.fulfill({ contentType: "text/event-stream", body: sse([...start,
          { type: "tool-input-available", toolCallId: "email", toolName: "send_email", input: {} },
          { type: "tool-output-available", toolCallId: "email", output: accepted ? "Simulated email sent" : "Rejected" },
          ...text("Decision processed."), ...finish]) });
      }
    });
    await page.goto("/");
    await ask(page, "Email ops@example.com");
    await page.getByRole("button", { name: accepted ? "Approve" : "Reject", exact: true }).click();
    await expect(page.getByText("Decision processed.")).toBeVisible();
    expect(count).toBe(2);
    await expect(page.getByText("Agno", { exact: true })).toHaveCount(1);
  });
}

test("shows HTTP failures and remains usable at mobile width", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.route("http://localhost:7777/chat", route => route.fulfill({ status: 403, body: "Run requires administrator approval" }));
  await page.goto("/");
  await ask(page, "Hello");
  await expect(page.getByRole("alert")).toContainText("Run requires administrator approval");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await expect(page.getByRole("button", { name: "New chat" })).toBeEnabled();
});

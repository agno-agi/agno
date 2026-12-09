"use client";

import Link from "next/link";
import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport, isToolOrDynamicToolUIPart, lastAssistantMessageIsCompleteWithToolCalls } from "ai";
import { useEffect, useRef, useState } from "react";
import { Message, MessageContent, MessageResponse } from "@/components/ai-elements/message";
import { Reasoning, ReasoningContent, ReasoningTrigger } from "@/components/ai-elements/reasoning";
import { Tool, ToolContent, ToolHeader, ToolInput, ToolOutput } from "@/components/ai-elements/tool";
import { type ChatMessage, type Member, updateMembers } from "@/lib/chat";

const api = process.env.NEXT_PUBLIC_CHAT_API ?? "http://localhost:7777/chat";
const transport = new DefaultChatTransport<ChatMessage>({ api });

export default function Chat() {
  const [input, setInput] = useState("");
  const [members, setMembers] = useState<Record<string, Member>>({});
  const continuationRequested = useRef(false);
  const end = useRef<HTMLDivElement>(null);
  const { messages, sendMessage, addToolOutput, status, error, stop, clearError } = useChat<ChatMessage>({
    transport,
    onData(part) {
      if (part.type === "data-agno-member") setMembers(previous => updateMembers(previous, part.data));
    },
    // Only a user decision should trigger continuation. Ordinary backend tool
    // results must not submit another request after a completed run.
    sendAutomaticallyWhen({ messages }) {
      if (!continuationRequested.current || !lastAssistantMessageIsCompleteWithToolCalls({ messages })) return false;
      continuationRequested.current = false;
      return true;
    },
  });
  const busy = status === "submitted" || status === "streaming";
  const latest = messages.at(-1);
  const awaitingConfirmation = latest?.role === "assistant" && latest.parts.some(
    part => isToolOrDynamicToolUIPart(part) && part.type === "tool-send_email" && part.state === "input-available",
  );

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "instant", block: "end" });
  }, [messages]);

  function decide(toolCallId: string, accepted: boolean) {
    clearError();
    continuationRequested.current = true;
    void addToolOutput({ tool: "send_email", toolCallId, output: { accepted } });
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-4xl flex-col px-5 sm:px-10">
      <header className="flex items-center justify-between border-b border-black/10 py-6">
        <Link href="/" className="text-xl font-semibold tracking-tight">agno<span className="ml-3 text-sm font-normal text-muted-foreground">AI SDK cookbook</span></Link>
        <button type="button" onClick={() => window.location.reload()} disabled={busy} className="rounded-md border px-3 py-2 text-sm">New chat</button>
      </header>
      <section aria-label="Conversation" className="flex-1 space-y-8 py-10">
        {messages.length === 0 && <div className="py-14">
          <p className="mb-3 text-sm font-medium text-muted-foreground">AGENTOS + USECHAT</p>
          <h1 className="text-3xl font-semibold tracking-tight">Research, with the work in view.</h1>
          <p className="mt-4 max-w-xl text-muted-foreground">Ask a question. Follow the reasoning, member activity, and tool results as the response streams.</p>
          <p className="mt-6 text-sm">Try: Compare NVDA and AMD this quarter.</p>
        </div>}
        {messages.map((message, messageIndex) => <Message key={message.id} from={message.role}>
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{message.role === "user" ? "You" : "Agno"}</p>
          <MessageContent className="w-full">
            {message.parts.map((part, index) => {
              const key = `${message.id}-${index}`;
              // A continuation can repeat a tool ID in a new SDK step. Show its
              // latest state once while retaining the SDK's message unchanged.
              if (isToolOrDynamicToolUIPart(part) && message.parts.slice(index + 1).some(
                later => isToolOrDynamicToolUIPart(later) && later.toolCallId === part.toolCallId,
              )) return null;
              if (part.type === "text") return <MessageResponse key={key}>{part.text}</MessageResponse>;
              if (part.type === "reasoning") return <Reasoning key={key} isStreaming={part.state === "streaming"}>
                <ReasoningTrigger /><ReasoningContent>{part.text}</ReasoningContent>
              </Reasoning>;
              if (isToolOrDynamicToolUIPart(part)) return <Tool key={part.toolCallId} defaultOpen>
                {part.type === "dynamic-tool"
                  ? <ToolHeader type={part.type} toolName={part.toolName} state={part.state} />
                  : <ToolHeader type={part.type} state={part.state} />}
                <ToolContent>
                  <ToolInput input={part.input} />
                  <ToolOutput output={part.output} errorText={part.errorText} />
                  {part.type === "tool-send_email" && part.state === "input-available" && messageIndex === messages.length - 1 && !busy && <div className="space-y-3">
                    <p className="text-sm">Allow the server to run this simulated email tool?</p>
                    <div className="flex gap-2">
                      <button type="button" className="rounded-md bg-foreground px-4 py-2 text-sm text-white" onClick={() => decide(part.toolCallId, true)}>Approve</button>
                      <button type="button" className="rounded-md border px-4 py-2 text-sm" onClick={() => decide(part.toolCallId, false)}>Reject</button>
                    </div>
                  </div>}
                </ToolContent>
              </Tool>;
              return null;
            })}
          </MessageContent>
        </Message>)}
        <div ref={end} />
      </section>
      {Object.keys(members).length > 0 && <aside aria-label="Team activity" className="mb-6 space-y-3 rounded-lg border bg-white p-4">
        <h2 className="text-sm font-semibold">Team activity</h2>
        {Object.entries(members).map(([key, member]) => <div key={key}>
          <p className="mb-2 text-sm">{member.agent_name ?? member.agent_id ?? "Member"} <span className="text-muted-foreground">· {member.status}</span></p>
          {Object.values(member.tools).map(tool => <Tool key={tool.tool_call_id}>
            <ToolHeader type={`tool-${tool.tool_name}`} state={tool.tool_call_error ? "output-error" : tool.result !== undefined && tool.result !== null ? "output-available" : "input-available"} />
            <ToolContent><ToolInput input={tool.tool_args} /><ToolOutput output={tool.tool_call_error ? undefined : tool.result} errorText={tool.tool_call_error ? String(tool.result) : undefined} /></ToolContent>
          </Tool>)}
        </div>)}
      </aside>}
      <footer className="sticky bottom-0 bg-[#fafbf9] pb-5 pt-3">
        {error && <p role="alert" className="mb-3 text-sm text-destructive">{error.message} Check the server and connection, then start a new chat if needed.</p>}
        <p role="status" className="mb-2 text-xs text-muted-foreground">{busy ? "Receiving response…" : awaitingConfirmation ? "Waiting for your tool decision" : "Ready"}</p>
        <form className="flex items-end gap-3 rounded-xl border bg-white p-3" onSubmit={event => {
          event.preventDefault();
          if (!input.trim() || busy || awaitingConfirmation) return;
          clearError();
          setMembers({});
          void sendMessage({ text: input });
          setInput("");
        }}>
          <label htmlFor="prompt" className="sr-only">Message</label>
          <textarea id="prompt" rows={2} value={input} onChange={event => setInput(event.target.value)} placeholder="Ask Agno…" disabled={busy || awaitingConfirmation} className="min-w-0 flex-1 resize-y bg-transparent p-2 text-sm" />
          {busy ? <button type="button" className="rounded-lg border px-4 py-2" onClick={() => void stop()}>Stop</button>
            : <button type="submit" disabled={!input.trim() || awaitingConfirmation} className="rounded-lg bg-foreground px-4 py-2 text-white">Send</button>}
        </form>
        <p className="mt-3 text-xs text-muted-foreground">Local cookbook. Start one Python example on port 7777. New chat starts a new session.</p>
      </footer>
    </main>
  );
}

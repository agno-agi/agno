import type { UIMessage } from "ai";

export type MemberTool = {
  tool_call_id: string;
  tool_name: string;
  tool_args?: Record<string, unknown>;
  result?: unknown;
  tool_call_error?: boolean;
};
export type MemberActivity = {
  agent_id: string | null;
  agent_name: string | null;
  run_id: string | null;
  status: string;
  tool?: MemberTool;
};
export type ChatMessage = UIMessage<unknown, { "agno-member": MemberActivity }>;
export type Member = MemberActivity & { tools: Record<string, MemberTool> };

export function updateMembers(members: Record<string, Member>, data: MemberActivity) {
  const key = data.run_id ?? data.agent_id ?? "member";
  const previous = members[key];
  const tools = { ...previous?.tools };
  if (data.tool?.tool_call_id) tools[data.tool.tool_call_id] = data.tool;
  return { ...members, [key]: { ...data, tools } };
}

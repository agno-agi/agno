"""Compact replies for work that ends after the Slack turn that started it."""

import re
from typing import Any, Dict

from agno.os.interfaces.slack.context import SlackContext
from agno.os.interfaces.slack.helpers import slack_delivery_kwargs

_PREVIEW = 700
_PULL_REQUEST = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/(\d+)")


def _preview(content: str) -> str:
    """Prefer a complete opening paragraph, list item or sentence over a hard cut."""
    if len(content) <= _PREVIEW:
        return content
    first = content[:_PREVIEW]
    for boundary in ("\n\n", "\n", ". "):
        end = first.find(boundary, 80) if boundary == "\n\n" else first.rfind(boundary)
        if end >= 80:
            if boundary == ". ":
                end += 1
            first = first[:end].rstrip()
            break
    else:
        first = (first.rpartition(" ")[0] or first).rstrip() + "…"
    # Do not leave a code fence open over the link and footer.
    if first.count("```") % 2:
        first += "\n```"
    return first


def result_body(ctx: SlackContext, heading: str, content: Any, *, task: bool = False) -> Dict[str, Any]:
    """Use Slack's native Markdown parser for the agent's headings, lists, links and code."""
    parts = [f"**{heading}**" if ctx.markdown else heading]
    if isinstance(content, str) and content.strip():
        text = content.strip()
        preview = _preview(text)
        parts.append(preview)
        if preview != text:
            link = _PULL_REQUEST.search(text)
            if link and link.group() not in preview:
                parts.append(f"[PR #{link[1]}]({link.group()})" if ctx.markdown else link.group())
            parts.append("Full result on the Task in AgentOS." if task else "Full result in the AgentOS run.")
    # Quoted worker output must not notify Slack users or the whole channel.
    body = "\n\n".join(parts).replace("<", "&lt;").replace(">", "&gt;")
    body = re.sub(r"@(?=(?:here|channel|everyone)\b)", "", body, flags=re.IGNORECASE)
    if ctx.markdown:
        return {"markdown_text": body, "unfurl_links": ctx.unfurl_links, "unfurl_media": ctx.unfurl_media}
    return {"text": body, **slack_delivery_kwargs(ctx.unfurl_links, ctx.unfurl_media, False)}

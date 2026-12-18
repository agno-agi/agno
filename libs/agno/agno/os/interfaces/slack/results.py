"""Compact Slack results and links back to the work they describe."""

import asyncio
import re
from typing import Any, Dict, Iterable, List

from agno.os.interfaces.slack.context import EventContext, SlackContext
from agno.os.interfaces.slack.helpers import slack_delivery_kwargs

_PREVIEW = 700
_REPOSITORY = r"[a-z0-9-]{1,39}/(?=[\w.-]*[\w-])[\w.-]{1,100}"
_GITHUB_LINK = re.compile(
    rf"(?<![\w/=?&])https://github\.com/{_REPOSITORY}/(?:pull|issues)/[1-9][0-9]*\b", re.I | re.ASCII
)
_NAMED_REPO = re.compile(
    rf"\b(?:repository|repo|(?:PR|pull request|issue)(?: head)? in)\s+({_REPOSITORY})(?=\s|[,;:]|$)", re.I | re.ASCII
)
_REFERENCE = re.compile(r"(?<![\w/])(?:(PR|pull request|issue)\s+)?#([1-9][0-9]*)\b", re.I)


def github_links(texts: Iterable[Any]) -> List[str]:
    """Keep canonical issue and pull request URLs in order, without query strings or fragments."""
    return list(dict.fromkeys(m[0] for text in texts if isinstance(text, str) for m in _GITHUB_LINK.finditer(text)))


def task_github_links(task: Dict[str, Any], content: Any = None) -> List[str]:
    """A rewritten brief can retain a repository and numbered title but lose the original URLs."""
    evidence = (e.get("link") for e in task.get("evidence") or [])
    title, brief = task.get("title") or "", task.get("brief") or ""
    links = github_links([content, title, brief, *evidence])
    repos = {link.lower().split("github.com/")[1].rsplit("/", 2)[0] for link in links}
    repos.update(m[1].rstrip(".").lower() for m in _NAMED_REPO.finditer(brief))
    if len(repos) == 1:
        repo = repos.pop()
        known = {link.rsplit("/", 1)[1] for link in links}
        # In the result and brief only an explicit issue or PR marker identifies a GitHub reference.
        references = {n: "" for _, n in _REFERENCE.findall(title)}
        for text in (title, brief, content):
            if not isinstance(text, str):
                continue
            for kind, number in _REFERENCE.findall(text):
                if kind:
                    references[number] = kind.lower()
        for number, kind in references.items():
            if number in known:
                continue
            known.add(number)
            path = "pull" if kind in ("pr", "pull request") else "issues"
            links.append(f"https://github.com/{repo}/{path}/{number}")
    return links


def missing_github_links(visible: str, links: Iterable[str], markdown: bool, *, related: bool = False) -> str:
    """Keep links visible even when the model summary or compact preview omitted them."""
    seen = {link.lower() for link in github_links([visible])}
    parts = []
    for link in links:
        if link.lower() in seen:
            continue
        seen.add(link.lower())
        _, path, number = link.rsplit("/", 2)
        label = "PR" if path.lower() == "pull" else "Issue"
        parts.append(f"[{label} #{number}]({link})" if markdown else link)
        if len(parts) == 5:
            break
    if related and parts:
        parts.insert(0, "Related")
    return " · ".join(parts)


async def reply_links(ctx: SlackContext, event: EventContext, client: Any, reply: str, *, streaming: bool) -> str:
    """Recover exact links from this conversation when Super replies with just their numbers."""
    references = _REFERENCE.findall(reply)
    if not references:
        return ""
    messages = [m.get("text") for m in event.thread_context or [] if m.get("speaker") == "assistant"]
    links = github_links([event.text, (event.proactive_thread or {}).get("original post"), *messages, reply])
    # Direct mentions skip the thread lookup for deciding whether to answer. Only consult this
    # bot's earlier posts, and never let a missing scope or a slow Slack read block the reply.
    if (
        event.thread_context is None
        and ctx.bot_user_id
        and event.thread_ts != event.message_ts
        and {n for _, n in references} - {link.rsplit("/", 1)[1] for link in links}
    ):
        try:
            page = await asyncio.wait_for(
                client.conversations_replies(
                    channel=event.channel, ts=event.thread_ts, latest=event.message_ts, inclusive=False, limit=15
                ),
                timeout=2,
            )
            previous = [m.get("text") for m in page.get("messages") or [] if m.get("user") == ctx.bot_user_id]
            links.extend(github_links(previous))
        except Exception:
            pass
    # Only a single matching destination is safe. The number alone is not unique across repositories.
    by_number: Dict[str, Dict[str, str]] = {}
    for link in links:
        number = link.rsplit("/", 1)[1]
        by_number.setdefault(number, {})[link.lower()] = link
    matched = []
    for kind, number in references:
        candidates = by_number.get(number, {})
        if len(candidates) != 1:
            continue
        link = next(iter(candidates.values()))
        if kind and (kind.lower() == "issue") != (link.lower().rsplit("/", 2)[1] == "issues"):
            continue
        matched.append(link)
    footer = missing_github_links(reply, matched, markdown=streaming)
    return "\n\n" + footer if footer else ""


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


def result_text(ctx: SlackContext, heading: str, content: Any, full_result: str, *, shorten: bool = True) -> str:
    """Use Slack's native Markdown parser for the agent's headings, lists, links and code."""
    parts = [f"**{heading}**" if ctx.markdown else heading]
    if isinstance(content, str) and content.strip():
        text = content.strip()
        preview = _preview(text) if shorten else text
        parts.append(preview)
        if preview != text:
            links = missing_github_links(preview, github_links([text]), ctx.markdown)
            if links:
                parts.append(links)
            parts.append(full_result)
    # Slack parses blockquotes before decoding entities and leaves entities literal in code.
    # Escape only Slack mention openers in Markdown. The bot's own reply hint is added later.
    body = "\n\n".join(parts)
    if ctx.markdown:
        body = re.sub(r"<(?=[@!])", "&lt;", body)
    else:
        body = body.replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"(?<!@)@+(?=(?:here|channel|everyone)\b)", "", body, flags=re.IGNORECASE)


def result_body(ctx: SlackContext, body: str) -> Dict[str, Any]:
    """Slack accepts up to 12,000 characters in markdown_text."""
    if ctx.markdown and len(body) <= 12000:
        return {"markdown_text": body, "unfurl_links": ctx.unfurl_links, "unfurl_media": ctx.unfurl_media}
    return {"text": body, **slack_delivery_kwargs(ctx.unfurl_links, ctx.unfurl_media, False)}
